# -*- coding: utf-8 -*-
"""test_sources.py — 东财/巨潮/新闻数据源适配（全部 FakeTransport 离线）。"""
import sys

import pytest

sys.dont_write_bytecode = True

from http_util import FakeTransport, NetworkError  # noqa: E402
from models import ReportPeriod  # noqa: E402
from source_cninfo import CninfoSource  # noqa: E402
from source_eastmoney import (EastmoneyF10, board_url, datacenter_url,  # noqa: E402
                               f10_url, merge_statements, strip_jsonp)
from source_news import NewsAggregator, sentiment_label, sentiment_score  # noqa: E402


# ---------------- 东财 ----------------

class TestEastmoneyUrls:
    def test_f10_zyzb(self):
        assert f10_url('zyzb', '600519').endswith('ZYZBAjaxNew?type=0&code=SH600519')

    def test_f10_statements(self):
        u = f10_url('lrb', '000858')
        assert 'lrbAjaxNew' in u and 'companyType=4' in u and 'code=SZ000858' in u

    def test_f10_bad_kind(self):
        with pytest.raises(ValueError):
            f10_url('xxx', '600519')

    def test_datacenter(self):
        u = datacenter_url('RPT_LICO_FN_CPD', '600519')
        assert 'reportName=RPT_LICO_FN_CPD' in u and 'SECURITY_CODE' in u

    def test_board(self):
        assert 'fs=b:BK0477' in board_url('BK0477')


class TestStripJsonp:
    def test_wrapped(self):
        assert strip_jsonp('cb({"a": 1})') == {'a': 1}

    def test_bare(self):
        assert strip_jsonp('{"a": 2}') == {'a': 2}

    def test_parens_only(self):
        assert strip_jsonp('([1,2])') == [1, 2]


class TestEastmoneyFetch:
    def _em(self):
        t = FakeTransport()
        t.register('ZYZBAjaxNew', {'data': [
            {'REPORT_DATE': '2024-12-31 00:00:00', 'EPSJB': 5.0, 'ROETZD': 30.0,
             'XSMLL': 91.0, 'TOTALOPERATEREVE': 1.5e10},
            {'REPORT_DATE': '2023-12-31 00:00:00', 'EPSJB': 4.5, 'ROETZD': 28.0},
        ]})
        t.register('lrbAjaxNew', {'data': [
            {'REPORT_DATE': '2024-12-31', 'TOTAL_OPERATE_INCOME': 1.5e10,
             'PARENT_NETPROFIT': 7e9}]})
        t.register('zcfzbAjaxNew', {'data': [
            {'REPORT_DATE': '2024-12-31', 'TOTAL_ASSETS': 4e10,
             'TOTAL_LIABILITIES': 8e9}]})
        t.register('xjllbAjaxNew', {'data': [
            {'REPORT_DATE': '2024-12-31', 'NETCASH_OPERATE': 8e9}]})
        return EastmoneyF10(t)

    def test_key_indicators_pct_divided(self):
        ki = self._em().key_indicators('600519')
        row = ki['2024-12-31']
        assert row['roe'] == pytest.approx(0.30)
        assert row['gross_margin'] == pytest.approx(0.91)
        assert row['eps'] == 5.0
        assert row['revenue'] == 1.5e10

    def test_income(self):
        row = self._em().income('600519')['2024-12-31']
        assert row['revenue'] == 1.5e10 and row['net_profit'] == 7e9

    def test_available_periods(self):
        assert self._em().available_periods('600519') == ['2024-12-31', '2023-12-31']

    def test_rows_variants(self):
        from source_eastmoney import _rows
        assert _rows([{'a': 1}, 'skip']) == [{'a': 1}]
        assert _rows({'data': [{'a': 1}]}) == [{'a': 1}]
        assert _rows({'data': {'diff': [{'f12': 'x'}]}}) == [{'f12': 'x'}]
        assert _rows({'result': {'data': [{'b': 2}]}}) == [{'b': 2}]
        assert _rows({'result': None}) == []
        assert _rows({'data': [1, 'x']}) == []
        assert _rows(None) == []

    def test_pick_date(self):
        dated = {'2024-12-31': {'a': 1}, '2024-09-30': {'a': 2}}
        assert EastmoneyF10.pick_date(dated, '2024-12-31') == {'a': 1}
        assert EastmoneyF10.pick_date(dated, '2024-09-28') is not None  # ±7天容差
        assert EastmoneyF10.pick_date(dated, '2020-12-31') is None

    def test_board_constituents(self):
        t = FakeTransport()
        t.register('clist', {'data': {'diff': [
            {'f12': '600519', 'f14': '贵州茅台', 'f20': 2e12}]}})
        out = EastmoneyF10(t).board_constituents('BK0477')
        assert out[0]['code'] == '600519' and out[0]['name'] == '贵州茅台'


