# -*- coding: utf-8 -*-
"""test_exporters.py — 统一 IR + 六格式导出（字体/图表红线专项）。"""
from __future__ import annotations

import os

import pytest

from conftest import make_fs
from models import AnalysisResult, ReportPeriod


# ---------------- document IR ----------------

def test_build_document_structure(res):
    from export_document import build_document
    doc = build_document(res, {})
    assert '解读报告' in doc['title'] and '演示股份' in doc['title']
    assert doc['subtitle'].startswith('生成时间')
    h1s = [b['text'] for b in doc['blocks'] if b['type'] == 'h1']
    assert h1s[0] == '摘要'
    for sec in ('一、核心指标总览', '二、量化评分', '三、纵向对比（与历史同期）',
                '四、横向对比（与同业公司）', '五、科目异动雷达',
                '六、现金流与盈利质量', '七、财务红旗体检', '八、亮点与风险解读'):
        assert sec in h1s
    assert h1s[-1] == '附录'
    assert any(b['type'] == 'pagebreak' for b in doc['blocks'])
    kv = next(b for b in doc['blocks'] if b['type'] == 'kv')
    assert len(kv['pairs']) >= 10


def test_build_document_sections_with_news_and_charts(res):
    from export_document import build_document
    res.news = res.news or [type('N', (), {'published': '2025-03-01 10:00',
                                           'title': '标题', 'source': '测试源',
                                           'sentiment': 0.5})()]
    charts = {'score_radar': 'x.png', 'revenue_profit': 'y.png'}
    doc = build_document(res, charts)
    h1s = [b['text'] for b in doc['blocks'] if b['type'] == 'h1']
    assert '九、相关新闻舆情' in h1s
    imgs = [b for b in doc['blocks'] if b['type'] == 'image']
    assert {b['path'] for b in imgs} == {'x.png', 'y.png'}


# ---------------- markdown / html ----------------

def test_markdown_render(res, out_dir):
    from export_document import build_document
    from export_markdown import render, to_markdown
    doc = build_document(res, {})
    md = to_markdown(doc)
    assert md.startswith('# ')
    assert '| 指标 | 数值 |' in md and '## 一、核心指标总览' in md
    path = os.path.join(str(out_dir), 'a.md')
    assert render(doc, path) == path
    with open(path, encoding='utf-8') as f:
        assert f.read() == md


def test_html_render_escapes_and_charts(res, out_dir):
    import export_html as html_mod
    from export_document import build_document
    doc = build_document(res, {})
    doc['title'] = 'T&<b>'
    html_text = html_mod.to_html(doc)
    assert 'T&amp;&lt;b&gt;' in html_text
    assert 'charset="utf-8"' in html_text
    assert '<img' not in html_text           # 无图表时不出现空图
    # 传入存在的 PNG → base64 内嵌
    png = os.path.join(str(out_dir), 'c.png')
    with open(png, 'wb') as f:
        f.write(b'\x89PNG\r\n\x1a\nfake')
    doc2 = build_document(res, {'score_radar': png})
    html2 = html_mod.to_html(doc2)
    assert 'data:image/png;base64,' in html2
    path = os.path.join(str(out_dir), 'a.html')
    html_mod.render(doc2, path)
    assert os.path.exists(path)


# ---------------- word ----------------

def _docx_all_runs(doc):
    from docx.oxml.ns import qn
    for p in doc.paragraphs:
        for r in p.runs:
            yield r
    for t in doc.tables:
        for row in t.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    for r in p.runs:
                        yield r


def test_word_render_eastasia_fonts(res, out_dir):
    from docx import Document
    from docx.oxml.ns import qn
    from export_document import build_document
    from export_word import render
    doc = build_document(res, {})
    path = os.path.join(str(out_dir), 'a.docx')
    render(doc, path)
    d = Document(path)
    text_runs = [r for r in _docx_all_runs(d) if r.text.strip()]
    assert text_runs, 'Word 应包含正文 run'
    for r in text_runs:
        rpr = r._r.rPr
        assert rpr is not None, f'run 缺 rPr: {r.text[:20]}'
        rfonts = rpr.find(qn('w:rFonts'))
        assert rfonts is not None, f'run 缺 rFonts: {r.text[:20]}'
        ea = rfonts.get(qn('w:eastAsia'))
        assert ea, f'run 缺 eastAsia 中文字体: {r.text[:20]}'
    full_text = '\n'.join(p.text for p in d.paragraphs)
    assert '演示股份' in full_text


def test_word_image_block_skips_missing_file(res, out_dir):
    from docx import Document
    from export_word import render
    doc = {'title': 'T', 'subtitle': 'S',
           'blocks': [{'type': 'image', 'path': 'not_exist.png',
                       'caption': 'cap'}]}
    path = os.path.join(str(out_dir), 'img.docx')
    render(doc, path)   # 不抛异常
    assert len(Document(path).inline_shapes) == 0


# ---------------- pdf ----------------

