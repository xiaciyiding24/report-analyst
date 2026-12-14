# -*- coding: utf-8 -*-
"""test_compare.py — 纵向对比 / 横向对标 / 共性差异 / 科目异动雷达。"""
from __future__ import annotations

import pytest

from conftest import make_fs
from compare import anomaly_lines, commons_diffs, horizontal, vertical
from config import YOY_ALERT


# ---------------- vertical ----------------

def _mk(year, kind, rev, np_, gm):
    return make_fs(year=year, kind=kind,
                   income={'revenue': rev, 'net_profit': np_},
                   metrics={'gross_margin': gm})


def test_vertical_prev_year_and_history():
    cur = _mk(2024, 'A', 300.0, 60.0, 0.30)
    series = [_mk(2023, 'A', 250.0, 40.0, 0.28),
              _mk(2022, 'A', 200.0, 30.0, 0.26)]
    v = vertical(cur, series)
    assert v['has_prev_year'] is True
    row = next(r for r in v['rows'] if r['metric'] == 'revenue')
    assert row['current'] == 300.0 and row['prev_year'] == 250.0
    assert row['yoy'] == pytest.approx(0.20)
    assert row['prev_quarter'] is None and row['qoq'] is None
    hist = v['history']['revenue']
    assert [h['period'] for h in hist] == ['2022年报', '2023年报', '2024年报']
    assert [h['value'] for h in hist] == [200.0, 250.0, 300.0]


def test_vertical_prev_quarter_qoq():
    cur = _mk(2024, 'A', 300.0, 60.0, 0.30)
    series = [_mk(2023, 'A', 250.0, 40.0, 0.28),
              _mk(2024, 'Q3', 280.0, 52.0, 0.29)]
    v = vertical(cur, series)
    assert v['has_prev_quarter'] is True
    row = next(r for r in v['rows'] if r['metric'] == 'revenue')
    assert row['prev_quarter'] == 280.0
    assert row['qoq'] == pytest.approx(300 / 280 - 1)


def test_vertical_no_history():
    cur = _mk(2024, 'A', 300.0, 60.0, 0.30)
    v = vertical(cur, [])
    assert v['has_prev_year'] is False and v['has_prev_quarter'] is False
    assert all(r['yoy'] is None for r in v['rows'])


def test_vertical_current_not_duplicated_in_history():
    cur = _mk(2024, 'A', 300.0, 60.0, 0.30)
    v = vertical(cur, [cur, _mk(2023, 'A', 250.0, 40.0, 0.28)])
    assert len(v['history']['revenue']) == 2


# ---------------- horizontal ----------------

def _peers():
    return {
        'SZ000858': make_fs(code='SZ000858', name='同业A',
                            metrics={'roe': 0.18, 'debt_ratio': 0.42,
                                     'revenue': 250.0}),
        'SZ000568': make_fs(code='SZ000568', name='同业B',
                            metrics={'roe': 0.20, 'debt_ratio': 0.38,
                                     'revenue': 220.0}),
        'SH600809': make_fs(code='SH600809', name='同业C',
                            metrics={'roe': 0.12, 'debt_ratio': 0.45,
                                     'revenue': 180.0}),
    }


def test_horizontal_rank_and_verdict():
    target = make_fs(metrics={'roe': 0.30, 'debt_ratio': 0.20, 'revenue': 300.0})
    h = horizontal(target, _peers(), metrics=['roe', 'debt_ratio', 'revenue'])
    assert h['peer_count'] == 3
    rows = {r['metric']: r for r in h['rows']}
    roe = rows['roe']
    assert roe['rank'] == 1 and roe['total'] == 4
    assert roe['percentile'] == 100.0 and roe['verdict'] == '领先'
    assert roe['median'] == 0.18
    dr = rows['debt_ratio']  # 越低越好
    assert dr['rank'] == 1 and dr['verdict'] == '领先'
    assert dr['peers']['SZ000858'] == 0.42


def test_horizontal_worst_and_middle():
    target = make_fs(metrics={'roe': 0.10, 'revenue': 200.0})
    h = horizontal(target, _peers(), metrics=['roe', 'revenue'])
    rows = {r['metric']: r for r in h['rows']}
    assert rows['roe']['verdict'] == '落后'      # percentile 0
    assert rows['roe']['rank'] == 4
    rev = rows['revenue']                        # 250,220,180 同业 → 200 排第 3
    assert rev['rank'] == 3
    assert rev['percentile'] == pytest.approx(33.3, abs=0.1)
    assert rev['verdict'] == '居中'


def test_horizontal_missing_target():
    target = make_fs(metrics={})
    h = horizontal(target, _peers(), metrics=['roe'])
    r = h['rows'][0]
    assert r['rank'] is None and r['verdict'] == '缺数据'