class TestMergeStatements:
    def test_statement_priority(self):
        merged = merge_statements(
            {'roe': 0.3, 'revenue': 999},
            {'revenue': 100, 'net_profit': 10}, {}, {})
        assert merged['revenue'] == 100     # 报表值不被 zyzb 覆盖
        assert merged['roe'] == 0.3         # 指标类以 zyzb 为准

    def test_zyzb_fills_gap(self):
        merged = merge_statements({'eps': 5.0}, {}, {}, {})
        assert merged['eps'] == 5.0

    def test_derived_margins(self):
        merged = merge_statements(
            {}, {'revenue': 100, 'operate_cost': 40, 'net_profit_all': 20},
            {'total_liab': 30, 'total_assets': 100}, {})
        assert merged['gross_margin'] == pytest.approx(0.6)
        assert merged['net_margin'] == pytest.approx(0.2)
        assert merged['debt_ratio'] == pytest.approx(0.3)


# ---------------- 巨潮 ----------------

class TestCninfo:
    def _cn(self, anns):
        t = FakeTransport()
        t.register('hisAnnouncement', {'totalAnnouncement': len(anns),
                                       'announcements': anns})
        return CninfoSource(t)

    def test_announcements_filter(self):
        cn = self._cn([
            {'announcementId': '1', 'announcementTitle': 'X公司：2024年年度报告',
             'adjunctUrl': 'a/1.PDF', 'announcementTime': 1743264000000},
            {'announcementId': '2', 'announcementTitle': 'X公司：2024年年度报告摘要',
             'adjunctUrl': 'a/2.PDF', 'announcementTime': 1743264000000},
            {'announcementId': '3', 'announcementTitle': 'X公司：2024 Annual Report',
             'adjunctUrl': 'a/3.PDF', 'announcementTime': 1743264000000},
        ])
        items = cn.announcements('600519')
        assert len(items) == 2                       # 摘要被剔除；英文版未命中（宽口径）
        assert items[0].pdf_url.endswith('a/1.PDF')
        assert items[1].pdf_url.endswith('a/3.PDF')
        assert items[0].published.startswith('2025-03-')

    def test_empty(self):
        t = FakeTransport()
        t.register('hisAnnouncement', {'announcements': None})
        assert CninfoSource(t).announcements('600519') == []

    def test_column_by_market(self):
        t = FakeTransport()
        t.register('hisAnnouncement', {'announcements': []})
        cn = CninfoSource(t)
        cn.announcements('600519')
        assert b'column=sse' in t.requests[-1][2]   # column 在 POST body 中
        cn.announcements('000858')
        assert b'column=szse' in t.requests[-1][2]

    def test_report_pdf(self):
        cn = self._cn([
            {'announcementId': '1', 'announcementTitle': '演示股份：2024年年度报告',
             'adjunctUrl': 'a/1.PDF', 'announcementTime': 1743264000000}])
        item = cn.report_pdf('600519', ReportPeriod(2024, 'A'))
        assert item is not None and item.pdf_url.endswith('1.PDF')


# ---------------- 新闻 ----------------

class TestSentiment:
    def test_positive(self):
        assert sentiment_score('业绩大增 创新高 超预期') > 0

    def test_negative(self):
        assert sentiment_score('亏损 下滑 处罚 违规') < 0

    def test_neutral(self):
        assert sentiment_score('公司发布公告') == 0

    def test_label(self):
        assert sentiment_label(0.5) == '正面'
        assert sentiment_label(-0.5) == '负面'
        assert sentiment_label(0.0) == '中性'


class TestNewsAggregator:
    def test_search_parse(self):
        t = FakeTransport()
        t.register('search-api-web', 'cb({"data": {"list": ['
                   '{"title": "营收大增超预期", "content": "净利润增长",'
                   ' "url": "u1", "mediaName": "媒体A", "showTime": "2025-03-30 10:00:00"},'
                   '{"title": "股价下跌", "content": "",'
                   ' "url": "u2", "mediaName": "媒体B", "showTime": "2025-03-31"}'
                   ']}})')
        items = NewsAggregator(t).search('演示股份', limit=10)
        assert len(items) == 2
        assert items[0].sentiment > 0
        assert items[0].source == '媒体A'

    def test_search_dedup(self):
        t = FakeTransport()
        t.register('search-api-web', 'cb({"data": {"list": ['
                   '{"title": "同一条"}, {"title": "同一条"}]}})')
        items = NewsAggregator(t).search('x', limit=10)
        assert len(items) == 1

    def test_search_bad_payload(self):
        t = FakeTransport()
        t.register('search-api-web', 'cb({})')
        assert NewsAggregator(t).search('x') == []

    def test_aggregate(self):
        from models import NewsItem
        items = [NewsItem(title='a', sentiment=0.5), NewsItem(title='b', sentiment=-0.5),
                 NewsItem(title='c', sentiment=0.0)]
        agg = NewsAggregator.aggregate_sentiment(items)
        assert agg['total'] == 3 and agg['positive'] == 1 and agg['negative'] == 1
        assert agg['neutral'] == 1 and agg['avg'] == 0.0

    def test_aggregate_empty(self):
        agg = NewsAggregator.aggregate_sentiment([])
        assert agg['total'] == 0 and agg['avg'] == 0.0
