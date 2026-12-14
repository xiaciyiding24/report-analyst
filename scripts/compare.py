# -*- coding: utf-8 -*-
"""compare.py — 纵向对比（同比/环比/异动）与横向对比（同业对标/共性差异）。"""
from __future__ import annotations

import statistics
import sys
from typing import Dict, List, Optional

sys.dont_write_bytecode = True

import config
from models import FinancialSet
from normalize import safe_div, yoy


def vertical(current: FinancialSet, series: List[FinancialSet],
             metrics: Optional[List[str]] = None) -> Dict:
    """纵向对比：本期 vs 上年同期 vs 上一报告期 + 多期序列。

    series: 同类型历史期（新→旧），含本期则跳过重复。
    返回 {'rows': [{metric,label,current,prev_year,yoy,prev_quarter,qoq}],
          'history': {metric: [旧→新...]}}。
    """
    metrics = metrics or config.CORE_METRICS
    prev_year = next((s for s in series
                      if s.period.key == current.period.prev_year().key), None)
    prev_q = next((s for s in series
                   if s.period.key == current.period.prev_quarter().key), None)
    rows = []
    for mkey in metrics:
        label = config.METRIC_META.get(mkey, (mkey,))[0]
        cur = current.get(mkey)
        py = prev_year.get(mkey) if prev_year else None
        pq = prev_q.get(mkey) if prev_q else None
        rows.append({
            'metric': mkey, 'label': label, 'current': cur,
            'prev_year': py, 'yoy': yoy(cur, py),
            'prev_quarter': pq, 'qoq': yoy(cur, pq),
        })
    history = {}
    all_series = sorted([s for s in series if s.period.key != current.period.key]
                        + [current], key=lambda s: s.period.sort_key)
    for mkey in metrics:
        history[mkey] = [{'period': s.period.label, 'value': s.get(mkey)}
                         for s in all_series if s.get(mkey) is not None]
    return {'rows': rows, 'history': history,
            'has_prev_year': prev_year is not None,
            'has_prev_quarter': prev_q is not None}


def _rank_desc(values: List[float], v: float, higher_better: bool) -> int:
    """v 在 values 中的名次（1 起），按指标方向排序。"""
    vs = sorted([x for x in values if x is not None], reverse=higher_better)
    for i, x in enumerate(vs):
        if x == v:
            return i + 1
    return len(vs)


def horizontal(current: FinancialSet, peer_fs: Dict[str, FinancialSet],
               peer_names: Optional[Dict[str, str]] = None,
               metrics: Optional[List[str]] = None) -> Dict:
    """横向对比：目标 vs 同业同期指标对标。

    返回 {'rows': [{metric,label,target,peers:{code:val},rank,total,median,
                    percentile,diff_median,verdict}]}。
    """
    metrics = metrics or config.PEER_METRICS
    rows = []
    for mkey in metrics:
        label, unit, higher, _ = config.METRIC_META.get(mkey, (mkey, '', True, 2))
        target = current.get(mkey)
        peers = {c: fs.get(mkey) for c, fs in peer_fs.items()}
        vals = [v for v in peers.values() if v is not None]
        median = statistics.median(vals) if vals else None
        # 排名/分位的分母必须用实际参与取值的家数（同业缺值时 < 同业总数），
        # 否则分位会虚高甚至 >100%，且目标唯一有值时 rank=1 会误判「领先」。
        total = len(vals) + (1 if target is not None else 0)
        rank = _rank_desc(vals + [target], target, bool(higher)) if target is not None else None
        percentile = round((total - rank) / (total - 1) * 100, 1) if rank and total > 1 else None
        diff = None
        if target is not None and median not in (None, 0):
            diff = (target - median) / abs(median)
        if rank is None:
            verdict = '缺数据'
        elif not vals:
            verdict = '缺同业数据'
        elif total > 1 and rank == 1:
            verdict = '领先'
        elif percentile is not None and percentile <= 25:
            verdict = '落后'
        else:
            verdict = '居中'
        rows.append({'metric': mkey, 'label': label, 'target': target,
                     'peers': peers, 'rank': rank, 'total': total, 'median': median,
                     'percentile': percentile, 'diff_median': diff, 'verdict': verdict})
    return {'rows': rows, 'peer_count': len(peer_fs)}


