# -*- coding: utf-8 -*-
"""test_store.py — SQLite 缓存与状态库。"""
import sys
import time

sys.dont_write_bytecode = True

import config  # noqa: E402
from store import Store  # noqa: E402


class TestReports:
    def test_put_get(self, store):
        store.put_report('SH600519', '2024A', {'revenue': 1})
        assert store.get_report('SH600519', '2024A') == {'revenue': 1}

    def test_miss(self, store):
        assert store.get_report('SH600519', '2099A') is None

    def test_overwrite(self, store):
        store.put_report('SH600519', '2024A', {'v': 1})
        store.put_report('SH600519', '2024A', {'v': 2})
        assert store.get_report('SH600519', '2024A')['v'] == 2

    def test_ttl_expired(self, store):
        store.put_report('SH600519', '2024A', {'v': 1})
        assert store.get_report('SH600519', '2024A', ttl=86400) is not None
        # ttl=0/-1 视为不新鲜
        assert store.get_report('SH600519', '2024A', ttl=0) is None
        assert store.get_report('SH600519', '2024A', ttl=-1) is None

    def test_list_reports(self, store):
        store.put_report('SH600519', '2023A', {})
        store.put_report('SH600519', '2024A', {})
        assert store.list_reports('SH600519') == ['2023A', '2024A']


class TestNews:
    def test_roundtrip(self, store):
        items = [{'title': 'a'}, {'title': 'b'}]
        store.put_news('SH600519', 'all', items)
        assert store.get_news('SH600519', 'all') == items

    def test_kind_isolated(self, store):
        store.put_news('SH600519', 'all', [{'title': 'a'}])
        assert store.get_news('SH600519', 'other') is None


class TestAnalysis:
    def test_put_get(self, store):
        store.put_analysis('SH600519', '2024A', {'scores': {'composite': 80}})
        assert store.get_analysis('SH600519', '2024A')['scores']['composite'] == 80

    def test_latest_before(self, store):
        store.put_analysis('SH600519', '2022A', {'scores': {'composite': 70}})
        store.put_analysis('SH600519', '2023A', {'scores': {'composite': 75}})
        store.put_analysis('SH600519', '2024A', {'scores': {'composite': 80}})
        prev = store.latest_analysis_before('SH600519', '2024A')
        assert prev['scores']['composite'] == 75

    def test_latest_before_none(self, store):
        store.put_analysis('SH600519', '2024A', {'scores': {}})
        assert store.latest_analysis_before('SH600519', '2024A') is None

    def test_latest_before_chronological_order(self, store):
        # 时序：2023Q3 < 2023A < 2024Q1 < 2024H1；
        # 字符串 ASCII 序（2024A < 2024H1 < 2024Q1）不可用于报告期比较。
        store.put_analysis('SH600519', '2023Q3', {'scores': {'composite': 66}})
        store.put_analysis('SH600519', '2023A', {'scores': {'composite': 65}})
        prev = store.latest_analysis_before('SH600519', '2024A')
        assert prev['scores']['composite'] == 65  # 2024A 的上一期是 2023A 而非 2023Q3


class TestKbState:
    def test_roundtrip(self, store):
        store.kb_put('mymd', '2024A_x', 'abc123', remote='rid')
        got = store.kb_get('mymd', '2024A_x')
        assert got['hash'] == 'abc123' and got['remote'] == 'rid'

    def test_miss(self, store):
        assert store.kb_get('none', 'none') is None

    def test_update(self, store):
        store.kb_put('m', 'k', 'h1')
        store.kb_put('m', 'k', 'h2', remote='r2')
        assert store.kb_get('m', 'k')['hash'] == 'h2'


class TestPeers:
    def test_roundtrip(self, store):
        store.put_peers('SH600519', '', {'peers': [{'code': 'SZ000858', 'name': 'x'}]})
        got = store.get_peers('SH600519')
        assert got['peers'][0]['code'] == 'SZ000858'

    def test_expired(self, store):
        store.put_peers('SH600519', '', {'peers': []})
        assert store.get_peers('SH600519', ttl=-1) is None


class TestStorePath:
    def test_default_path(self, data_dir, monkeypatch):
        monkeypatch.setenv('REPORT_ANALYST_DATA_DIR', str(data_dir))
        s = Store()
        try:
            assert str(data_dir) in s.path
            s.put_report('X', 'Y', {'a': 1})
            assert s.get_report('X', 'Y') == {'a': 1}
        finally:
            s.close()
