# -*- coding: utf-8 -*-
"""charts.py — matplotlib 图表集（中文安全）。

红线：渲染前必须 fonts.register_matplotlib()；PNG 输出到 config.charts_dir()
（skill 包外）。任何一张图失败只跳过该图并记录，不拖垮导出。
"""
from __future__ import annotations

import logging
import os
import sys
from typing import Dict, List, Optional

sys.dont_write_bytecode = True

import config
import fonts
from models import AnalysisResult
from normalize import fmt_yi

log = logging.getLogger('report-analyst.charts')

C = config.COLORS_HEX


def _out(name: str, out_dir: Optional[str]) -> str:
    d = out_dir or str(config.charts_dir())
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, name)


def _plt():
    import matplotlib
    matplotlib.use('Agg', force=True)
    import matplotlib.pyplot as plt
    fonts.register_matplotlib()
    return plt


def _hist(res: AnalysisResult, metric: str):
    """从 vertical.history 取 (labels, values) 旧→新。"""
    hist = (res.vertical.get('history') or {}).get(metric) or []
    labels = [h['period'] for h in hist]
    vals = [h['value'] for h in hist]
    return labels, vals


def chart_revenue_profit(res: AnalysisResult, out_dir=None) -> Optional[str]:
    labels, rev = _hist(res, 'revenue')
    _, profit = _hist(res, 'net_profit')
    if len(labels) < 2:
        return None
    plt = _plt()
    fig, ax1 = plt.subplots(figsize=(8, 4.2))
    x = range(len(labels))
    ax1.bar([i - 0.2 for i in x], [v / 1e8 for v in rev], width=0.4,
            color='#2E75B6', label='营业总收入(亿)')
    ax1.bar([i + 0.2 for i in x], [v / 1e8 for v in profit], width=0.4,
            color='#00B050', label='归母净利润(亿)')
    ax1.set_xticks(list(x))
    ax1.set_xticklabels(labels, fontsize=9)
    ax1.legend(fontsize=9, loc='upper left')
    ax1.set_title(f'{res.name} 营收与净利趋势', fontsize=12)
    ax1.grid(axis='y', alpha=0.3)
    path = _out(f'{res.code}_{res.period.key}_rev_profit.png', out_dir)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def chart_profitability(res: AnalysisResult, out_dir=None) -> Optional[str]:
    labels, gm = _hist(res, 'gross_margin')
    _, nm = _hist(res, 'net_margin')
    _, roe = _hist(res, 'roe')
    if len(labels) < 2:
        return None
    plt = _plt()
    fig, ax = plt.subplots(figsize=(8, 4.2))
    for vals, name, color in ((gm, '毛利率', '#1F4E78'), (nm, '净利率', '#2E75B6'),
                              (roe, 'ROE', '#C00000')):
        ax.plot(labels, [v * 100 if v is not None else None for v in vals],
                marker='o', linewidth=2, label=name, color=color)
    ax.set_ylabel('%')
    ax.set_title(f'{res.name} 盈利能力趋势', fontsize=12)
    ax.legend(fontsize=9)
    ax.grid(alpha=0.3)
    ax.tick_params(axis='x', labelsize=9)
    path = _out(f'{res.code}_{res.period.key}_profitability.png', out_dir)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def chart_score_radar(res: AnalysisResult, out_dir=None) -> Optional[str]:
    if not res.scores:
        return None
    plt = _plt()
    dims = list(res.scores.dims.keys())
    vals = [res.scores.dims[d] for d in dims]
    prev = None
    if res.prev_scores and res.prev_scores.get('dims'):
        prev = [res.prev_scores['dims'].get(d) for d in dims]
        if any(v is None for v in prev):
            prev = None
    import math
    angles = [n / float(len(dims)) * 2 * math.pi for n in range(len(dims))]
    vals += vals[:1]
    angles += angles[:1]
    fig, ax = plt.subplots(figsize=(5.2, 5.2), subplot_kw=dict(polar=True))
    ax.plot(angles, vals, 'o-', linewidth=2, color='#1F4E78', label='本期')
    ax.fill(angles, vals, alpha=0.25, color='#2E75B6')
    if prev:
        prev = prev + prev[:1]
        ax.plot(angles, prev, 'o--', linewidth=1.5, color='#C00000', label='上期')
    ax.set_xticks(angles[:-1])
    ax.set_xticklabels(dims, fontsize=11)
    ax.set_ylim(0, 100)
    ax.set_title(f'五维评分雷达（{res.scores.composite:.0f} 分 {res.scores.rating}）',
                 fontsize=12, pad=16)
    ax.legend(fontsize=9, loc='lower right')
    path = _out(f'{res.code}_{res.period.key}_radar.png', out_dir)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def chart_peer_bars(res: AnalysisResult, out_dir=None) -> Optional[str]:
    rows = (res.horizontal.get('rows') or [])
    rows = [r for r in rows if r['metric'] in ('revenue', 'net_profit', 'roe', 'gross_margin')]
    if not rows or not res.peer_financials:
        return None
    plt = _plt()
    fig, axes = plt.subplots(1, len(rows), figsize=(3.2 * len(rows), 4))
    if len(rows) == 1:
        axes = [axes]
    names = [res.name] + [p.name for p in res.peers if p.code in res.peer_financials]
    for ax, r in zip(axes, rows):
        vals = [r['target']] + [r['peers'].get(p.code) for p in res.peers
                                if p.code in res.peer_financials]
        pairs = [(n, v) for n, v in zip(names, vals) if v is not None]
        if not pairs:
            continue
        ns, vs = zip(*pairs)
        unit = config.METRIC_META.get(r['metric'], ('', '', True, 2))[1]
        scale = 1e8 if unit == 'yuan' else (100 if unit == 'pct' else 1)
        colors = ['#C00000'] + ['#2E75B6'] * (len(ns) - 1)
        ax.bar(ns, [v / scale if unit == 'yuan' else v * scale for v in vs], color=colors)
        ax.set_title(r['label'] + ('(亿)' if unit == 'yuan' else ''), fontsize=11)
        ax.tick_params(axis='x', labelsize=8, rotation=30)
        ax.grid(axis='y', alpha=0.3)
    fig.suptitle(f'{res.name} 同业对比（红=目标）', fontsize=12)
    path = _out(f'{res.code}_{res.period.key}_peers.png', out_dir)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def chart_cashflow_quality(res: AnalysisResult, out_dir=None) -> Optional[str]:
    labels, profit = _hist(res, 'net_profit')
    _, ocf = _hist(res, 'ocf')
    if len(labels) < 2 or not ocf:
        return None
    plt = _plt()
    fig, ax = plt.subplots(figsize=(8, 4.2))
    x = range(len(labels))
    w = 0.38
    ax.bar([i - w / 2 for i in x], [v / 1e8 for v in profit], width=w,
           label='归母净利润(亿)', color='#1F4E78')
    ax.bar([i + w / 2 for i in x], [(v or 0) / 1e8 for v in ocf], width=w,
           label='经营现金流(亿)', color='#00B050')
    ax.set_xticks(list(x))
    ax.set_xticklabels(labels, fontsize=9)
    ax.axhline(0, color='#808080', linewidth=0.8)
    ax.legend(fontsize=9)
    ax.set_title(f'{res.name} 利润 vs 现金流（含金量检验）', fontsize=12)
    ax.grid(axis='y', alpha=0.3)
    path = _out(f'{res.code}_{res.period.key}_cash.png', out_dir)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def chart_dupont(res: AnalysisResult, out_dir=None) -> Optional[str]:
    cur = res.current
    keys = [('dupont_margin', '净利率', 100), ('dupont_turnover', '总资产周转率', 1),
            ('dupont_leverage', '权益乘数', 1), ('roe', 'ROE', 100)]
    vals, names = [], []
    for k, label, scale in keys:
        v = cur.get(k)
        if v is not None:
            vals.append(v * scale)
            names.append(label + ('(%)' if scale == 100 else ''))
    if len(vals) < 3:
        return None
    plt = _plt()
    fig, ax = plt.subplots(figsize=(7, 3.6))
    ax.bar(names, vals, color=['#1F4E78', '#2E75B6', '#808080', '#C00000'])
    for i, v in enumerate(vals):
        ax.text(i, v, f'{v:.2f}', ha='center', va='bottom', fontsize=10)
    ax.set_title(f'{res.name} 杜邦分解', fontsize=12)
    ax.grid(axis='y', alpha=0.3)
    path = _out(f'{res.code}_{res.period.key}_dupont.png', out_dir)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def chart_anomalies(res: AnalysisResult, out_dir=None) -> Optional[str]:
    if not res.anomalies:
        return None
    items = res.anomalies[:10]
    plt = _plt()
    fig, ax = plt.subplots(figsize=(8, 0.45 * len(items) + 1.6))
    labels = [a['label'] for a in items][::-1]
    vals = [a['yoy'] * 100 for a in items][::-1]
    colors = ['#00B050' if v >= 0 else '#FF0000' for v in vals]
    ax.barh(labels, vals, color=colors)
    ax.axvline(0, color='#262626', linewidth=0.8)
    for i, v in enumerate(vals):
        ax.text(v + (1 if v >= 0 else -1), i, f'{v:+.0f}%',
                va='center', ha='left' if v >= 0 else 'right', fontsize=9)
    ax.set_title(f'{res.name} 科目异动雷达（同比%）', fontsize=12)
    ax.grid(axis='x', alpha=0.3)
    ax.tick_params(axis='y', labelsize=9)
    path = _out(f'{res.code}_{res.period.key}_anomaly.png', out_dir)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


BUILDERS = [
    ('revenue_profit', chart_revenue_profit),
    ('profitability', chart_profitability),
    ('score_radar', chart_score_radar),
    ('peer_bars', chart_peer_bars),
    ('cashflow', chart_cashflow_quality),
    ('dupont', chart_dupont),
    ('anomalies', chart_anomalies),
]


def build_all(res: AnalysisResult, out_dir=None) -> Dict[str, str]:
    """生成全部图表 → {name: path}；单图失败仅记录。"""
    fonts.register_matplotlib()
    out: Dict[str, str] = {}
    for name, fn in BUILDERS:
        try:
            p = fn(res, out_dir)
            if p:
                out[name] = p
        except Exception as e:
            log.warning('图表 %s 生成失败: %s', name, e)
    return out
