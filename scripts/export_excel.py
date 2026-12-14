# -*- coding: utf-8 -*-
"""excel.py — AnalysisResult → Excel 结构化数据表（openpyxl）。

Sheets：核心指标 / 纵向对比 / 横向对比 / 科目异动 / 五维评分 / 财务红旗 / 新闻舆情。
"""
from __future__ import annotations

import os
import sys

sys.dont_write_bytecode = True

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from normalize import fmt_pct, fmt_value


def _fv(key, v):
    return fmt_value(key, v, config.METRIC_META)


def _style_header(ws, row=1):
    from openpyxl.styles import Font, PatternFill
    for cell in ws[row]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor=config.COLORS_HEX['header_bg'])


def _sheet(wb, title, headers, rows):
    ws = wb.create_sheet(title)
    ws.append(headers)
    for r in rows:
        ws.append(list(r))
    _style_header(ws)
    for i, h in enumerate(headers, 1):
        ws.column_dimensions[chr(64 + i) if i <= 26 else 'A'].width = max(12, len(str(h)) * 2 + 4)
    return ws


def render(res, path: str) -> str:
    from openpyxl import Workbook
    wb = Workbook()
    wb.remove(wb.active)
    cur = res.current

    _sheet(wb, '核心指标', ['指标', '数值'],
           [(config.METRIC_META.get(k, (k,))[0], _fv(k, cur.get(k)))
            for k in config.CORE_METRICS])

    vrows = res.vertical.get('rows', [])
    _sheet(wb, '纵向对比', ['指标', '本期', '上年同期', '同比', '环比'],
           [(r['label'], _fv(r['metric'], r['current']), _fv(r['metric'], r['prev_year']),
             fmt_pct(r['yoy']) if r['yoy'] is not None else '-',
             fmt_pct(r['qoq']) if r['qoq'] is not None else '-') for r in vrows])

    hrows = res.horizontal.get('rows', [])
    if hrows:
        _sheet(wb, '横向对比', ['指标', '本公司', '同业中位', '排名', '分位', '判定'],
               [(r['label'], _fv(r['metric'], r['target']), _fv(r['metric'], r['median']),
                 f"{r['rank']}/{r['total']}" if r.get('rank') else '-',
                 f"{r['percentile']:.0f}%" if r.get('percentile') is not None else '-',
                 r.get('verdict', '-')) for r in hrows])

    if res.anomalies:
        _sheet(wb, '科目异动', ['科目', '上年同期', '本期', '同比'],
               [(a['label'], _fv(a['metric'], a['prev']), _fv(a['metric'], a['current']),
                 fmt_pct(a['yoy'])) for a in res.anomalies])

    if res.scores:
        s = res.scores
        _sheet(wb, '五维评分', ['维度', '得分'],
               [(d, round(v, 1)) for d, v in s.dims.items()]
               + [('综合', s.composite), ('评级', s.rating)])

    if res.red_flags:
        _sheet(wb, '财务红旗', ['红旗', '严重度', '说明'],
               [(f['flag'], f['severity'], f['detail']) for f in res.red_flags])

    if res.news:
        _sheet(wb, '新闻舆情', ['日期', '标题', '来源', '情感分', '链接'],
               [(n.published[:10], n.title, n.source, n.sentiment, n.url) for n in res.news])

    wb.save(path)
    return path
