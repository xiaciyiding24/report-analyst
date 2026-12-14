# -*- coding: utf-8 -*-
"""ppt.py — 文档 IR → PPT（python-pptx，latin+ea 双字体）。

版式：封面 → 每个 h1 一节（内容页自动分流：表格页/图片页/要点页）。
表格行数过多自动截断（防溢出），图片按 16:9 内容区缩放。
"""
from __future__ import annotations

import os
import sys

sys.dont_write_bytecode = True

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
import fonts

C = config.COLORS_HEX
MAX_TABLE_ROWS = 12


def _rgb(hex_):
    from pptx.dml.color import RGBColor
    return RGBColor.from_string(hex_.lstrip('#'))


def render(doc: dict, path: str) -> str:
    from pptx import Presentation
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # 封面
    s = prs.slides.add_slide(blank)
    _text(s, 1.0, 2.4, 11.3, 1.2, doc['title'], 32, True, C['title'], center=True)
    _text(s, 1.0, 3.8, 11.3, 0.6, doc.get('subtitle', ''), 14, False, C['subtitle'], center=True)

    # 按 h1 分节
    sections = []
    cur = None
    for blk in doc.get('blocks', []):
        if blk['type'] == 'h1':
            cur = {'title': blk['text'], 'blocks': []}
            sections.append(cur)
        elif cur is not None:
            cur['blocks'].append(blk)
    for sec in sections:
        _render_section(prs, blank, sec['title'], sec['blocks'])

    prs.save(path)
    return path


def _render_section(prs, blank, title, blocks):
    """一节内容：连续 p/bullets/kv 合并成要点页；table/image 各占一页。"""
    text_buf: list = []

    def flush_text():
        if not text_buf:
            return
        s = prs.slides.add_slide(blank)
        _header(s, title)
        _bullets(s, text_buf)
        text_buf.clear()

    for blk in blocks:
        t = blk['type']
        if t == 'quote':
            text_buf.append(('quote', blk['text']))
        elif t == 'p':
            text_buf.append(('p', blk['text']))
        elif t == 'h2':
            text_buf.append(('h2', blk['text']))
        elif t == 'bullets':
            text_buf += [('b', i) for i in blk['items']]
        elif t == 'kv':
            text_buf += [('b', f'{k}：{v}') for k, v in blk['pairs']]
        elif t == 'table':
            flush_text()
            s = prs.slides.add_slide(blank)
            _header(s, title)
            _table(s, blk['headers'], blk['rows'])
        elif t == 'image':
            flush_text()
            p = blk.get('path', '')
            if p and os.path.exists(p):
                s = prs.slides.add_slide(blank)
                _header(s, title + (f' · {blk.get("caption")}' if blk.get('caption') else ''))
                _image(s, p)
        elif t == 'pagebreak':
            flush_text()
    flush_text()


def _header(slide, title):
    _text(slide, 0.4, 0.25, 12.5, 0.7, title, 22, True, C['title'])


def _text(slide, x, y, w, h, text, size, bold, color, center=False):
    from pptx.util import Inches, Pt
    from pptx.enum.text import PP_ALIGN
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    if center:
        p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = text
    fonts.set_pptx_run_font(r, size_pt=size, bold=bold, color_hex=color)
    return box


def _bullets(slide, items):
    from pptx.util import Inches, Pt
    box = slide.shapes.add_textbox(Inches(0.6), Inches(1.1), Inches(12.1), Inches(6.0))
    tf = box.text_frame
    tf.word_wrap = True
    first = True
    for kind, text in items[:28]:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        if kind == 'h2':
            r = p.add_run(); r.text = text
            fonts.set_pptx_run_font(r, size_pt=17, bold=True, color_hex=C['accent'])
            p.space_before = Pt(10)
        elif kind == 'quote':
            r = p.add_run(); r.text = '【摘要】' + text
            fonts.set_pptx_run_font(r, size_pt=14, bold=False, color_hex=C['subtitle'])
        elif kind == 'p':
            r = p.add_run(); r.text = text
            fonts.set_pptx_run_font(r, size_pt=14, color_hex=C['text'])
        else:
            r = p.add_run(); r.text = '• ' + text
            fonts.set_pptx_run_font(r, size_pt=13.5, color_hex=C['text'])
            p.space_after = Pt(4)


def _table(slide, headers, rows):
    from pptx.util import Inches, Pt
    rows = rows[:MAX_TABLE_ROWS]
    ncol = len(headers)
    shape = slide.shapes.add_table(len(rows) + 1, ncol,
                                   Inches(0.5), Inches(1.15),
                                   Inches(12.3), Inches(min(5.9, 0.42 * (len(rows) + 1))))
    tbl = shape.table
    for j, h in enumerate(headers):
        cell = tbl.cell(0, j)
        cell.fill.solid()
        cell.fill.fore_color.rgb = _rgb(C['header_bg'])
        p = cell.text_frame.paragraphs[0]
        r = p.add_run(); r.text = str(h)
        fonts.set_pptx_run_font(r, size_pt=12, bold=True, color_hex='FFFFFF')
    for i, row in enumerate(rows, start=1):
        for j, val in enumerate(row):
            cell = tbl.cell(i, j)
            p = cell.text_frame.paragraphs[0]
            r = p.add_run(); r.text = str(val)
            fonts.set_pptx_run_font(r, size_pt=11, color_hex=C['text'])


def _image(slide, path):
    from pptx.util import Inches
    slide.shapes.add_picture(path, Inches(1.6), Inches(1.15), width=Inches(10.1))
