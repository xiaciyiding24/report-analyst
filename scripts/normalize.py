# -*- coding: utf-8 -*-
"""normalize.py — 代码规范化、数字清洗、单位换算、展示格式化。"""
from __future__ import annotations

import re
import sys
from typing import Optional, Tuple

sys.dont_write_bytecode = True

_NUM_RE = re.compile(r'-?\d[\d,]*\.?\d*')


def normalize_code(raw: str) -> str:
    """股票代码 → 规范 'SH600519' / 'SZ000858' / 'BJ430047'。

    支持输入：600519 / sh600519 / 600519.SH / 600519.XSHG / SH600519。
    港股(00700→HK00700)与美股仅做格式识别，数据源层可拒绝。
    """
    t = (raw or '').strip().upper()
    if not t:
        raise ValueError('股票代码不能为空')
    m = re.match(r'^(SH|SZ|BJ|HK|US)?\s*([0-9A-Z]{1,6})(?:\.(SH|SZ|SS|BJ|HK|XSHG|XSHE))?$', t)
    if not m:
        raise ValueError(f'无法识别的股票代码: {raw!r}')
    prefix, digits, suffix = m.group(1), m.group(2), m.group(3)
    if suffix in ('SS', 'XSHG'):
        suffix = 'SH'
    if suffix == 'XSHE':
        suffix = 'SZ'
    market = prefix or suffix
    if market in ('SH', 'SZ', 'BJ'):
        return f'{market}{digits}'
    if market == 'HK':
        return f'HK{digits.zfill(5)}'
    if market == 'US':
        return f'US{digits}'
    if digits.isdigit():
        d = digits.zfill(6)
        if d[0] in '69':
            return f'SH{d}'
        if d[0] in '023':
            return f'SZ{d}'
        if d[0] in '48':
            return f'BJ{d}'
    raise ValueError(f'无法判定市场: {raw!r}（请用 SH600519 形式显式指定）')


def split_code(code: str) -> Tuple[str, str, str]:
    """'SH600519' → ('SH', '600519', 'SH600519')。"""
    c = normalize_code(code)
    return c[:2], c[2:], c


def em_code(code: str) -> str:
    """东财 F10 用 'SH600519' 形式。"""
    return normalize_code(code)


def cninfo_column(code: str) -> str:
    """巨潮 column 参数：沪市 sse / 深市 szse / 北交所 bj。"""
    mkt, _, _ = split_code(code)
    return {'SH': 'sse', 'SZ': 'szse', 'BJ': 'bj'}.get(mkt, 'sse')


def secucode(code: str) -> str:
    """'600519.SH' 形式（datacenter 接口用）。"""
    mkt, digits, _ = split_code(code)
    return f'{digits}.{mkt}'


def parse_number(raw) -> Optional[float]:
    """'1,234.56万' / '-3.2亿' / '--' / None / 123.4 → float(元) 或 None。"""
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    t = str(raw).strip()
    if not t or t in ('--', '-', 'N/A', 'None', 'nan'):
        return None
    mult = 1.0
    if t.endswith('万亿'):
        mult, t = 1e12, t[:-2]
    elif t.endswith('亿'):
        mult, t = 1e8, t[:-1]
    elif t.endswith('万'):
        mult, t = 1e4, t[:-1]
    elif t.endswith('%'):
        t = t[:-1]
        m = _NUM_RE.search(t)
        return float(m.group(0).replace(',', '')) / 100.0 if m else None
    m = _NUM_RE.search(t)
    if not m:
        return None
    try:
        return float(m.group(0).replace(',', '')) * mult
    except ValueError:
        return None


def to_yuan(value, unit: str = '元') -> Optional[float]:
    if value is None:
        return None
    v = float(value)
    return {'元': v, '万元': v * 1e4, '亿元': v * 1e8}.get(unit, v)


def safe_div(a, b, default=None):
    if a is None or b in (None, 0):
        return default
    try:
        return float(a) / float(b)
    except (TypeError, ZeroDivisionError):
        return default


def fmt_yi(v, digits: int = 2) -> str:
    """金额 → '123.45亿' / '6789.01万' / '-'。"""
    if v is None:
        return '-'
    v = float(v)
    sign = '-' if v < 0 else ''
    a = abs(v)
    if a >= 1e8:
        return f'{sign}{a / 1e8:.{digits}f}亿'
    if a >= 1e4:
        return f'{sign}{a / 1e4:.{digits}f}万'
    return f'{v:.{digits}f}'


def fmt_pct(v, digits: int = 2) -> str:
    if v is None:
        return '-'
    return f'{float(v) * 100:.{digits}f}%'


def fmt_times(v, digits: int = 2) -> str:
    return '-' if v is None else f'{float(v):.{digits}f}'


def fmt_days(v, digits: int = 1) -> str:
    return '-' if v is None else f'{float(v):.{digits}f}天'


def fmt_value(key: str, v, meta) -> str:
    """按指标元数据格式化。"""
    if v is None:
        return '-'
    unit = meta.get(key, (key, '', True, 2))[1]
    dig = meta.get(key, (key, '', True, 2))[3]
    return {'yuan': fmt_yi, 'pct': fmt_pct, 'times': fmt_times,
            'days': fmt_days}.get(unit, fmt_times)(v, dig)


def yoy(cur, prev) -> Optional[float]:
    """同比增速：prev<=0 时按 (cur-prev)/|prev| 口径，均为正则常规。"""
    if cur is None or prev is None:
        return None
    if prev == 0:
        return None
    return (cur - prev) / abs(prev)


def clamp(x: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, x))
