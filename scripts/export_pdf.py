# -*- coding: utf-8 -*-
"""pdf.py — 文档 IR → PDF（reportlab 注册 CJK TTF，杜绝乱码）。

字体策略：fonts.register_reportlab_font() 找到并注册系统中文 TTF/TTC；
找不到时抛 FontNotFound（带指引），绝不产出乱码文件。
"""
from __future__ import annotations

import os
import sys

sys.dont_write_bytecode = True

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
import fonts


def render(doc: dict, path: str) -> str:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import cm
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table,
                                    TableStyle, Image, PageBreak)

    cn = fonts.register_reportlab_font()
    C = config.COLORS_HEX

    def st(name, size, bold=False, color='#262626', leading=None, align=0):
        return ParagraphStyle(name, fontName=cn, fontSize=size, textColor=colors.HexColor(color),
                              leading=leading or size * 1.55, alignment=align,
                              spaceAfter=6)

    st_title = st('t', 20, color='#' + C['title'], align=1)
    st_sub = st('s', 10.5, color='#' + C['subtitle'], align=1)
    st_h1 = st('h1', 14.5, color='#' + C['title'])
    st_h2 = st('h2', 12, color='#' + C['accent'])
    st_p = st('p', 10.5)
    st_q = st('q', 10.5, color='#595959')
    st_cap = st('cap', 9, color='#808080', align=1)

    story = [Paragraph(doc['title'], st_title), Paragraph(doc.get('subtitle', ''), st_sub),
             Spacer(1, 0.4 * cm)]

    for blk in doc.get('blocks', []):
        t = blk['type']
        if t == 'h1':
            story.append(Paragraph(blk['text'], st_h1))
        elif t == 'h2':
            story.append(Paragraph(blk['text'], st_h2))
        elif t == 'p':
            story.append(Paragraph(_esc(blk['text']), st_p))
        elif t == 'quote':
            story.append(Paragraph(_esc(blk['text']), st_q))
        elif t == 'bullets':
            for item in blk['items']:
                story.append(Paragraph('• ' + _esc(item), st_p))
        elif t == 'kv':
            _kv(story, blk, cn, colors, Table, TableStyle, C)
        elif t == 'table':
            _table(story, blk, cn, colors, Table, TableStyle, C)
        elif t == 'image':
            p = blk.get('path', '')
            if p and os.path.exists(p):
                from PIL import Image as PILImage  # 取宽高比
                try:
                    with PILImage.open(p) as im:
                        w, h = im.size
                except Exception:
                    w, h = 800, 420
                width = 15.5 * cm
                story.append(Image(p, width=width, height=width * h / w))
                if blk.get('caption'):
                    story.append(Paragraph(_esc(blk['caption']), st_cap))
        elif t == 'pagebreak':
            story.append(PageBreak())

    SimpleDocTemplate(path, pagesize=A4,
                      leftMargin=2 * cm, rightMargin=2 * cm,
                      topMargin=1.8 * cm, bottomMargin=1.8 * cm,
                      title=doc['title']).build(story)
    return path


def _esc(text: str) -> str:
    return (text or '').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def _cell(text, style, Paragraph):
    return Paragraph(_esc(str(text)), style)


def _kv(story, blk, cn, colors, Table, TableStyle, C, cols=3):
    from reportlab.lib.units import cm
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph
    sk = ParagraphStyle('kvk', fontName=cn, fontSize=9.5, textColor=colors.HexColor('#1F4E78'))
    sv = ParagraphStyle('kvv', fontName=cn, fontSize=9.5)
    pairs = blk['pairs']
    data = []
    for i in range(0, len(pairs), cols):
        row = []
        for k, v in pairs[i:i + cols]:
            row += [_cell(k, sk, Paragraph), _cell(v, sv, Paragraph)]
        while len(row) < cols * 2:
            row += ['', '']
        data.append(row)
    tbl = Table(data, colWidths=[3.2 * cm, 4.6 * cm] * cols)
    tbl.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#DDDDDD')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 4), ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]))
    story += [tbl, _spacer()]


def _table(story, blk, cn, colors, Table, TableStyle, C):
    from reportlab.lib.units import cm
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph
    sh = ParagraphStyle('th', fontName=cn, fontSize=9.5,
                        textColor=colors.white, alignment=1)
    sc = ParagraphStyle('tc', fontName=cn, fontSize=9)
    ncol = len(blk['headers'])
    width = 16.5 * cm
    data = [[_cell(h, sh, Paragraph) for h in blk['headers']]]
    for row in blk['rows']:
        data.append([_cell(c, sc, Paragraph) for c in row])
    tbl = Table(data, colWidths=[width / ncol] * ncol, repeatRows=1)
    style = [
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#' + C['header_bg'])),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#CCCCCC')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 4), ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1),
         [colors.white, colors.HexColor('#' + C['zebra'])]),
    ]
    tbl.setStyle(TableStyle(style))
    story += [tbl, _spacer()]


def _spacer():
    from reportlab.lib.units import cm
    from reportlab.platypus import Spacer
    return Spacer(1, 0.25 * cm)
