# -*- coding: utf-8 -*-
"""http_util.py — 统一网络传输层。

设计红线：全 skill 任何网络请求只走 Transport。测试用 FakeTransport 离线模拟。
HttpTransport 基于标准库 http.client（不用 urllib.request——它会 capitalize
自定义请求头键名），支持 gzip 解压、指数退避重试、请求配速。
"""
from __future__ import annotations

import gzip
import http.client
import json
import sys
import time
from urllib.parse import urlencode, urlsplit

sys.dont_write_bytecode = True

DEFAULT_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
              '(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36')


class HttpError(Exception):
    def __init__(self, status: int, text: str):
        self.status = status
        super().__init__(f'HTTP {status}: {text[:200]}')


class NetworkError(Exception):
    pass


def split_url(url: str):
    parts = urlsplit(url)
    if parts.scheme not in ('http', 'https') or not parts.hostname:
        raise ValueError(f'仅支持 http/https 绝对 URL：{url}')
    port = parts.port or (443 if parts.scheme == 'https' else 80)
    path = parts.path or '/'
    if parts.query:
        path += '?' + parts.query
    return parts.scheme, parts.hostname, port, path


class Transport:
    """传输协议：get_json / get_text / get_bytes / post_form / post_json。"""

    def get_text(self, url, headers=None, timeout=None):
        raise NotImplementedError

    def get_json(self, url, headers=None, timeout=None):
        text = self.get_text(url, headers=headers, timeout=timeout)
        return json.loads(text)

    def get_bytes(self, url, headers=None, timeout=None):
        raise NotImplementedError

    def post_form(self, url, data: dict, headers=None, timeout=None):
        body = urlencode(data or {})
        h = {'Content-Type': 'application/x-www-form-urlencoded'}
        h.update(headers or {})
        return self._request('POST', url, body.encode('utf-8'), h, timeout)[1]

    def post_json(self, url, payload, headers=None, timeout=None):
        body = json.dumps(payload, ensure_ascii=False)
        h = {'Content-Type': 'application/json'}
        h.update(headers or {})
        return self._request('POST', url, body.encode('utf-8'), h, timeout)[1]


class HttpTransport(Transport):
    """真实网络传输：重试 + 指数退避 + 配速 + gzip。"""

    def __init__(self, retries=2, backoff=1.0, pace=0.0, timeout=20, ua=DEFAULT_UA):
        self.retries = retries
        self.backoff = backoff
        self.pace = pace
        self.timeout = timeout
        self.ua = ua
        self._last = 0.0

    def _throttle(self):
        if self.pace > 0:
            wait = self._last + self.pace - time.time()
            if wait > 0:
                time.sleep(wait)
        self._last = time.time()

    def _request(self, method, url, body, headers, timeout):
        headers = dict(headers or {})
        headers.setdefault('User-Agent', self.ua)
        headers.setdefault('Accept-Encoding', 'gzip')
        scheme, host, port, path = split_url(url)
        last_err = None
        for attempt in range(self.retries + 1):
            self._throttle()
            conn = None
            try:
                cls = http.client.HTTPSConnection if scheme == 'https' else http.client.HTTPConnection
                conn = cls(host, port, timeout=timeout or self.timeout)
                conn.request(method, path, body=body, headers=headers)
                resp = conn.getresponse()
                data = resp.read()
                if resp.status >= 400:
                    raise HttpError(resp.status, data.decode('utf-8', 'replace'))
                if resp.getheader('Content-Encoding') == 'gzip':
                    data = gzip.decompress(data)
                return resp.status, data
            except HttpError:
                raise
            except Exception as e:  # 连接层错误 → 退避重试
                last_err = e
                if attempt < self.retries:
                    time.sleep(self.backoff * (2 ** attempt))
            finally:
                if conn:
                    try:
                        conn.close()
                    except Exception:
                        pass
        raise NetworkError(f'{method} {url} 失败: {last_err}')

    def get_text(self, url, headers=None, timeout=None):
        _, data = self._request('GET', url, None, headers, timeout)
        return data.decode('utf-8', 'replace')

    def get_bytes(self, url, headers=None, timeout=None):
        return self._request('GET', url, None, headers, timeout)[1]


class FakeTransport(Transport):
    """测试/离线 demo：按 URL 子串匹配注册响应。

    用法：ft.register('ZYZBAjaxNew', {...}) 或文本；未命中抛 NetworkError。
    支持回调 fn(url)->响应。记录 requests 便于断言请求次数/参数。
    """

    def __init__(self):
        self.routes = []      # [(substr, payload_or_callable)]
        self.requests = []    # [(method, url, body)]

    def register(self, substr, payload):
        self.routes.append((substr, payload))
        return self

    def _match(self, method, url, body):
        self.requests.append((method, url, body))
        for substr, payload in self.routes:
            if substr in url:
                return payload(url) if callable(payload) else payload
        raise NetworkError(f'FakeTransport 未注册路由: {url}')

    def _request(self, method, url, body, headers, timeout):
        resp = self._match(method, url, body)
        if isinstance(resp, bytes):
            return 200, resp
        text = resp if isinstance(resp, str) else json.dumps(resp, ensure_ascii=False)
        return 200, text.encode('utf-8')

    def get_text(self, url, headers=None, timeout=None):
        resp = self._match('GET', url, None)
        if isinstance(resp, bytes):
            return resp.decode('utf-8', 'replace')
        return resp if isinstance(resp, str) else json.dumps(resp, ensure_ascii=False)

    def get_bytes(self, url, headers=None, timeout=None):
        resp = self._match('GET', url, None)
        return resp if isinstance(resp, bytes) else str(resp).encode('utf-8')
