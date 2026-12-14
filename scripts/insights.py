# -*- coding: utf-8 -*-
"""insights.py — 规则引擎：把指标/对比/趋势/红旗翻译成结构化中文解读。

产出 Finding 列表（亮点/风险/异动/趋势/共性/差异）+ 一段式摘要。
所有规则纯函数，可单测；阈值集中在 RULE 表，便于调参。
"""
from __future__ import annotations

import sys
from typing import Dict, List, Optional

sys.dont_write_bytecode = True

import config
from models import AnalysisResult, Finding, FinancialSet
from normalize import fmt_pct, fmt_yi

CATE_ORDER = {'亮点': 0, '风险': 1, '异动': 2, '趋势': 3, '共性': 4, '差异': 5}


def _f(key: str, v) -> str:
    from normalize import fmt_value
    return fmt_value(key, v, config.METRIC_META)


def rule_highlights(cur: FinancialSet, res: AnalysisResult) -> List[Finding]:
    out = []
    ry, ny = cur.get('revenue_yoy'), cur.get('net_profit_yoy')
    if ry is not None and ny is not None and ry > 0 and ny > 0:
        sev = 5 if ry > 0.2 and ny > 0.2 else 4
        out.append(Finding('亮点', '营收净利双增长',
                           f"营收同比 {fmt_pct(ry)}、归母净利同比 {fmt_pct(ny)}，量利齐升。",
                           sev, 'revenue_yoy', {'revenue_yoy': ry, 'net_profit_yoy': ny}))
    roe = cur.get('roe')
    if roe is not None and roe >= 0.15:
        sev = 5 if roe >= 0.20 else 4
        out.append(Finding('亮点', 'ROE 优秀', f'ROE(摊薄) {fmt_pct(roe)}，资本回报能力强。',
                           sev, 'roe', {'roe': roe}))
    ncr = cur.get('net_cash_ratio')
    if ncr is not None and ncr >= 1.0:
        out.append(Finding('亮点', '利润含金量高',
                           f'净现比 {ncr:.2f}，经营现金流覆盖净利润。', 4, 'net_cash_ratio',
                           {'net_cash_ratio': ncr}))
    gm = cur.get('gross_margin')
    prev = res.vertical.get('rows', [])
    gm_row = next((r for r in prev if r['metric'] == 'gross_margin'), None)
    if gm is not None and gm_row and gm_row.get('prev_year') is not None:
        delta = gm - gm_row['prev_year']
        if delta >= 0.02:
            out.append(Finding('亮点', '毛利率提升',
                               f"毛利率 {fmt_pct(gm)}，同比提升 {delta * 100:.1f} 个百分点。",
                               3, 'gross_margin', {'delta_pp': delta * 100}))
    if res.horizontal.get('rows'):
        leads = [r for r in res.horizontal['rows'] if r.get('verdict') == '领先']
        if len(leads) >= 2:
            names = '、'.join(r['label'] for r in leads[:3])
            out.append(Finding('亮点', '同业领先',
                               f'{names} 等 {len(leads)} 项指标位列同业第一。',
                               4, '', {'metrics': [r['metric'] for r in leads]}))
    return out


def rule_risks(cur: FinancialSet, res: AnalysisResult) -> List[Finding]:
    out = []
    for fl in res.red_flags:
        out.append(Finding('风险', fl['flag'], fl['detail'], fl['severity'],
                           evidence=dict(fl)))
    ry = cur.get('revenue_yoy')
    if ry is not None and ry < 0:
        out.append(Finding('风险', '营收下滑', f'营收同比 {fmt_pct(ry)}，需关注需求与份额变化。',
                           4, 'revenue_yoy', {'revenue_yoy': ry}))
    dr_row = next((r for r in res.vertical.get('rows', []) if r['metric'] == 'debt_ratio'), None)
    if dr_row and dr_row.get('current') is not None and dr_row.get('prev_year') is not None:
        delta = dr_row['current'] - dr_row['prev_year']
        if delta >= 0.05:
            out.append(Finding('风险', '杠杆上行',
                               f"资产负债率同比上行 {delta * 100:.1f} 个百分点至 "
                               f"{fmt_pct(dr_row['current'])}。", 3, 'debt_ratio',
                               {'delta_pp': delta * 100}))
    return out


