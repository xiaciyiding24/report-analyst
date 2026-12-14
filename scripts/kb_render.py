# -*- coding: utf-8 -*-
"""kb_render.py — AnalysisResult → 知识库 bundle（markdown 笔记 + 结构化 payload）。

bundle 契约：
  meta:    {code, name, period_key, period_label, generated, version}
  report:  {key, title, md}    主报告笔记
  compare: {key, title, md}    纵横对比笔记（有同业或历史时）
  news:    {key, title, md}    舆情笔记（有新闻时）
  scores:  {key, title, md}    评分明细（含机器可读行，供读回解析）
  payload: 结构化 dict（sqlite/json/csv 落盘 + kb_reader 读回用）
"""
from __future__ import annotations

import datetime
import os
import sys
from typing import Dict, List

sys.dont_write_bytecode = True

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from models import AnalysisResult
from normalize import fmt_pct, fmt_value


def _fv(key, v):
    return fmt_value(key, v, config.METRIC_META)


def stock_label(code: str, name: str) -> str:
    return f'{name}（{code}）' if name else code


def render_report_note(res: AnalysisResult) -> str:
    L = [f'# {stock_label(res.code[2:], res.name)} {res.period.label}解读', '',
         f'> 综合评分 {res.scores.composite:.0f} 分（{res.scores.rating}）｜'
         f'生成 {res.meta.get("generated", "")}' if res.scores else '', '']
    if res.summary:
        L += ['## 摘要', '', res.summary, '']
    L += ['## 核心指标', '', '| 指标 | 数值 |', '| ---- | ---- |']
    for mkey in config.CORE_METRICS:
        label = config.METRIC_META.get(mkey, (mkey,))[0]
        L.append(f'| {label} | {_fv(mkey, res.current.get(mkey))} |')
    L.append('')
    by_cat = {}
    for f in res.findings:
        by_cat.setdefault(f.category, []).append(f)
    for cat in ('亮点', '风险', '异动', '趋势'):
        if by_cat.get(cat):
            L += [f'## {cat}', '']
            L += [f'- **{f.title}**：{f.detail}' for f in by_cat[cat]]
            L.append('')
    if res.red_flags:
        L += ['## 财务红旗', '']
        L += [f"- {'★' * f['severity']} {f['flag']}：{f['detail']}" for f in res.red_flags]
        L.append('')
    return '\n'.join(L).strip() + '\n'


def render_compare_note(res: AnalysisResult) -> str:
    L = [f'# {stock_label(res.code[2:], res.name)} {res.period.label}纵横对比', '']
    vrows = res.vertical.get('rows', [])
    if vrows:
        L += ['## 纵向（同比/环比）', '', '| 指标 | 本期 | 上年同期 | 同比 | 环比 |',
              '| ---- | ---- | ---- | ---- | ---- |']
        for r in vrows:
            L.append(f"| {r['label']} | {_fv(r['metric'], r['current'])} | "
                     f"{_fv(r['metric'], r['prev_year'])} | "
                     f"{fmt_pct(r['yoy']) if r['yoy'] is not None else '-'} | "
                     f"{fmt_pct(r['qoq']) if r['qoq'] is not None else '-'} |")
        L.append('')
    hrows = res.horizontal.get('rows', [])
    if hrows:
        L += ['## 横向（同业对标）', '',
              '| 指标 | 本公司 | 同业中位 | 排名 | 分位 | 判定 |',
              '| ---- | ---- | ---- | ---- | ---- | ---- |']
        for r in hrows:
            rank = f"{r['rank']}/{r['total']}" if r.get('rank') else '-'
            pct = f"{r['percentile']:.0f}%" if r.get('percentile') is not None else '-'
            L.append(f"| {r['label']} | {_fv(r['metric'], r['target'])} | "
                     f"{_fv(r['metric'], r['median'])} | {rank} | {pct} | {r.get('verdict', '-')} |")
        L.append('')
    for cat, title in (('共性', '相同点'), ('差异', '不同点')):
        finds = [f for f in res.findings if f.category == cat]
        if finds:
            L += [f'## {title}', ''] + [f'- {f.detail}' for f in finds] + ['']
    if res.anomalies:
        L += ['## 科目异动', '']
        L += [f"- {a['label']}：同比 {a['yoy']:+.1%}" for a in res.anomalies[:10]]
        L.append('')
    return '\n'.join(L).strip() + '\n'


