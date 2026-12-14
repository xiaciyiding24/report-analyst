# -*- coding: utf-8 -*-
"""config.py — report-analyst 全局配置。

集中：版本、路径（输出/图表/数据，全部默认在 skill 包外）、缓存 TTL、
分析阈值、配色、指标元数据（供评分/对比/导出共用）。
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

VERSION = '1.2.0'
SKILL_NAME = 'report-analyst'

BASE_DIR = Path(__file__).resolve().parent.parent


def _env_path(var: str, default: Path) -> Path:
    v = os.environ.get(var)
    return Path(v) if v else default


def out_dir() -> Path:
    """报告输出目录：默认 ~/.report-analyst/outputs（skill 包外，防二进制上传被拒）。"""
    return _env_path('REPORT_ANALYST_OUT', Path.home() / '.report-analyst' / 'outputs')


def charts_dir() -> Path:
    return _env_path('REPORT_ANALYST_CHARTS_DIR',
                     Path(tempfile.gettempdir()) / 'report-analyst' / 'charts')


def data_dir() -> Path:
    return _env_path('REPORT_ANALYST_DATA_DIR', Path.home() / '.report-analyst' / 'data')


def sample_dir() -> Path:
    return _env_path('REPORT_ANALYST_SAMPLE_DIR', BASE_DIR / 'sample')


def cache_ttl() -> int:
    try:
        return int(os.environ.get('REPORT_ANALYST_CACHE_TTL', '21600'))
    except ValueError:
        return 21600


# ---------------- 分析阈值 ----------------
YOY_ALERT = 0.30          # 科目异动：|同比| ≥ 30%
Z_COMMON = 0.5            # 横向共性：|z| < 0.5 视为与同业一致
PEER_DEFAULT_N = 5        # 自动同业默认家数
TREND_PERIODS = 8         # 多期趋势默认期数
NEWS_LIMIT = 15           # 新闻默认条数

# ---------------- 配色（Word/PPT/PDF/Excel 统一） ----------------
COLORS_HEX = {
    'header_bg': '1F4E78',
    'zebra':     'F2F2F2',
    'good':      '00B050',
    'mid':       'FFC000',
    'bad':       'FF0000',
    'title':     '1F4E78',
    'subtitle':  '595959',
    'text':      '262626',
    'muted':     '808080',
    'accent':    '2E75B6',
}

# ---------------- 指标元数据 ----------------
# key -> (中文名, 单位, 越大越好?, 小数位)
# 单位: yuan=元 pct=比率(0.15 显示 15.00%) times=倍 days=天 score=分
METRIC_META = {
    'revenue':            ('营业总收入', 'yuan', True, 2),
    'revenue_yoy':        ('营收同比', 'pct', True, 2),
    'net_profit':         ('归母净利润', 'yuan', True, 2),
    'net_profit_yoy':     ('归母净利同比', 'pct', True, 2),
    'deducted_profit':    ('扣非净利润', 'yuan', True, 2),
    'gross_margin':       ('毛利率', 'pct', True, 2),
    'net_margin':         ('净利率', 'pct', True, 2),
    'roe':                ('ROE(摊薄)', 'pct', True, 2),
    'roa':                ('ROA', 'pct', True, 2),
    'eps':                ('每股收益', 'yuan', True, 2),
    'bps':                ('每股净资产', 'yuan', True, 2),
    'debt_ratio':         ('资产负债率', 'pct', False, 2),
    'current_ratio':      ('流动比率', 'times', True, 2),
    'quick_ratio':        ('速动比率', 'times', True, 2),
    'interest_cover':     ('利息保障倍数', 'times', True, 2),
    'ar_days':            ('应收账款天数', 'days', False, 1),
    'inv_days':           ('存货周转天数', 'days', False, 1),
    'ap_days':            ('应付账款天数', 'days', True, 1),
    'ccc':                ('现金循环周期', 'days', False, 1),
    'asset_turnover':     ('总资产周转率', 'times', True, 2),
    'ocf':                ('经营现金流净额', 'yuan', True, 2),
    'net_cash_ratio':     ('净现比', 'times', True, 2),
    'cash_income_ratio':  ('销售收现比', 'times', True, 2),
    'fcf':                ('自由现金流(估)', 'yuan', True, 2),
    'ocf_per_share':      ('每股经营现金流', 'yuan', True, 2),
    'goodwill_ratio':     ('商誉/净资产', 'pct', False, 2),
    'dupont_margin':      ('杜邦·净利率', 'pct', True, 2),
    'dupont_turnover':    ('杜邦·总资产周转', 'times', True, 2),
    'dupont_leverage':    ('杜邦·权益乘数', 'times', None, 2),
}

# 纵向/横向对比默认指标集
CORE_METRICS = ['revenue', 'revenue_yoy', 'net_profit', 'net_profit_yoy',
                'gross_margin', 'net_margin', 'roe', 'debt_ratio',
                'ocf', 'net_cash_ratio', 'eps']

PEER_METRICS = ['revenue', 'net_profit', 'revenue_yoy', 'net_profit_yoy',
                'gross_margin', 'net_margin', 'roe', 'debt_ratio', 'ocf']

REPORT_KINDS = {'Q1': '一季报', 'H1': '半年报', 'Q3': '三季报', 'A': '年报'}
KIND_END_MD = {'Q1': '03-31', 'H1': '06-30', 'Q3': '09-30', 'A': '12-31'}
KIND_ORDER = {'Q1': 1, 'H1': 2, 'Q3': 3, 'A': 4}
