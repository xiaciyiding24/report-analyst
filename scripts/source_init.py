# -*- coding: utf-8 -*-
"""source_init.py — 数据源注册表（扁平布局）。"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import source_cninfo as cninfo, source_eastmoney as eastmoney, source_news as news, source_pdf_report as pdf_report  # noqa: F401

__all__ = ['eastmoney', 'cninfo', 'news', 'pdf_report']
