# -*- coding: utf-8 -*-
"""test_insights.py — 规则引擎（亮点/风险/异动/趋势/共性差异）+ 摘要。"""
from __future__ import annotations

import pytest

from conftest import make_fs
from insights import by_category, generate, rule_peer_common_diff, rule_trends, summarize
from models import AnalysisResult, Finding, ReportPeriod, ScoreCard
from insights import rule_anomalies, rule_highlights, rule_risks


def _res(fs=None, **over):
    fs = fs or make_fs()
    r = AnalysisResult(code='SH600519', name='测试股份',
                       period=ReportPeriod(2024, 'A'), current=fs)
    for k, v in over.items():
        setattr(r, k, v)
    return r


# ---------------- 亮点 ----------------

def test_highlight_double_growth():
    fs = make_fs(metrics={'revenue_yoy': 0.25, 'net_profit_yoy': 0.30})
    out = rule_highlights(fs, _res(fs))
    f = next(x for x in out if x.title == '营收净利双增长')
    assert f.severity == 5 and f.category == '亮点'
    # 增长但未超 20% → severity 4
    fs2 = make_fs(metrics={'revenue_yoy': 0.10, 'net_profit_yoy': 0.12})
    out2 = rule_highlights(fs2, _res(fs2))
    assert next(x for x in out2 if x.title == '营收净利双增长').severity == 4


def test_highlight_roe_and_cash_quality():
    fs = make_fs(metrics={'roe': 0.22, 'net_cash_ratio': 1.2})
    titles = {x.title for x in rule_highlights(fs, _res(fs))}
    assert 'ROE 优秀' in titles and '利润含金量高' in titles
    fs2 = make_fs(metrics={'roe': 0.16})
    out = rule_highlights(fs2, _res(fs2))
    assert next(x for x in out if x.title == 'ROE 优秀').severity == 4


def test_highlight_gross_margin_up():
    fs = make_fs(metrics={'gross_margin': 0.31})
    res = _res(fs, vertical={'rows': [{'metric': 'gross_margin',
                                       'prev_year': 0.28}]})
    out = rule_highlights(fs, res)
    f = next(x for x in out if x.title == '毛利率提升')
    assert f.evidence['delta_pp'] == pytest.approx(3.0)
    # 提升不足 2pp → 不触发
    fs2 = make_fs(metrics={'gross_margin': 0.285})
    res2 = _res(fs2, vertical={'rows': [{'metric': 'gross_margin',
                                         'prev_year': 0.28}]})
    assert not any(x.title == '毛利率提升' for x in rule_highlights(fs2, res2))


def test_highlight_peer_leading():
    fs = make_fs()
    res = _res(fs, horizontal={'rows': [
        {'metric': 'roe', 'label': 'ROE(摊薄)', 'verdict': '领先'},
        {'metric': 'net_margin', 'label': '净利率', 'verdict': '领先'},
        {'metric': 'debt_ratio', 'label': '资产负债率', 'verdict': '居中'}]})
    out = rule_highlights(fs, res)
    f = next(x for x in out if x.title == '同业领先')
    assert '2 项指标' in f.detail and f.evidence['metrics'] == ['roe', 'net_margin']
    # 仅 1 项领先 → 不触发
    res2 = _res(fs, horizontal={'rows': [{'verdict': '领先', 'label': 'x'}]})
    assert not any(x.title == '同业领先' for x in rule_highlights(fs, res2))


# ---------------- 风险 ----------------

def test_risk_from_red_flags():
    fs = make_fs(metrics={'revenue_yoy': 0.1})
    res = _res(fs, red_flags=[{'flag': '现金流背离', 'detail': '净现比低',
                               'severity': 5}])
    out = rule_risks(fs, res)
    f = next(x for x in out if x.title == '现金流背离')
    assert f.category == '风险' and f.severity == 5 and f.detail == '净现比低'


def test_risk_revenue_decline():
    fs = make_fs(metrics={'revenue_yoy': -0.12})
    out = rule_risks(fs, _res(fs))
    assert any(x.title == '营收下滑' for x in out)


def test_risk_leverage_up():
    fs = make_fs()
    res = _res(fs, vertical={'rows': [{'metric': 'debt_ratio',
                                       'current': 0.66, 'prev_year': 0.55}]})
    out = rule_risks(fs, res)
    f = next(x for x in out if x.title == '杠杆上行')
    assert f.evidence['delta_pp'] == pytest.approx(11.0)
    # 上行不足 5pp → 不触发
    res2 = _res(fs, vertical={'rows': [{'metric': 'debt_ratio',
                                        'current': 0.57, 'prev_year': 0.55}]})
    assert not any(x.title == '杠杆上行' for x in rule_risks(fs, res2))