def render_news_note(res: AnalysisResult) -> str:
    from source_news import sentiment_label
    L = [f'# {stock_label(res.code[2:], res.name)} {res.period.label}期间舆情', '']
    agg = res.meta.get('news_sentiment') or {}
    if agg:
        L += [f"> 共 {agg.get('total', 0)} 条：正面 {agg.get('positive', 0)} / "
              f"中性 {agg.get('neutral', 0)} / 负面 {agg.get('negative', 0)}，"
              f"平均情感 {agg.get('avg', 0):+.2f}", '']
    for n in res.news:
        L.append(f"- [{n.published[:10]}] [{sentiment_label(n.sentiment)}] "
                 f"{n.title}（{n.source}）" + (f' [链接]({n.url})' if n.url else ''))
    return '\n'.join(L).strip() + '\n'


def render_scores_note(res: AnalysisResult) -> str:
    s = res.scores
    L = [f'# {stock_label(res.code[2:], res.name)} {res.period.label}量化评分', '',
         f'综合评分 {s.composite:.1f} 分（{s.rating}）', '',
         '| 维度 | 得分 |', '| ---- | ---- |']
    for d, v in s.dims.items():
        L.append(f'| {d} | {v:.1f} |')
    L += ['', '## 子指标得分', '']
    for k, v in s.subscores.items():
        L.append(f'- {k}: {v}')
    d = (res.meta or {}).get('score_delta')
    if d:
        L += ['', f"较上期：{d['composite']:+.1f} 分"
                  f"（{d.get('rating_from', '-')}→{d.get('rating_to', '-')}）"]
    # 机器可读行（kb_reader.parse_score_history 解析）：dims 必须是
    # "维度:得分,维度:得分" 的 CSV 形式，不能用 dict repr
    dims_csv = ','.join(f'{k}:{v}' for k, v in s.dims.items())
    L += ['', f'<!-- score: period={res.period.key} composite={s.composite} '
              f'rating={s.rating} dims={dims_csv} -->']
    return '\n'.join(L).strip() + '\n'


def build_bundle(res: AnalysisResult) -> Dict:
    """AnalysisResult → bundle；无有效内容返回 {}。"""
    meta = {'code': res.code, 'name': res.name,
            'period_key': res.period.key, 'period_label': res.period.label,
            'generated': datetime.datetime.now().strftime('%Y-%m-%d %H:%M'),
            'version': config.VERSION}
    res.meta.update({k: meta[k] for k in ('generated',) if k not in res.meta})
    label = stock_label(res.code[2:], res.name)
    bundle: Dict = {'meta': meta}
    bundle['report'] = {
        'key': f"report:{res.code}:{res.period.key}",
        'title': f'{label} {res.period.label}解读',
        'md': render_report_note(res)}
    if res.vertical.get('rows') or res.horizontal.get('rows'):
        bundle['compare'] = {
            'key': f"compare:{res.code}:{res.period.key}",
            'title': f'{label} {res.period.label}纵横对比',
            'md': render_compare_note(res)}
    if res.news:
        bundle['news'] = {
            'key': f"news:{res.code}:{res.period.key}",
            'title': f'{label} {res.period.label}期间舆情',
            'md': render_news_note(res)}
    if res.scores:
        bundle['scores'] = {
            'key': f"scores:{res.code}:{res.period.key}",
            'title': f'{label} {res.period.label}量化评分',
            'md': render_scores_note(res)}
    bundle['payload'] = {
        'code': res.code, 'name': res.name,
        'period_key': res.period.key, 'period_label': res.period.label,
        'metrics': {k: v for k, v in res.current.metrics.items()
                    if isinstance(v, (int, float))},
        'scores': res.scores.to_dict() if res.scores else None,
        'findings': [f.to_dict() for f in res.findings],
        'red_flags': res.red_flags,
        'news_sentiment': res.meta.get('news_sentiment'),
        'generated': meta['generated'],
    }
    return bundle if len(bundle) > 2 else {}


def doc_items(bundle: Dict) -> List[tuple]:
    """(key, title, md) 列表（联网适配器共用，保持 sections 顺序稳定）。"""
    out = []
    for sec in ('report', 'compare', 'news', 'scores'):
        if sec in bundle:
            n = bundle[sec]
            out.append((n['key'], n['title'], n['md']))
    return out
