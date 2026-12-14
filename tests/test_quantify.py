# -*- coding: utf-8 -*-
"""test_quantify.py — 五维评分 / 同业分位修正（并列半名次回归）/ 评分差分。"""
from __future__ import annotations

import pytest

from conftest import make_fs
from quantify import (DIMENSIONS, _lin, _peer_percentile, peer_stats, rating_of,
                      score, score_delta)
from models import ScoreCard


# ---------------- _lin 分段线性 ----------------

def test_lin_interpolation():
    pts = [(0, 20), (0.5, 60), (1.0, 100)]
    assert _lin(pts, 0) == 20
    assert _lin(pts, 0.25) == pytest.approx(40)
    assert _lin(pts, 0.5) == 60
    assert _lin(pts, 1.0) == 100
    assert _lin(pts, -0.5) == 20      # 下截断
    assert _lin(pts, 2.0) == 100      # 上截断
    assert _lin(pts, None) is None


def test_lin_unsorted_anchors():
    assert _lin([(1.0, 100), (0, 20)], 0.5) == pytest.approx(60)


# ---------------- rating_of ----------------

@pytest.mark.parametrize('composite,rating', [
    (100, 'A+'), (85, 'A+'), (84.99, 'A'), (75, 'A'), (74.9, 'B+'),
    (65, 'B+'), (55, 'B'), (45, 'C'), (44.9, 'D'), (0, 'D'), (-5, 'D'),
])
def test_rating_of(composite, rating):
    assert rating_of(composite) == rating


# ---------------- score（无同业） ----------------

def _scored_fs():
    """全部子指标落在锚点上/可精确插值的样本。"""
    return make_fs(
        metrics={'roe': 0.15, 'gross_margin': 0.30, 'net_margin': 0.10,
                 'revenue_yoy': 0.10, 'net_profit_yoy': 0.15,
                 'debt_ratio': 0.40, 'current_ratio': 1.5, 'interest_cover': 3.0,
                 'asset_turnover': 0.6, 'ccc': 80.0,
                 'net_cash_ratio': 0.8, 'cash_income_ratio': 1.0},
        income={'revenue': 100.0}, cashflow={'fcf': 10.0})   # fcf_margin=0.10


def test_score_dims_exact():
    s = score(_scored_fs())
    assert set(s.dims) == set(DIMENSIONS)
    assert s.dims['盈利'] == pytest.approx(70.5, abs=0.06)
    assert s.dims['成长'] == pytest.approx(62.5, abs=0.06)
    assert s.dims['偿债'] == pytest.approx(68.75, abs=0.06)
    assert s.dims['营运'] == pytest.approx(70.0, abs=0.06)
    assert s.dims['现金流'] == pytest.approx(71.875, abs=0.06)


def test_score_composite_and_rating():
    s = score(_scored_fs())
    assert s.composite == pytest.approx(
        70.5 * 0.30 + 62.5 * 0.25 + 68.75 * 0.15 + 70.0 * 0.15 + 71.875 * 0.15,
        abs=0.06)
    assert s.rating == 'B+'
    assert s.subscores['fcf_margin'] == pytest.approx(72.5, abs=0.06)
    assert s.subscores['roe'] == 80.0


def test_score_empty_fs_gives_d():
    s = score(make_fs())
    assert s.composite == 0.0 and s.rating == 'D'
    assert all(v == 0.0 for v in s.dims.values())
    assert s.subscores == {}


def test_score_partial_metrics_clamped():
    """超锚点指标不越界：roe 0.9 → 封顶 100；debt_ratio 0.99 → 下探 5。"""
    fs = make_fs(metrics={'roe': 0.90, 'debt_ratio': 0.99})
    s = score(fs)
    assert s.subscores['roe'] == 100.0
    assert s.subscores['debt_ratio'] == 5.0


# ---------------- _peer_percentile ----------------

def _peers(*roes):
    return {f'SZ{i:06d}': make_fs(code=f'SZ{i:06d}', metrics={'roe': v})
            for i, v in enumerate(roes)}


def test_peer_percentile_all_ties_give_50():
    """回归：同业与目标全部相同时分位应为 50 而非 0（并列按半名次）。"""
    q = _peer_percentile('roe', 0.18, _peers(0.18, 0.18))
    assert q == 50.0


def test_peer_percentile_basic():
    peers = _peers(0.10, 0.12, 0.14)
    assert _peer_percentile('roe', 0.30, peers) == 100.0
    assert _peer_percentile('roe', 0.05, peers) == 0.0
    assert _peer_percentile('roe', 0.12, peers) == pytest.approx(50.0)  # 1 below + 1 tie


def test_peer_percentile_lower_better_metrics():
    peers = {code: make_fs(code=code, metrics={'debt_ratio': v})
             for code, v in [('SZ000000', 0.50), ('SZ000001', 0.60),
                             ('SZ000002', 0.70)]}
    assert _peer_percentile('debt_ratio', 0.40, peers) == 100.0
    assert _peer_percentile('debt_ratio', 0.80, peers) == 0.0


def test_peer_percentile_insufficient_or_none():
    assert _peer_percentile('roe', None, _peers(0.1, 0.2)) is None
    assert _peer_percentile('roe', 0.15, _peers(0.10)) is None   # 有效同业 <2
    assert _peer_percentile('roe', 0.15, {}) is None


# ---------------- score（含同业修正） ----------------

def test_score_with_peer_blend():
    """目标 roe=0.15（绝对分 80），两名同业均 0.10 → 分位 100 → 混合 90。"""
    fs = _scored_fs()
    peers = {f'SZ{i:06d}': make_fs(code=f'SZ{i:06d}', metrics={'roe': 0.10})
             for i in range(2)}
    s = score(fs, peers)
    assert s.subscores['roe'] == pytest.approx(90.0, abs=0.06)
    # 仅盈利维度受影响
    assert s.dims['盈利'] == pytest.approx(
        90.0 * 0.45 + 60.0 * 0.25 + 65.0 * 0.30, abs=0.06)
    assert s.dims['营运'] == pytest.approx(70.0, abs=0.06)


def test_score_to_dict_roundtrip():
    d = score(_scored_fs()).to_dict()
    assert set(d) == {'dims', 'composite', 'rating', 'subscores'}


# ---------------- score_delta ----------------

def test_score_delta():
    cur = ScoreCard(dims={'盈利': 80.0, '成长': 60.0}, composite=70.0,
                    rating='B+', subscores={})
    d = score_delta(cur, {'composite': 66.0, 'rating': 'C',
                          'dims': {'盈利': 75.0, '成长': 62.0}})
    assert d['composite'] == pytest.approx(4.0)
    assert d['rating_from'] == 'C' and d['rating_to'] == 'B+'
    assert d['dims'] == {'盈利': 5.0, '成长': -2.0}


def test_score_delta_no_prev():
    cur = ScoreCard(dims={}, composite=50.0, rating='B', subscores={})
    assert score_delta(cur, None) is None
    assert score_delta(cur, {'dims': {}}) is None


# ---------------- peer_stats ----------------

def test_peer_stats():
    peers = {c: make_fs(code=c, metrics={'roe': v}) for c, v in
             [('SZ000001', 0.10), ('SZ000002', 0.20), ('SZ000003', 0.30)]}
    st = peer_stats(peers, 'roe')
    assert st['mean'] == pytest.approx(0.20)
    assert st['median'] == pytest.approx(0.20)
    assert st['min'] == 0.10 and st['max'] == 0.30 and st['n'] == 3
    assert peer_stats(peers, 'gross_margin') == {}