# ---------------- 异动 ----------------

def test_anomaly_findings_severity():
    fs = make_fs()
    res = _res(fs, anomalies=[
        {'label': '存货', 'direction': '增', 'yoy': 1.5, 'metric': 'inventory',
         'prev': 10.0, 'current': 25.0, 'section': 'balance'},
        {'label': '研发费用', 'direction': '降', 'yoy': -0.4,
         'metric': 'rd_expense', 'prev': 10.0, 'current': 6.0,
         'section': 'income'}])
    out = rule_anomalies(fs, res)
    assert out[0].severity == 4 and '存货增幅 150%' in out[0].title
    assert out[1].severity == 3
    assert '研发费用' in out[1].title


# ---------------- 趋势 ----------------

def test_trend_findings():
    fs = make_fs()
    res = _res(fs, trends={'revenue_cagr': 0.10, 'net_profit_cagr': -0.10,
                           'revenue': {'streak': 3}})
    titles = {x.title for x in rule_trends(fs, res)}
    assert '营收趋势扩张' in titles and '盈利趋势承压' in titles \
        and '连续增长' in titles


def test_trend_quiet_growth_suppressed():
    fs = make_fs()
    res = _res(fs, trends={'revenue_cagr': 0.0, 'net_profit_cagr': 0.03,
                           'revenue': {'streak': 1}})
    titles = {x.title for x in rule_trends(fs, res)}
    assert '营收趋势平稳' in titles
    assert '盈利趋势上行' not in titles and '连续增长' not in titles


# ---------------- 共性/差异 ----------------

def test_peer_common_diff_findings():
    fs = make_fs()
    res = _res(fs, commons=[{'metric': 'roe', 'label': 'ROE(摊薄)', 'z': 0.1,
                             'detail': '与同业一致'}],
               diffs=[{'metric': 'goodwill_ratio', 'label': '商誉/净资产',
                       'z': 2.5, 'detail': '显著高于同业'},
                      {'metric': 'net_margin', 'label': '净利率', 'z': 1.2,
                       'detail': '低于同业'}])
    out = rule_peer_common_diff(fs, res)
    by_t = {x.title: x for x in out}
    assert by_t['ROE(摊薄)与同业一致'].category == '共性'
    assert by_t['商誉/净资产异于同业'].severity == 4      # |z|≥2
    assert by_t['净利率异于同业'].severity == 3


# ---------------- generate / summarize ----------------

def test_generate_sorts_by_category_and_severity():
    fs = make_fs(metrics={'revenue_yoy': -0.10, 'roe': 0.22,
                          'net_cash_ratio': 1.2})
    res = _res(fs, trends={'revenue_cagr': 0.10}, red_flags=[
        {'flag': '高杠杆', 'detail': '偏高', 'severity': 3}])
    out = generate(res)
    order = {'亮点': 0, '风险': 1, '异动': 2, '趋势': 3, '共性': 4, '差异': 5}
    keys = [(order[f.category], -f.severity) for f in out]
    assert keys == sorted(keys)
    assert res.findings is out


def test_summarize_shape():
    fs = make_fs(metrics={'revenue_yoy': 0.25, 'net_profit_yoy': 0.30,
                          'roe': 0.22, 'net_cash_ratio': 1.2})
    res = _res(fs, scores=ScoreCard(dims={'盈利': 90.0, '成长': 70.0,
                                          '偿债': 60.0, '营运': 50.0,
                                          '现金流': 80.0},
                                    composite=72.0, rating='B+'),
               trends={'revenue_cagr': 0.12})
    generate(res)            # summarize 只摘取已生成的 findings
    s = summarize(res)
    assert '测试股份2024年报综合评分 72 分（B+ 级）' in s
    assert '盈利 90' in s and '现金流 80' in s
    assert '亮点：' in s and '营收同比 25.00%' in s
    assert '趋势上营收 CAGR 12.00%' in s
    assert res.summary == s


def test_summarize_empty():
    res = _res()
    assert summarize(res) == ''
    assert res.summary == ''


def test_by_category():
    fs = [Finding('亮点', 'a', 'a'), Finding('风险', 'b', 'b'),
          Finding('亮点', 'c', 'c')]
    grouped = by_category(fs)
    assert [f.title for f in grouped['亮点']] == ['a', 'c']
    assert list(grouped) == ['亮点', '风险']
