# -*- coding: utf-8 -*-
"""export/__init__.py — 六格式导出统一入口。

流水线：AnalysisResult + charts → build_document（统一 IR）→
word/ppt/pdf/markdown/html 渲染器；excel 直接落结构化数据表。
"""
from __future__ import annotations

import os
import sys
from typing import Dict, List, Optional

sys.dont_write_bytecode = True

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from export_document import build_document

FORMATS = ('word', 'pdf', 'ppt', 'excel', 'markdown', 'html')

_EXT = {'word': 'docx', 'pdf': 'pdf', 'ppt': 'pptx',
        'excel': 'xlsx', 'markdown': 'md', 'html': 'html'}


def export_result(res, charts: Optional[Dict[str, str]] = None,
                  formats: Optional[List[str]] = None,
                  out_dir: Optional[str] = None) -> Dict[str, str]:
    """导出指定格式 → {format: 路径}。单格式失败不拖垮其它格式。"""
    formats = formats or ['word']
    out = out_dir or str(config.out_dir())
    os.makedirs(out, exist_ok=True)
    base = f'{res.name}_{res.period.label}_解读'
    doc = build_document(res, charts or {})
    paths: Dict[str, str] = {}
    errors: Dict[str, str] = {}
    for fmt in formats:
        if fmt not in FORMATS:
            errors[fmt] = f'未知格式: {fmt}'
            continue
        path = os.path.join(out, f'{base}.{_EXT[fmt]}')
        try:
            if fmt == 'word':
                import export_word as word
                word.render(doc, path)
            elif fmt == 'pdf':
                import export_pdf as pdf
                pdf.render(doc, path)
            elif fmt == 'ppt':
                import export_ppt as ppt
                ppt.render(doc, path)
            elif fmt == 'excel':
                import export_excel as excel
                excel.render(res, path)
            elif fmt == 'markdown':
                import export_markdown as markdown
                markdown.render(doc, path)
            elif fmt == 'html':
                import export_html as html
                html.render(doc, path)
            paths[fmt] = path
        except Exception as e:
            errors[fmt] = str(e)
    if errors:
        doc.setdefault('meta', {})['export_errors'] = errors
    return paths
