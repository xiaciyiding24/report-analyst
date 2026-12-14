# -*- coding: utf-8 -*-
"""test_http_util.py — Transport 协议 / FakeTransport / URL 工具。"""
import json
import sys

import pytest

sys.dont_write_bytecode = True

from http_util import (FakeTransport, HttpError, HttpTransport,  # noqa: E402
                       NetworkError, split_url)


class TestSplitUrl:
    def test_https(self):
        scheme, host, port, path = split_url('https://example.com/a?b=1')
        assert (scheme, host, port) == ('https', 'example.com', 443)
        assert path == '/a?b=1'

    def test_http_port(self):
        _, _, port, _ = split_url('http://example.com:8080/x')
        assert port == 8080

    def test_bad(self):
        with pytest.raises(ValueError):
            split_url('ftp://x.com')
        with pytest.raises(ValueError):
            split_url('not-a-url')


class TestFakeTransport:
    def test_register_match(self):
        t = FakeTransport().register('foo', {'a': 1})
        assert t.get_json('http://x.com/foo?p=1') == {'a': 1}

    def test_first_match_wins(self):
        t = FakeTransport()
        t.register('api/specific?id=1', {'v': 'specific'})
        t.register('api', {'v': 'generic'})
        assert t.get_json('http://h/api/specific?id=1') == {'v': 'specific'}
        assert t.get_json('http://h/api/other') == {'v': 'generic'}

    def test_unregistered_raises(self):
        t = FakeTransport()
        with pytest.raises(NetworkError):
            t.get_json('http://x.com/nothing')

    def test_callable_payload(self):
        t = FakeTransport()
        t.register('dyn', lambda url: {'url': url})
        out = t.get_json('http://h/dyn?x=2')
        assert out['url'].endswith('dyn?x=2')

    def test_text_passthrough(self):
        t = FakeTransport().register('cb', 'cb({"a":1})')
        text = t.get_text('http://h/cb')
        assert text.startswith('cb(')

    def test_bytes(self):
        t = FakeTransport().register('pdf', b'%PDF-1.4')
        assert t.get_bytes('http://h/f.pdf'.replace('f.pdf', 'pdf')) == b'%PDF-1.4'

    def test_post_form_routes_and_body(self):
        t = FakeTransport().register('query', {'announcements': []})
        out = t.post_form('http://h/hisAnnouncement/query', {'pageNum': 1})
        # Transport.post_form 契约：返回原始响应 bytes，由调用方解析
        assert isinstance(out, bytes)
        assert json.loads(out.decode('utf-8')) == {'announcements': []}
        method, url, body = t.requests[-1]
        assert method == 'POST' and b'pageNum=1' in body

    def test_requests_logged(self):
        t = FakeTransport().register('a', {})
        t.get_json('http://h/a')
        t.get_json('http://h/a?x=1')
        assert len(t.requests) == 2

    def test_get_json_list_payload(self):
        t = FakeTransport().register('list', [1, 2])
        assert t.get_json('http://h/list') == [1, 2]


class TestHttpTransportConfig:
    def test_defaults(self):
        t = HttpTransport()
        assert t.retries == 2 and t.timeout == 20

    def test_pace_set(self):
        t = HttpTransport(pace=0.01)
        assert t.pace == 0.01


class TestHttpError:
    def test_status(self):
        e = HttpError(404, 'not found')
        assert e.status == 404
        assert '404' in str(e)
