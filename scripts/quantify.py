# -*- coding: utf-8 -*-
"""quantify.py — 五维量化评分（盈利/成长/偿债/营运/现金流）+ 综合评级。

设计：每个维度 = 若干子指标分段线性映射到 0-100 后加权；维度再按权重合成
综合分；可选同业分位数修正（目标在同业中的分位与绝对分各占 50%）。
评级：A+ ≥85 / A ≥75 / B+ ≥65 / B ≥55 / C ≥45 / D <45。
"""
from __future__ import annotations

import statistics
import sys
from typing import Dict, List, Optional, Tuple

sys.dont_write_bytecode = True

from models import FinancialSet, ScoreCard
from normalize import clamp

# 分段线性锚点：[(x, score), ...] 单调递增（指标→得分）
def _lin(points: List[Tuple[float, float]], x: Optional[float]) -> Optional[float]:
    if x is None:
        return None
    xs = sorted(points)
    if x <= xs[0][0]:
        return xs[0][1]
    if x >= xs[-1][0]:
        return xs[-1][1]
    for (x0, y0), (x1, y1) in zip(xs, xs[1:]):
        if x0 <= x <= x1:
            if x1 == x0:
                return y1
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return xs[-1][1]


# 子指标评分规则：metric -> (锚点, 维度内权重)
DIMENSIONS: Dict[str, Dict] = {
    '盈利': {
        'weight': 0.30,
        'subs': {
            'roe':          ([(-0.1, 0), (0, 20), (0.05, 45), (0.10, 65), (0.15, 80), (0.25, 95), (0.35, 100)], 0.45),
            'gross_margin': ([(0, 20), (0.15, 40), (0.30, 60), (0.50, 80), (0.70, 95)], 0.25),
            'net_margin':   ([(-0.1, 0), (0, 20), (0.05, 45), (0.10, 65), (0.20, 85), (0.35, 100)], 0.30),
        },
    },
    '成长': {
        'weight': 0.25,
        'subs': {
            'revenue_yoy':    ([(-0.3, 5), (-0.1, 25), (0, 45), (0.10, 60), (0.25, 80), (0.50, 95), (1.0, 100)], 0.5),
            'net_profit_yoy': ([(-0.5, 5), (-0.2, 25), (0, 45), (0.15, 65), (0.35, 85), (0.8, 100)], 0.5),
        },
    },
    '偿债': {
        'weight': 0.15,
        'subs': {
            'debt_ratio':    ([(0.9, 5), (0.7, 30), (0.55, 55), (0.40, 75), (0.25, 90), (0.10, 95)], 0.5),
            'current_ratio': ([(0.5, 10), (1.0, 45), (1.5, 65), (2.0, 80), (3.0, 95)], 0.25),
            'interest_cover': ([(0, 5), (1, 30), (3, 60), (8, 85), (20, 100)], 0.25),
        },
    },
    '营运': {
        'weight': 0.15,
        'subs': {
            'asset_turnover': ([(0.1, 15), (0.3, 40), (0.6, 65), (1.0, 85), (1.5, 95)], 0.5),
            'ccc':            ([(400, 5), (250, 30), (150, 55), (80, 75), (30, 90), (0, 95)], 0.5),
        },
    },
    '现金流': {
        'weight': 0.15,
        'subs': {
            'net_cash_ratio':    ([(-1, 5), (0, 30), (0.5, 55), (0.8, 75), (1.0, 85), (1.5, 100)], 0.5),
            'cash_income_ratio': ([(0.5, 15), (0.8, 45), (1.0, 65), (1.2, 85), (1.5, 95)], 0.25),
            'fcf_margin':        ([(-0.2, 10), (0, 40), (0.05, 60), (0.15, 85), (0.3, 100)], 0.25),
        },
    },
}

RATINGS = [(85, 'A+'), (75, 'A'), (65, 'B+'), (55, 'B'), (45, 'C'), (0, 'D')]


def rating_of(composite: float) -> str:
    for threshold, r in RATINGS:
        if composite >= threshold:
            return r
    return 'D'


def _derived(fs: FinancialSet, key: str) -> Optional[float]:
    """评分专用派生指标（不写入 metrics）。"""
    if key == 'fcf_margin':
        fcf, rev = fs.get('fcf'), fs.get('revenue')
        if fcf is not None and rev not in (None, 0):
            return fcf / rev
        return None
    return fs.get(key)


def score(fs: FinancialSet, peer_fs: Optional[Dict[str, FinancialSet]] = None) -> ScoreCard:
    """计算五维评分。peer_fs 提供时用同业分位做 50% 修正。"""
    dims: Dict[str, float] = {}
    subs_all: Dict[str, float] = {}
    for dim, spec in DIMENSIONS.items():
        acc, wsum = 0.0, 0.0
        for metric, (anchors, w) in spec['subs'].items():
            v = _derived(fs, metric)
            s = _lin(anchors, v)
            if peer_fs:
                q = _peer_percentile(metric, v, peer_fs)
                if s is not None and q is not None:
                    s = 0.5 * s + 0.5 * q
            if s is not None:
                acc += s * w
                wsum += w
                subs_all[metric] = round(s, 1)
        dims[dim] = round(clamp(acc / wsum), 1) if wsum else 0.0
    composite = round(clamp(sum(dims[d] * DIMENSIONS[d]['weight'] for d in dims)), 1)
    return ScoreCard(dims=dims, composite=composite, rating=rating_of(composite),
                     subscores=subs_all)


def _peer_percentile(metric: str, v: Optional[float],
                     peer_fs: Dict[str, FinancialSet]) -> Optional[float]:
    if v is None:
        return None
    vals = [_derived(p, metric) for p in peer_fs.values()]
    vals = [x for x in vals if x is not None]
    if len(vals) < 2:
        return None
    higher_better = metric not in ('debt_ratio', 'ccc')
    if higher_better:
        below = sum(1 for x in vals if x < v)
        ties = sum(1 for x in vals if x == v)
    else:
        below = sum(1 for x in vals if x > v)
        ties = sum(1 for x in vals if x == v)
    # 并列按半名次计，避免全员相同（或并列领先）时分位被打到 0
    return clamp((below + 0.5 * ties) / len(vals) * 100)


def score_delta(cur: ScoreCard, prev: Optional[Dict]) -> Optional[Dict]:
    """与上期评分快照对比：prev = ScoreCard.to_dict()。"""
    if not prev or 'composite' not in prev:
        return None
    d = {'composite': round(cur.composite - prev['composite'], 1),
         'rating_from': prev.get('rating'), 'rating_to': cur.rating,
         'dims': {}}
    for dim, v in cur.dims.items():
        pv = (prev.get('dims') or {}).get(dim)
        if pv is not None:
            d['dims'][dim] = round(v - pv, 1)
    return d


def peer_stats(peer_fs: Dict[str, FinancialSet], metric: str) -> Dict:
    """同业指标统计（均值/中位/极值），供解读引擎引用。"""
    vals = [p.get(metric) for p in peer_fs.values()]
    vals = [v for v in vals if v is not None]
    if not vals:
        return {}
    return {'mean': statistics.mean(vals), 'median': statistics.median(vals),
            'min': min(vals), 'max': max(vals), 'n': len(vals)}