def rule_anomalies(cur: FinancialSet, res: AnalysisResult) -> List[Finding]:
    out = []
    for a in res.anomalies[:6]:
        sev = 4 if abs(a['yoy']) >= 1.0 else 3
        out.append(Finding('异动', f"{a['label']}{a['direction']}幅 {abs(a['yoy']):.0%}",
                           f"{a['label']}由 {_f(a['metric'], a['prev'])} 变为 "
                           f"{_f(a['metric'], a['current'])}，同比 {a['yoy']:+.1%}。",
                           sev, a['metric'], dict(a)))
    return out


def rule_trends(cur: FinancialSet, res: AnalysisResult) -> List[Finding]:
    out = []
    t = res.trends
    rc, nc = t.get('revenue_cagr'), t.get('net_profit_cagr')
    if rc is not None:
        sev = 3
        word = '扩张' if rc > 0.05 else ('收缩' if rc < -0.05 else '平稳')
        out.append(Finding('趋势', f'营收趋势{word}',
                           f'近年营收 CAGR {fmt_pct(rc)}，趋势{word}。', sev, 'revenue',
                           {'cagr': rc}))
    if nc is not None and abs(nc) >= 0.05:
        word = '上行' if nc > 0 else '承压'
        out.append(Finding('趋势', f'盈利趋势{word}',
                           f'归母净利 CAGR {fmt_pct(nc)}。', 3, 'net_profit', {'cagr': nc}))
    rev_t = t.get('revenue') or {}
    if rev_t.get('streak', 0) >= 3:
        out.append(Finding('趋势', '连续增长',
                           f"营收已连续 {rev_t['streak']} 期正增长。", 3, 'revenue',
                           {'streak': rev_t['streak']}))
    return out


def rule_peer_common_diff(cur: FinancialSet, res: AnalysisResult) -> List[Finding]:
    out = []
    for c in res.commons[:4]:
        out.append(Finding('共性', f'{c["label"]}与同业一致', c['detail'], 2,
                           c['metric'], dict(c)))
    for d in res.diffs[:6]:
        sev = 4 if abs(d['z']) >= 2 else 3
        out.append(Finding('差异', f'{d["label"]}异于同业', d['detail'], sev,
                           d['metric'], dict(d)))
    return out


def generate(res: AnalysisResult) -> List[Finding]:
    cur = res.current
    findings: List[Finding] = []
    findings += rule_highlights(cur, res)
    findings += rule_risks(cur, res)
    findings += rule_anomalies(cur, res)
    findings += rule_trends(cur, res)
    findings += rule_peer_common_diff(cur, res)
    findings.sort(key=lambda f: (CATE_ORDER.get(f.category, 9), -f.severity))
    res.findings = findings
    return findings


def summarize(res: AnalysisResult) -> str:
    """一段式总评：评分定调 + 双端摘取（最强亮点/最重风险）+ 趋势收尾。"""
    cur = res.current
    parts = []
    if res.scores:
        s = res.scores
        parts.append(f"{res.name}{res.period.label}综合评分 {s.composite:.0f} 分（{s.rating} 级）"
                     f"，盈利 {s.dims.get('盈利', 0):.0f} / 成长 {s.dims.get('成长', 0):.0f} / "
                     f"偿债 {s.dims.get('偿债', 0):.0f} / 营运 {s.dims.get('营运', 0):.0f} / "
                     f"现金流 {s.dims.get('现金流', 0):.0f}")
    hl = [f for f in res.findings if f.category == '亮点']
    rk = [f for f in res.findings if f.category == '风险']
    if hl:
        parts.append('亮点：' + '；'.join(f.detail for f in hl[:2]))
    if rk:
        parts.append('风险：' + '；'.join(f.detail for f in rk[:2]))
    rc = res.trends.get('revenue_cagr')
    if rc is not None:
        parts.append(f'趋势上营收 CAGR {fmt_pct(rc)}')
    summary = '。'.join(parts) + ('。' if parts else '')
    res.summary = summary
    return summary


def by_category(findings: List[Finding]) -> Dict[str, List[Finding]]:
    out: Dict[str, List[Finding]] = {}
    for f in findings:
        out.setdefault(f.category, []).append(f)
    return out
