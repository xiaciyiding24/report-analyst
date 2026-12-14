# -*- coding: utf-8 -*-
"""test_charts.py — matplotlib 图表集（离线渲染 + 中文安全 + 失败隔离）。"""
from __future__ import annotations

import os

import pytest

from conftest import make_fs
from models import AnalysisResult, ReportPeriod

PNG_MAGIC = b'\x89PNG\r\n\x1a\n'


def _is_png(path):
    with open(path, 'rb') as f:
        return f.read(8) == PNG_MAGIC


def test_all_charts_render(res, charts_dir):
    from charts import BUILDERS, build_all
    out = build_all(res)
    assert out, '至少应产出一张图表'
    assert set(out) <= {name for name, _ in BUILDERS}
    for name, path in out.items():
        assert os.path.exists(path), name
        assert _is_png(path), name
    # 覆盖率：演示数据齐全时 7 类图全部可出
    assert set(out) == {name for name, _ in BUILDERS}
    assert any(str(charts_dir) in p or os.path.isabs(p) for p in out.values())


def test_revenue_profit_chart(res):
    from charts import chart_revenue_profit
    p = chart_revenue_profit(res)
    assert p and os.path.exists(p) and _is_png(p)
    assert p.endswith('SH600519_2024A_rev_profit.png')


def test_charts_none_when_insufficient():
    from charts import (chart_anomalies, chart_cashflow_quality,
                        chart_dupont, chart_peer_bars, chart_profitability,
                        chart_revenue_profit, chart_score_radar)
    res = AnalysisResult(code='SH600519', name='空数据',
                         period=ReportPeriod(2024, 'A'), current=make_fs())
    assert chart_revenue_profit(res) is None      # history < 2 期
    assert chart_profitability(res) is None
    assert chart_score_radar(res) is None          # 无 scores
    assert chart_peer_bars(res) is None            # 无同业
    assert chart_cashflow_quality(res) is None
    assert chart_dupont(res) is None               # 无杜邦指标
    assert chart_anomalies(res) is None            # 无异动


def test_score_radar_with_prev_scores(res):
    from charts import chart_score_radar
    res.prev_scores = {'composite': 70.0, 'rating': 'A',
                       'dims': {'盈利': 90.0, '成长': 60.0, '偿债': 90.0,
                                '营运': 40.0, '现金流': 70.0}}
    p = chart_score_radar(res)
    assert p and _is_png(p)
    # 上期维度缺失时降级为本期单圈（不抛异常）
    res2 = res
    res2.prev_scores = {'dims': {'盈利': 80.0}}
    assert chart_score_radar(res2) is not None


def test_dupont_chart_partial_metrics(res):
    from charts import chart_dupont
    res.current.metrics['dupont_margin'] = 0.21
    res.current.metrics['dupont_turnover'] = 0.5
    res.current.metrics['dupont_leverage'] = 1.3
    assert chart_dupont(res) is not None


def test_build_all_isolates_single_failure(res, monkeypatch):
    import charts

    def boom(r, out_dir=None):
        raise RuntimeError('boom')

    monkeypatch.setattr(charts, 'BUILDERS',
                        [(n, boom if n == 'dupont' else f)
                         for n, f in charts.BUILDERS])
    out = charts.build_all(res)
    assert 'dupont' not in out
    assert len(out) == 6
