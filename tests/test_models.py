# -*- coding: utf-8 -*-
"""test_models.py — ReportPeriod / FinancialSet / 数据类。"""
import sys

import pytest

sys.dont_write_bytecode = True

from conftest import make_fs  # noqa: E402
from models import (AnalysisResult, Finding, NewsItem, PeerInfo,  # noqa: E402
                    ReportPeriod, ScoreCard)


class TestReportPeriod:
    @pytest.mark.parametrize('text,year,kind', [
        ('2024A', 2024, 'A'), ('2024年报', 2024, 'A'),
        ('2024H1', 2024, 'H1'), ('2024半年报', 2024, 'H1'),
        ('2024Q1', 2024, 'Q1'), ('2024一季报', 2024, 'Q1'),
        ('2024Q3', 2024, 'Q3'), ('2024三季报', 2024, 'Q3'),
        ('2024-12-31', 2024, 'A'), ('2024-06-30', 2024, 'H1'),
        ('2024-03-31', 2024, 'Q1'), ('2024-09-30', 2024, 'Q3'),
    ])
    def test_parse(self, text, year, kind):
        p = ReportPeriod.parse(text)
        assert p.year == year and p.kind == kind

    @pytest.mark.parametrize('bad', ['', '2024', '2024Q2', '2024Q4', 'abcd', '2024-02-28'])
    def test_parse_bad(self, bad):
        with pytest.raises(ValueError):
            ReportPeriod.parse(bad)

    def test_label_key(self):
        assert ReportPeriod(2024, 'A').label == '2024年报'
        assert ReportPeriod(2024, 'H1').key == '2024H1'
        assert str(ReportPeriod(2024, 'Q3')) == '2024三季报'

    def test_end_date(self):
        assert ReportPeriod(2024, 'A').end_date == '2024-12-31'
        assert ReportPeriod(2024, 'Q1').end_date == '2024-03-31'

    def test_prev_year(self):
        assert ReportPeriod(2024, 'A').prev_year() == ReportPeriod(2023, 'A')
        assert ReportPeriod(2024, 'Q3').prev_year() == ReportPeriod(2023, 'Q3')

    def test_prev_quarter(self):
        assert ReportPeriod(2024, 'A').prev_quarter() == ReportPeriod(2024, 'Q3')
        assert ReportPeriod(2024, 'Q3').prev_quarter() == ReportPeriod(2024, 'H1')
        assert ReportPeriod(2024, 'H1').prev_quarter() == ReportPeriod(2024, 'Q1')
        assert ReportPeriod(2024, 'Q1').prev_quarter() == ReportPeriod(2023, 'A')

    def test_sort_key(self):
        ps = [ReportPeriod(2024, 'A'), ReportPeriod(2023, 'A'),
              ReportPeriod(2024, 'Q1')]
        ordered = sorted(ps, key=lambda p: p.sort_key)
        assert [p.key for p in ordered] == ['2023A', '2024Q1', '2024A']

    def test_is_annual(self):
        assert ReportPeriod(2024, 'A').is_annual()
        assert not ReportPeriod(2024, 'H1').is_annual()

    def test_invalid(self):
        with pytest.raises(ValueError):
            ReportPeriod(2024, 'Q2')
        with pytest.raises(ValueError):
            ReportPeriod(1800, 'A')


class TestFinancialSet:
    def test_get_precedence(self):
        fs = make_fs(income={'revenue': 1.0}, metrics={'revenue': 2.0, 'roe': 0.2})
        assert fs.get('revenue') == 2.0      # metrics 优先
        assert fs.get('roe') == 0.2
        assert fs.get('missing') is None
        assert fs.get('missing', 9) == 9

    def test_get_statements(self):
        fs = make_fs(income={'revenue': 100}, balance={'total_assets': 500},
                     cashflow={'ocf': 30})
        assert fs.get('revenue') == 100
        assert fs.get('total_assets') == 500
        assert fs.get('ocf') == 30


class TestDataclasses:
    def test_news_to_dict(self):
        n = NewsItem(title='t', url='u', source='s', published='2025-01-01',
                     kind='news', sentiment=0.5)
        d = n.to_dict()
        assert d['title'] == 't' and d['sentiment'] == 0.5 and 'pdf_url' in d

    def test_finding_to_dict(self):
        f = Finding(category='亮点', title='t', detail='d', severity=4, metric='roe')
        assert f.to_dict()['severity'] == 4

    def test_scorecard_to_dict(self):
        s = ScoreCard(dims={'盈利': 80}, composite=75.5, rating='A',
                      subscores={'roe': 90})
        d = s.to_dict()
        assert d['composite'] == 75.5 and d['dims']['盈利'] == 80

    def test_peerinfo(self):
        p = PeerInfo(code='SH600519', name='茅台')
        assert p.industry == ''

    def test_analysis_result_defaults(self):
        fs = make_fs()
        r = AnalysisResult(code='SH600519', name='测试',
                           period=ReportPeriod(2024, 'A'), current=fs)
        assert r.series == [] and r.findings == [] and r.meta == {}