def test_pdf_render_with_cjk_font(res, out_dir):
    reportlab = pytest.importorskip('reportlab')
    from export_document import build_document
    from export_pdf import render
    doc = build_document(res, {})
    path = os.path.join(str(out_dir), 'a.pdf')
    render(doc, path)
    with open(path, 'rb') as f:
        head = f.read(5)
    assert head == b'%PDF-'
    # 中文字体已注册为 RACJK
    from reportlab.pdfbase import pdfmetrics
    assert pdfmetrics.getFont('RACJK').fontName == 'RACJK'


def test_pdf_font_not_found_raises(res, out_dir, monkeypatch):
    pytest.importorskip('reportlab')
    import fonts
    from fonts import FontNotFound
    from export_pdf import render
    monkeypatch.setattr(fonts, '_cn_font_file', lambda: None)
    doc = {'title': 'T', 'subtitle': '', 'blocks': []}
    with pytest.raises(FontNotFound):
        render(doc, os.path.join(str(out_dir), 'nofont.pdf'))


# ---------------- ppt ----------------

def _pptx_text_runs(prs):
    from pptx.oxml.ns import qn
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                for p in shape.text_frame.paragraphs:
                    for r in p.runs:
                        yield r
            elif shape.has_table:
                for row in shape.table.rows:
                    for cell in row.cells:
                        for p in cell.text_frame.paragraphs:
                            for r in p.runs:
                                yield r


def test_ppt_render_fonts_and_structure(res, out_dir):
    pptx = pytest.importorskip('pptx')
    from pptx import Presentation
    from pptx.oxml.ns import qn
    from export_document import build_document
    from export_ppt import render
    doc = build_document(res, {})
    path = os.path.join(str(out_dir), 'a.pptx')
    render(doc, path)
    prs = Presentation(path)
    assert len(prs.slides) >= 2   # 封面 + 分节
    runs = list(_pptx_text_runs(prs))
    assert runs
    for r in runs:
        rPr = r._r.rPr
        ea = rPr.find(qn('a:ea')) if rPr is not None else None
        assert ea is not None and ea.get('typeface'), 'PPT run 缺 a:ea 中文字体'


def test_ppt_table_rows_capped(out_dir):
    pytest.importorskip('pptx')
    from pptx import Presentation
    from export_ppt import MAX_TABLE_ROWS, render
    doc = {'title': 'T', 'subtitle': '',
           'blocks': [{'type': 'h1', 'text': 'A'},
                      {'type': 'table', 'headers': ['x', 'y'],
                       'rows': [[str(i), str(i)] for i in range(30)]}]}
    path = os.path.join(str(out_dir), 't.pptx')
    render(doc, path)
    prs = Presentation(path)
    tables = [s.table for s in prs.slides[-1].shapes if s.has_table]
    assert tables and len(tables[0].rows) == MAX_TABLE_ROWS + 1


# ---------------- excel ----------------

def test_excel_render_sheets(res, out_dir):
    openpyxl = pytest.importorskip('openpyxl')
    from openpyxl import load_workbook
    from export_excel import render
    path = os.path.join(str(out_dir), 'a.xlsx')
    render(res, path)
    wb = load_workbook(path)
    assert '核心指标' in wb.sheetnames
    assert '纵向对比' in wb.sheetnames
    assert '横向对比' in wb.sheetnames
    assert '五维评分' in wb.sheetnames
    ws = wb['核心指标']
    assert ws.cell(1, 1).value == '指标'
    assert ws.cell(2, 1).value  # 首个指标名非空
    scores = wb['五维评分']
    vals = {scores.cell(i, 1).value: scores.cell(i, 2).value
            for i in range(2, scores.max_row + 1)}
    assert '综合' in vals and '评级' in vals


def test_excel_minimal_result(out_dir):
    pytest.importorskip('openpyxl')
    from openpyxl import load_workbook
    from export_excel import render
    res = AnalysisResult(code='SH600519', name='极简',
                         period=ReportPeriod(2024, 'A'), current=make_fs())
    path = os.path.join(str(out_dir), 'm.xlsx')
    render(res, path)
    wb = load_workbook(path)
    # 核心指标 + 纵向对比（headers-only sheet 始终生成）
    assert '核心指标' in wb.sheetnames and '纵向对比' in wb.sheetnames
    assert len(wb.sheetnames) == 2


# ---------------- export_result 统一入口 ----------------

def test_export_result_all_formats(res, out_dir, charts_dir):
    from export_init import export_result
    paths = export_result(res, formats=['word', 'pdf', 'ppt', 'excel',
                                        'markdown', 'html'],
                          out_dir=str(out_dir))
    assert set(paths) == {'word', 'pdf', 'ppt', 'excel', 'markdown', 'html'}
    for fmt, p in paths.items():
        assert os.path.exists(p), fmt
    exts = {fmt: os.path.splitext(p)[1] for fmt, p in paths.items()}
    assert exts == {'word': '.docx', 'pdf': '.pdf', 'ppt': '.pptx',
                    'excel': '.xlsx', 'markdown': '.md', 'html': '.html'}


def test_export_result_unknown_format_isolated(res, out_dir):
    from export_init import export_result
    paths = export_result(res, formats=['markdown', 'badfmt'],
                          out_dir=str(out_dir))
    assert list(paths) == ['markdown']


def test_export_result_defaults_word(res, out_dir):
    from export_init import export_result
    paths = export_result(res, out_dir=str(out_dir))
    assert list(paths) == ['word']
