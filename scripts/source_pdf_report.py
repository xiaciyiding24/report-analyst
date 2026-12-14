# -*- coding: utf-8 -*-
"""pdf_report.py — 定期报告 PDF 原文下载与关键章节提取（可选增强）。

pdfplumber 为可选依赖：不可用时所有函数优雅降级（返回空/None）。
输出目录默认在 skill 包外（config.data_dir()/pdf）。
"""
from __future__ import annotations

import os
import re
import sys
from typing import Dict, Optional

sys.dont_write_bytecode = True

import config

try:
    import pdfplumber
    _HAS_PDF = True
except Exception:
    pdfplumber = None
    _HAS_PDF = False

_MDA_MARKS = ['管理层讨论与分析', '经营情况讨论与分析', '董事会报告']
_DIVIDEND_RE = re.compile(
    r'每\s*10\s*股[^。；\n]{0,40}?(派(?:发)?(?:现金)?(?:红利|股息)?[^。；\n]{0,20}?元|转增\s*\d+\s*股|送\s*\d+\s*股)')


def has_pdf_support() -> bool:
    return _HAS_PDF


def download_pdf(transport, url: str, name: str, out_dir: Optional[str] = None) -> str:
    """下载 PDF 到本地缓存，返回路径。"""
    out = out_dir or str(config.data_dir() / 'pdf')
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, name)
    if not os.path.exists(path):
        data = transport.get_bytes(url, timeout=60)
        with open(path, 'wb') as f:
            f.write(data)
    return path


def extract_text(path: str, max_pages: int = 40) -> str:
    """提取 PDF 前 max_pages 页文本（年报正文常在 200+ 页，限页提速）。"""
    if not _HAS_PDF:
        return ''
    chunks = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages[:max_pages]:
            chunks.append(page.extract_text() or '')
    return '\n'.join(chunks)


def find_sections(text: str) -> Dict[str, str]:
    """定位关键章节片段：管理层讨论 / 分红方案 / 审计意见。"""
    out: Dict[str, str] = {}
    if not text:
        return out
    for mark in _MDA_MARKS:
        idx = text.find(mark)
        if idx >= 0:
            out['mda'] = text[idx: idx + 3000]
            break
    m = _DIVIDEND_RE.search(text)
    if m:
        out['dividend'] = m.group(0)
    for kw in ('非标准审计意见', '保留意见', '无法表示意见', '否定意见'):
        if kw in text:
            out['audit'] = kw
            break
    else:
        if '标准无保留意见' in text:
            out['audit'] = '标准无保留意见'
    return out


def parse_dividend(text: str) -> Optional[str]:
    """从文本提取分红送转方案描述。"""
    m = _DIVIDEND_RE.search(text or '')
    return m.group(0) if m else None
