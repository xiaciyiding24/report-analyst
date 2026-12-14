# -*- coding: utf-8 -*-
"""word.py — 文档 IR → Word（python-docx，逐 run 写 eastAsia 中文字体）。"""
from __future__ import annotations

import os
import sys

sys.dont_write_bytecode = True

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
import fonts

C = config.COLORS_HEX


def render(doc: dict, path: str) -> str:
    from docx import Document
    from docx.shared import Cm, Pt, RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    d = Document()
    # 页边距 + 正文默认字体
    for sec in d.sections:
        sec.top_margin = Cm(2.0)
        sec.bottom_margin = Cm(2.0)
        sec.left_margin = Cm(2.2)
        sec.right_margin = Cm(2.2)
    normal = d.styles['Normal']
    _set_style_font(normal)

    def para(text, size=11, bold=False, color=C['text'], align=None, space_after=6):
        p = d.add_paragraph()
        r = p.add_run(text)
        fonts.set_docx_run_font(r, size_pt=size, bold=bold, color_hex=color)
        if align:
            p.alignment = align
        p.paragraph_format.space_after = Pt(space_after)
        return p

    # 封面标题
    tp = d.add_paragraph()
    tr = tp.add_run(doc['title'])
    fonts.set_docx_run_font(tr, size_pt=22, bold=True, color_hex=C['title'])
    tp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sp = d.add_paragraph()
    sr = sp.add_run(doc.get('subtitle', ''))
    fonts.set_docx_run_font(sr, size_pt=11, color_hex=C['subtitle'])
    sp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    d.add_paragraph()

    for blk in doc.get('blocks', []):
        t = blk['type']
        if t == 'h1':
            para(blk['text'], size=15, bold=True, color=C['title'], space_after=8)
        elif t == 'h2':
            para(blk['text'], size=12.5, bold=True, color=C['accent'], space_after=6)
        elif t == 'p':
            para(blk['text'], size=11)
        elif t == 'quote':
            p = d.add_paragraph()
            r = p.add_run(blk['text'])
            fonts.set_docx_run_font(r, size_pt=11, color_hex=C['subtitle'])
            p.paragraph_format.left_indent = Cm(0.6)
            p.paragraph_format.space_after = Pt(8)
        elif t == 'bullets':
            for item in blk['items']:
                p = d.add_paragraph(style='List Bullet')
                r = p.add_run(item)
                fonts.set_docx_run_font(r, size_pt=11, color_hex=C['text'])
        elif t == 'kv':
            _kv_table(d, blk)
        elif t == 'table':
            _table(d, blk['headers'], blk['rows'])
        elif t == 'image':
            _image(d, blk)
        elif t == 'pagebreak':
            d.add_page_break()
    d.save(path)
    return path


def _set_style_font(style):
    """给段落样式直接写中文字体（Normal 兜底，防表格/列表漏设）。"""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt
    cn = fonts.detect_cn_font() or 'Microsoft YaHei'
    en = fonts.detect_en_font() or 'Arial'
    style.font.name = en
    try:
        style.font.size = Pt(11)
    except Exception:
        pass
    rpr = style.element.get_or_add_rPr()
    rfonts = rpr.find(qn('w:rFonts'))
    if rfonts is None:
        rfonts = OxmlElement('w:rFonts')
        rpr.append(rfonts)
    rfonts.set(qn('w:eastAsia'), cn)
    rfonts.set(qn('w:ascii'), en)
    rfonts.set(qn('w:hAnsi'), en)


def _kv_table(d, blk, cols=3):
    pairs = blk['pairs']
    rows_n = (len(pairs) + cols - 1) // cols
    table = d.add_table(rows=rows_n, cols=cols * 2)
    table.style = 'Table Grid'
    for i, (k, v) in enumerate(pairs):
        r, c = divmod(i, cols)
        ck = table.cell(r, c * 2).paragraphs[0].add_run(str(k))
        fonts.set_docx_run_font(ck, size_pt=10, bold=True, color_hex=C['title'])
        cv = table.cell(r, c * 2 + 1).paragraphs[0].add_run(str(v))
        fonts.set_docx_run_font(cv, size_pt=10, color_hex=C['text'])
    d.add_paragraph()


def _table(d, headers, rows):
    from docx.shared import Pt
    table = d.add_table(rows=1, cols=len(headers))
    table.style = 'Table Grid'
    for j, h in enumerate(headers):
        cell = table.cell(0, j)
        r = cell.paragraphs[0].add_run(str(h))
        fonts.set_docx_run_font(r, size_pt=10, bold=True, color_hex='FFFFFF')
        _shade(cell, config.COLORS_HEX['header_bg'])
    for i, row in enumerate(rows):
        cells = table.add_row().cells
        for j, val in enumerate(row):
            r = cells[j].paragraphs[0].add_run(str(val))
            fonts.set_docx_run_font(r, size_pt=10, color_hex=config.COLORS_HEX['text'])
            if i % 2 == 1:
                _shade(cells[j], config.COLORS_HEX['zebra'])
    d.add_paragraph()


def _shade(cell, hex_color):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:fill'), hex_color)
    tcPr.append(shd)


def _image(d, blk):
    from docx.shared import Cm
    path = blk.get('path', '')
    if not path or not os.path.exists(path):
        return
    p = d.add_paragraph()
    p.alignment = 1
    run = p.add_run()
    run.add_picture(path, width=Cm(15.5))
    cap = blk.get('caption')
    if cap:
        cp = d.add_paragraph()
        cr = cp.add_run(cap)
        fonts.set_docx_run_font(cr, size_pt=9, color_hex=config.COLORS_HEX['muted'])
        cp.alignment = 1
