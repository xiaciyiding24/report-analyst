# -*- coding: utf-8 -*-
"""kb_http.py — 零依赖 HTTP JSON 工具（ima/dify/notion/语雀/思源/flomo 共用）。

只用标准库 http.client，不用 urllib.request——后者会把自定义请求头键名
capitalize（ima-openapi-clientid → Ima-openapi-clientid），ima 服务端按
原样小写校验头键名。测试通过 monkeypatch 离线模拟。
"""
from __future__ import annotations

import http.client
import json
import sys
from urllib.parse import urlsplit

sys.dont_write_bytecode = True

DEFAULT_TIMEOUT = 30


class HttpError(Exception):
    def __init__(self, status, text):
        self.status = status
        super().__init__(f'HTTP {status}: {text[:300]}')


def split_url(url):
    parts = urlsplit(url)
    if parts.scheme not in ('http', 'https') or not parts.hostname:
        raise ValueError(f'仅支持 http/https 绝对 URL：{url}')
    port = parts.port or (443 if parts.scheme == 'https' else 80)
    path = parts.path or '/'
    if parts.query:
        path += '?' + parts.query
    return parts.scheme, parts.hostname, port, path


def _request(method, url, body_bytes, headers, timeout):
    parts = split_url(url)
    cls = http.client.HTTPSConnection if parts[0] == 'https' else http.client.HTTPConnection
    conn = cls(parts[1], parts[2], timeout=timeout or DEFAULT_TIMEOUT)
    try:
        conn.request(method, parts[3], body=body_bytes, headers=headers or {})
        resp = conn.getresponse()
        data = resp.read()
        return resp.status, data
    finally:
        conn.close()


def _decode(data):
    text = data.decode('utf-8', 'replace')
    try:
        return json.loads(text)
    except ValueError:
        return {'raw': text}


def _check(status, obj, raw):
    if status >= 400:
        raise HttpError(status, raw.decode('utf-8', 'replace'))
    return status, obj


def post_json(url, payload, headers=None, timeout=None):
    body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    h = {'Content-Type': 'application/json'}
    h.update(headers or {})
    status, data = _request('POST', url, body, h, timeout)
    return _check(status, _decode(data), data)


def put_json(url, payload, headers=None, timeout=None):
    body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    h = {'Content-Type': 'application/json'}
    h.update(headers or {})
    status, data = _request('PUT', url, body, h, timeout)
    return _check(status, _decode(data), data)


def patch_json(url, payload, headers=None, timeout=None):
    body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    h = {'Content-Type': 'application/json'}
    h.update(headers or {})
    status, data = _request('PATCH', url, body, h, timeout)
    return _check(status, _decode(data), data)


def get_json(url, headers=None, timeout=None):
    status, data = _request('GET', url, None, headers, timeout)
    return _check(status, _decode(data), data)