def test_horizontal_missing_some_peers():
    """部分同业缺该指标时：仅以有效值参与排名，分母用实际参与家数。"""
    peers = _peers()
    peers['SH600809'].metrics.pop('roe')
    target = make_fs(metrics={'roe': 0.19})
    r = horizontal(target, peers, metrics=['roe'])['rows'][0]
    # 有效参与者 = 2 家有值同业 + 目标 = 3（不是同业总数+1 的 4）
    assert r['total'] == 3 and r['rank'] == 2
    assert r['percentile'] == pytest.approx(50.0)
    assert r['peers']['SH600809'] is None
    assert r['median'] == pytest.approx(0.19)


# ---------------- commons_diffs ----------------

def test_commons_when_close_to_peers():
    target = make_fs(metrics={'roe': 0.21})
    peers = {'A': make_fs(code='SZ000001', metrics={'roe': 0.20}),
             'B': make_fs(code='SZ000002', metrics={'roe': 0.21}),
             'C': make_fs(code='SZ000003', metrics={'roe': 0.22})}
    commons, diffs = commons_diffs(target, peers, metrics=['roe'])
    assert len(commons) == 1 and not diffs
    assert '基本一致' in commons[0]['detail']


def test_diffs_when_far_from_peers():
    target = make_fs(metrics={'roe': 0.40})
    peers = {'A': make_fs(code='SZ000001', metrics={'roe': 0.10}),
             'B': make_fs(code='SZ000002', metrics={'roe': 0.12}),
             'C': make_fs(code='SZ000003', metrics={'roe': 0.14})}
    commons, diffs = commons_diffs(target, peers, metrics=['roe'])
    assert not commons and len(diffs) == 1
    assert '显著高于' in diffs[0]['detail'] and diffs[0]['z'] > 1


def test_commons_diffs_need_two_peer_values():
    target = make_fs(metrics={'roe': 0.40})
    peers = {'A': make_fs(code='SZ000001', metrics={'roe': 0.10})}
    commons, diffs = commons_diffs(target, peers, metrics=['roe'])
    assert not commons and not diffs


def test_commons_diffs_sorted_by_abs_z():
    """两个指标都显著异于同业 → 均入差异，按 |z| 降序。"""
    target = make_fs(metrics={'roe': 0.90, 'net_margin': 0.02})
    peers = {
        'A': make_fs(code='SZ000001', metrics={'roe': 0.10, 'net_margin': 0.13}),
        'B': make_fs(code='SZ000002', metrics={'roe': 0.11, 'net_margin': 0.14}),
        'C': make_fs(code='SZ000003', metrics={'roe': 0.12, 'net_margin': 0.11}),
    }
    _, diffs = commons_diffs(target, peers)
    assert len(diffs) == 2
    assert all(abs(d['z']) >= 1.0 for d in diffs)
    roe_z = next(d['z'] for d in diffs if d['metric'] == 'roe')
    nm_z = next(d['z'] for d in diffs if d['metric'] == 'net_margin')
    assert abs(roe_z) > abs(nm_z)
    assert [d['metric'] for d in diffs] == ['roe', 'net_margin']


# ---------------- anomaly_lines ----------------

def test_anomaly_lines_none_prev():
    assert anomaly_lines(make_fs(income={'revenue': 1.0}), None) == []


def test_anomaly_lines_detection_and_sort():
    cur = make_fs(income={'revenue': 150.0, 'net_profit': 30.0},
                  balance={'inventory': 80.0, 'monetary': 100.0},
                  cashflow={'ocf': 40.0})
    prev = make_fs(year=2023, income={'revenue': 100.0, 'net_profit': 25.0},
                   balance={'inventory': 50.0, 'monetary': 90.0},
                   cashflow={'ocf': 35.0})
    out = anomaly_lines(cur, prev)
    by_metric = {a['metric']: a for a in out}
    # 存货 +60%、营收 +50% 触发；货币资金 +11%、净利 +20%、经营现金流 +14% 不触发
    assert set(by_metric) == {'inventory', 'revenue'}
    assert by_metric['inventory']['direction'] == '增'
    assert out[0]['metric'] == 'inventory'        # 按 |同比| 降序
    assert abs(YOY_ALERT - 0.30) < 1e-9


def test_anomaly_lines_negative_direction():
    cur = make_fs(cashflow={'ocf': 10.0})
    prev = make_fs(year=2023, cashflow={'ocf': 40.0})
    out = anomaly_lines(cur, prev)
    assert len(out) == 1
    assert out[0]['direction'] == '降' and out[0]['yoy'] == pytest.approx(-0.75)


def test_anomaly_lines_custom_threshold():
    cur = make_fs(income={'revenue': 115.0})
    prev = make_fs(year=2023, income={'revenue': 100.0})
    assert anomaly_lines(cur, prev, threshold=0.30) == []
    assert len(anomaly_lines(cur, prev, threshold=0.10)) == 1
