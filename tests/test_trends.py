# -*- coding: utf-8 -*-
"""test_trends.py — CAGR / 连续增长 / 斜率 / 拐点 / 多期趋势画像。"""
from __future__ import annotations

import pytest

from conftest import make_fs
from trends import (build_trends, cagr, growth_streak, series_values, slope,
                    trend_label, turning_points)


# ---------------- 基础函数 ----------------

def test_cagr():
    assert cagr([100.0, 121.0], 2) == pytest.approx(0.10)
    assert cagr([100.0, 121.0], 1) == pytest.approx(0.21)
    assert cagr([100.0], 1) is None
    assert cagr([], 3) is None
    assert cagr([-100.0, 50.0], 2) is None   # 初值非正
    assert cagr([100.0, 0.0], 2) is None     # 末值非正
    assert cagr([100.0, 121.0], 0) is None   # 年数非法


def test_growth_streak():
    assert growth_streak([1, 2, 3, 4]) == 3
    assert growth_streak([3, 1, 2, 3]) == 2
    assert growth_streak([1, 2, 3, 2]) == 0
    assert growth_streak([5]) == 0
    assert growth_streak([]) == 0
    assert growth_streak([2, 2, 2]) == 0


def test_slope():
    assert slope([1, 2, 3]) == pytest.approx(1.0)
    assert slope([5, 5, 5]) == pytest.approx(0.0)
    assert slope([3, 1]) == pytest.approx(-2.0)
    assert slope([7]) is None
    assert slope([]) is None


def test_turning_points():
    assert turning_points([1, 3, 2, 4]) == [1, 2]
    assert turning_points([1, 2, 3]) == []
    assert turning_points([3, 2, 1]) == []
    assert turning_points([1, 2]) == []


def test_trend_label():
    assert trend_label(None) == '数据不足'
    assert trend_label(1.0) == '上行'
    assert trend_label(-1.0) == '下行'
    assert trend_label(0.0) == '平稳'
    # rel_scale 相对阈值：收入 1e9 量级时斜率 5e6 仍视为平稳
    assert trend_label(5e6, rel_scale=1e9) == '平稳'
    assert trend_label(2e7, rel_scale=1e9) == '上行'


# ---------------- series_values ----------------

def test_series_values_sorts_and_skips_none():
    s_new = make_fs(year=2024, metrics={'revenue': 300.0})
    s_mid = make_fs(year=2023, metrics={'revenue': None})
    s_old = make_fs(year=2022, metrics={'revenue': 100.0})
    vals = series_values([s_new, s_mid, s_old], 'revenue')
    assert vals == [100.0, 300.0]
    assert series_values([s_new, s_old], 'revenue', ascending=False) == [300.0, 100.0]


# ---------------- build_trends ----------------

def _annual_series():
    """2020-2024 年报序列（新→旧）：营收净利稳步增长，2022 现金流拐点。"""
    rows = [
        (2024, 300.0, 60.0, 60.0, 0.30, 0.20, 0.40),
        (2023, 260.0, 50.0, 50.0, 0.29, 0.19, 0.42),
        (2022, 220.0, 40.0, 20.0, 0.28, 0.18, 0.44),
        (2021, 180.0, 30.0, 30.0, 0.27, 0.17, 0.46),
        (2020, 150.0, 20.0, 25.0, 0.26, 0.16, 0.48),
    ]
    out = []
    for year, rev, np_, ocf, gm, roe, dr in rows:
        out.append(make_fs(year=year,
                           income={'revenue': rev, 'net_profit': np_, 'ocf': ocf},
                           metrics={'gross_margin': gm, 'roe': roe,
                                    'debt_ratio': dr}))
    return out


def test_build_trends_shape_and_direction():
    t = build_trends(_annual_series())
    for key in ('revenue', 'net_profit', 'ocf', 'gross_margin', 'roe',
                'debt_ratio'):
        block = t[key]
        assert set(block) == {'values', 'slope', 'label', 'streak',
                              'turning_points'}
    assert t['revenue']['values'] == [150.0, 180.0, 220.0, 260.0, 300.0]
    assert t['revenue']['label'] == '上行'
    assert t['revenue']['streak'] == 4
    assert t['debt_ratio']['label'] == '下行'   # 连年下降


def test_build_trends_cagr_and_turning_points():
    t = build_trends(_annual_series())
    # 5 期 → years=4；150 → 300
    assert t['revenue_cagr'] == pytest.approx((300 / 150) ** 0.25 - 1)
    assert t['net_profit_cagr'] == pytest.approx((60 / 20) ** 0.25 - 1)
    # ocf: 25,30,20,50,60 → 下标 1 由增转降、下标 2 由降转增
    assert t['ocf']['turning_points'] == [1, 2]


def test_build_trends_insufficient_data():
    t = build_trends([make_fs(year=2024, income={'revenue': 100.0})])
    assert t['revenue']['label'] == '数据不足'
    assert t['revenue_cagr'] is None
    assert t['revenue']['slope'] is None