def _z(value: float, vals: List[float]) -> Optional[float]:
    vals = [v for v in vals if v is not None]
    if len(vals) < 2 or value is None:
        return None
    mu, sigma = statistics.mean(vals), statistics.pstdev(vals)
    if sigma == 0:
        return 0.0
    return (value - mu) / sigma


def commons_diffs(current: FinancialSet, peer_fs: Dict[str, FinancialSet],
                  metrics: Optional[List[str]] = None) -> tuple:
    """相同点 / 不同点提炼。

    共性：目标与同业 z 分数 |z|<Z_COMMON（与群体一致），或同比方向一致率 ≥ 2/3。
    差异：|z|≥1 的指标（显著异于同业），或增速方向与多数同业相反。
    返回 (commons, diffs)，元素 {metric,label,detail,z}。
    """
    metrics = metrics or config.PEER_METRICS
    commons, diffs = [], []
    for mkey in metrics:
        label = config.METRIC_META.get(mkey, (mkey,))[0]
        target = current.get(mkey)
        vals = [fs.get(mkey) for fs in peer_fs.values() if fs.get(mkey) is not None]
        if target is None or len(vals) < 2:
            continue
        z = _z(target, vals + [target])
        if z is None:
            continue
        if abs(z) < config.Z_COMMON:
            commons.append({'metric': mkey, 'label': label, 'z': round(z, 2),
                            'detail': f'{label}与同业群体基本一致（z={z:+.2f}）'})
        elif abs(z) >= 1.0:
            direction = '显著高于' if z > 0 else '显著低于'
            diffs.append({'metric': mkey, 'label': label, 'z': round(z, 2),
                          'detail': f'{label}{direction}同业（z={z:+.2f}）'})
    commons.sort(key=lambda x: abs(x['z']))
    diffs.sort(key=lambda x: -abs(x['z']))
    return commons, diffs


def anomaly_lines(current: FinancialSet, prev_year: Optional[FinancialSet],
                  threshold: float = config.YOY_ALERT) -> List[Dict]:
    """科目异动雷达：三大报表关键科目 |同比| ≥ threshold。"""
    if prev_year is None:
        return []
    watch = {
        'income': [('revenue', '营业总收入'), ('operate_cost', '营业成本'),
                   ('sale_expense', '销售费用'), ('manage_expense', '管理费用'),
                   ('rd_expense', '研发费用'), ('finance_expense', '财务费用'),
                   ('net_profit', '归母净利润'), ('deducted_profit', '扣非净利润')],
        'balance': [('monetary', '货币资金'), ('accounts_rece', '应收账款'),
                    ('inventory', '存货'), ('goodwill', '商誉'),
                    ('short_loan', '短期借款'), ('long_loan', '长期借款'),
                    ('total_assets', '总资产'), ('total_liab', '总负债')],
        'cashflow': [('ocf', '经营现金流'), ('capex', '资本开支'),
                     ('icf', '投资现金流'), ('fcf_fin', '筹资现金流')],
    }
    out = []
    for section, items in watch.items():
        cur_d = getattr(current, section, {})
        prev_d = getattr(prev_year, section, {})
        for key, label in items:
            cur, prev = cur_d.get(key), prev_d.get(key)
            rate = yoy(cur, prev)
            if rate is not None and abs(rate) >= threshold:
                out.append({'section': section, 'metric': key, 'label': label,
                            'current': cur, 'prev': prev, 'yoy': rate,
                            'direction': '增' if rate > 0 else '降'})
    out.sort(key=lambda x: -abs(x['yoy']))
    return out
