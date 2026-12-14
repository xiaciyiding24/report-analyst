# -*- coding: utf-8 -*-
"""trends.py — 多期趋势分析：CAGR / 连续增长 / 拐点 / 斜率。"""
from __future__ import annotations

import sys
from typing import Dict, List, Optional

sys.dont_write_bytecode = True

from models import FinancialSet


def cagr(values: List[float], years: float) -> Optional[float]:
    """(末/初)^(1/年数)-1；初值<=0 或数据不足返回 None。"""
    vals = [v for v in values if v is not None]
    if len(vals) < 2 or years <= 0 or vals[0] <= 0 or vals[-1] <= 0:
        return None
    return (vals[-1] / vals[0]) ** (1.0 / years) - 1


def growth_streak(values: List[float]) -> int:
    """时间升序序列末尾连续正增长期数。"""
    vals = [v for v in values if v is not None]
    streak = 0
    for i in range(len(vals) - 1, 0, -1):
        if vals[i] > vals[i - 1]:
            streak += 1
        else:
            break
    return streak


def slope(values: List[float]) -> Optional[float]:
    """最小二乘斜率（升序序列，x=0..n-1），数据不足 None。"""
    vals = [v for v in values if v is not None]
    n = len(vals)
    if n < 2:
        return None
    xs = list(range(n))
    mx, my = sum(xs) / n, sum(vals) / n
    denom = sum((x - mx) ** 2 for x in xs)
    if denom == 0:
        return None
    return sum((x - mx) * (v - my) for x, v in zip(xs, vals)) / denom


def turning_points(values: List[float]) -> List[int]:
    """拐点下标（升序序列）：由增转降或由降转增的位置。"""
    vals = [v for v in values if v is not None]
    pts = []
    for i in range(1, len(vals) - 1):
        d1, d2 = vals[i] - vals[i - 1], vals[i + 1] - vals[i]
        if d1 * d2 < 0:
            pts.append(i)
    return pts


def trend_label(s: Optional[float], rel_scale: float = 0.0) -> str:
    if s is None:
        return '数据不足'
    threshold = abs(rel_scale) * 0.01 if rel_scale else 0.0
    if s > threshold:
        return '上行'
    if s < -threshold:
        return '下行'
    return '平稳'


def series_values(series: List[FinancialSet], key: str, ascending: bool = True) -> List:
    """从 FinancialSet 序列（新→旧）提取指标序列（默认转为旧→新升序）。"""
    vals = [(s.period.sort_key, s.get(key)) for s in series]
    vals = [(k, v) for k, v in vals if v is not None]
    vals.sort(key=lambda kv: kv[0])
    out = [v for _, v in vals]
    return out if ascending else list(reversed(out))


def build_trends(series: List[FinancialSet]) -> Dict:
    """对同类型报告期序列构建趋势画像。

    series: 新→旧的 FinancialSet 列表（同 kind 或混合按 sort_key 排序）。
    """
    out: Dict = {}
    for key in ('revenue', 'net_profit', 'ocf', 'gross_margin', 'roe', 'debt_ratio'):
        vals = series_values(series, key)
        s = slope(vals)
        out[key] = {
            'values': vals,
            'slope': s,
            'label': trend_label(s, abs(vals[-1]) if vals else 0),
            'streak': growth_streak(vals),
            'turning_points': turning_points(vals),
        }
    # CAGR（年报口径：首末期差年数）
    rev_vals = series_values(series, 'revenue')
    np_vals = series_values(series, 'net_profit')
    years = max(1, len(rev_vals) - 1)
    out['revenue_cagr'] = cagr(rev_vals, years)
    out['net_profit_cagr'] = cagr(np_vals, years)
    return out
