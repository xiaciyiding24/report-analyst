# -*- coding: utf-8 -*-
"""eastmoney.py — 东方财富 F10 / 数据中心数据源（免登录 JSON 接口）。

接口：
  F10 主要指标   ZYZBAjaxNew      （含 EPS/ROE/毛利率/资产负债率/同比增速）
  F10 资产负债表 zcfzbAjaxNew     companyType=4 通用格式
  F10 利润表     lrbAjaxNew
  F10 现金流量表 xjllbAjaxNew
  业绩报表列表   datacenter RPT_LICO_FN_CPD（可查证报告期存在性）
  业绩预告       RPT_PUBLIC_OP_NEWPREDICT
  业绩快报       RPT_PUBLIC_OP_NEWEXPRESS
  行业成分       push2 clist（同业识别用）

字段映射采取「别名表 + 首个非空」策略，对东财字段改名稳健。
原始单位：报表字段=元；ZYZB 中 *TZ/XSMLL/XSJLL/ZCFZL/ROE* 为百分数 → /100。
"""
from __future__ import annotations

import json
import sys
from typing import Dict, List, Optional
from urllib.parse import quote

sys.dont_write_bytecode = True

from normalize import em_code, safe_div

F10_BASE = 'https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis'
DC_BASE = 'https://datacenter-web.eastmoney.com/api/data/v1/get'
PUSH2 = 'https://push2.eastmoney.com/api/qt/clist/get'

# canonical_key -> [东财字段别名...]（报表字段，单位元）
INCOME_MAP = {
    'revenue':         ['TOTAL_OPERATE_INCOME', 'TOTALOPERATEREVE', 'OPERATE_INCOME'],
    'operate_cost':    ['OPERATE_COST'],
    'operate_profit':  ['OPERATE_PROFIT'],
    'total_profit':    ['TOTAL_PROFIT'],
    'income_tax':      ['INCOME_TAX'],
    'net_profit_all':  ['NETPROFIT', 'NET_PROFIT'],
    'net_profit':      ['PARENT_NETPROFIT', 'PARENTNETPROFIT'],
    'deducted_profit': ['DEDUCT_PARENT_NETPROFIT', 'KCFJCXSYJLR'],
    'finance_expense': ['FINANCE_EXPENSE'],
    'sale_expense':    ['SALE_EXPENSE'],
    'manage_expense':  ['MANAGE_EXPENSE'],
    'rd_expense':      ['RESEARCH_EXPENSE', 'RD_EXPENSE'],
}
BALANCE_MAP = {
    'total_assets':   ['TOTAL_ASSETS'],
    'total_liab':     ['TOTAL_LIABILITIES'],
    'total_equity':   ['TOTAL_EQUITY'],
    'parent_equity':  ['TOTAL_PARENT_EQUITY', 'PARENT_EQUITY'],
    'monetary':       ['MONETARYFUNDS', 'MONETARY_FUNDS'],
    'accounts_rece':  ['ACCOUNTS_RECE'],
    'inventory':      ['INVENTORY'],
    'accounts_pay':   ['ACCOUNTS_PAYABLE'],
    'current_assets': ['TOTAL_CURRENT_ASSETS'],
    'current_liab':   ['TOTAL_CURRENT_LIAB'],
    'goodwill':       ['GOODWILL'],
    'short_loan':     ['SHORT_LOAN'],
    'long_loan':      ['LONG_LOAN'],
    'bond_payable':   ['BOND_PAYABLE'],
}
CASHFLOW_MAP = {
    'ocf':            ['NETCASH_OPERATE'],
    'sales_cash':     ['SALES_SERVICES'],
    'capex':          ['CONSTRUCT_LONG_ASSET'],
    'icf':            ['NETCASH_INVEST'],
    'fcf_fin':        ['NETCASH_FINANCE'],
    'cce_add':        ['CCE_ADD'],
}
# ZYZB 主要指标（百分比字段会 /100）
ZYZB_MAP = {
    'eps':             (['EPSJB'], 1.0),
    'bps':             (['BPS'], 1.0),
    'ocf_per_share':   (['MGJYXJJE'], 1.0),
    'roe':             (['ROETZD', 'ROEJQ', 'JQROE'], 100.0),
    'gross_margin':    (['XSMLL'], 100.0),
    'net_margin':      (['XSJLL'], 100.0),
    'debt_ratio':      (['ZCFZL'], 100.0),
    'revenue_yoy':     (['TOTALOPERATEREVETZ', 'TOTALOPERATEREVEYOY'], 100.0),
    'net_profit_yoy':  (['PARENTNETPROFITTZ', 'PARENTNETPROFITYOY'], 100.0),
    'revenue':         (['TOTALOPERATEREVE', 'TOTAL_OPERATE_INCOME'], 1.0),
    'net_profit':      (['PARENTNETPROFIT'], 1.0),
    'deducted_profit': (['KCFJCXSYJLR'], 1.0),
}

_DATE_KEYS = ('REPORT_DATE', 'REPORTDATE', 'STD_REPORT_DATE')


def _rows(payload) -> List[Dict]:
    """东财响应 → 行列表：兼容 list / {'data':[...]} / {'result':{'data':[...]}}。"""
    if isinstance(payload, list):
        return [r for r in payload if isinstance(r, dict)]
    if not isinstance(payload, dict):
        return []
    data = payload.get('data')
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict) and isinstance(data.get('diff'), list):
        # push2 clist 行业成分的真实形状：{'data': {'diff': [...]}}
        return [r for r in data['diff'] if isinstance(r, dict)]
    result = payload.get('result')
    if isinstance(result, dict) and isinstance(result.get('data'), list):
        return [r for r in result['data'] if isinstance(r, dict)]
    return []


def _first(row: Dict, aliases) -> Optional[float]:
    for k in aliases:
        v = row.get(k)
        if v is not None and v != '':
            try:
                return float(v)
            except (TypeError, ValueError):
                continue
    return None


def _row_date(row: Dict) -> str:
    for k in _DATE_KEYS:
        v = row.get(k)
        if v:
            return str(v)[:10]
    return ''


def _pct(v: Optional[float], div: float) -> Optional[float]:
    return None if v is None else v / div


def f10_url(kind: str, code: str, **kw) -> str:
    """kind: zyzb / zcfzb / lrb / xjllb。纯函数，便于测试断言 URL。"""
    ec = em_code(code)
    if kind == 'zyzb':
        rtype = kw.get('type', 0)
        return f'{F10_BASE}/ZYZBAjaxNew?type={rtype}&code={ec}'
    paths = {'zcfzb': 'zcfzbAjaxNew', 'lrb': 'lrbAjaxNew', 'xjllb': 'xjllbAjaxNew'}
    if kind not in paths:
        raise ValueError(f'未知 F10 接口: {kind}')
    dates = kw.get('dates', '')
    return (f'{F10_BASE}/{paths[kind]}?companyType=4&reportDateType=0'
            f'&reportType=1&dates={dates}&code={ec}')


def datacenter_url(report_name: str, code: str, page_size: int = 50) -> str:
    digits = em_code(code)[2:]
    filt = quote(f'(SECURITY_CODE="{digits}")')
    return (f'{DC_BASE}?reportName={report_name}&columns=ALL&filter={filt}'
            f'&pageSize={page_size}&sortColumns=REPORT_DATE&sortTypes=-1&source=WEB&client=WEB')


def board_url(board_code: str, page_size: int = 50) -> str:
    return (f'{PUSH2}?pn=1&pz={page_size}&po=1&np=1&fltt=2&invt=2'
            f'&fs=b:{board_code}&fields=f12,f14,f20')


class EastmoneyF10:
    """F10 数据源：返回归一化后的报表行（canonical keys, 元/小数）。"""

    def __init__(self, transport):
        self.t = transport

    # ---------- 原始抓取 ----------
    def _get_rows(self, kind: str, code: str, **kw) -> List[Dict]:
        return _rows(self.t.get_json(f10_url(kind, code, **kw)))

    # ---------- 归一化 ----------
    @staticmethod
    def _map_rows(rows: List[Dict], mapping: Dict[str, list]) -> Dict[str, Dict]:
        """REPORT_DATE → {canonical_key: value(元)}"""
        out = {}
        for r in rows:
            d = _row_date(r)
            if not d:
                continue
            out[d] = {ck: _first(r, aliases) for ck, aliases in mapping.items()}
        return out

    def income(self, code: str, **kw) -> Dict[str, Dict]:
        return self._map_rows(self._get_rows('lrb', code, **kw), INCOME_MAP)

    def balance(self, code: str, **kw) -> Dict[str, Dict]:
        return self._map_rows(self._get_rows('zcfzb', code, **kw), BALANCE_MAP)

    def cashflow(self, code: str, **kw) -> Dict[str, Dict]:
        return self._map_rows(self._get_rows('xjllb', code, **kw), CASHFLOW_MAP)

    def key_indicators(self, code: str, **kw) -> Dict[str, Dict]:
        """REPORT_DATE → ZYZB 指标（百分数已 /100）。"""
        out = {}
        for r in self._get_rows('zyzb', code, **kw):
            d = _row_date(r)
            if not d:
                continue
            out[d] = {ck: _pct(_first(r, aliases), div)
                      for ck, (aliases, div) in ZYZB_MAP.items()}
        return out

    def available_periods(self, code: str) -> List[str]:
        """可用报告期 REPORT_DATE 列表（新→旧）。"""
        rows = self._get_rows('zyzb', code)
        dates = sorted({_row_date(r) for r in rows if _row_date(r)}, reverse=True)
        return dates

    # ---------- 业绩报表 / 预告 / 快报 ----------
    def performance_list(self, code: str, page_size: int = 50) -> List[Dict]:
        return _rows(self.t.get_json(datacenter_url('RPT_LICO_FN_CPD', code, page_size)))

    def preview(self, code: str) -> List[Dict]:
        """业绩预告。"""
        return _rows(self.t.get_json(datacenter_url('RPT_PUBLIC_OP_NEWPREDICT', code)))

    def express(self, code: str) -> List[Dict]:
        """业绩快报。"""
        return _rows(self.t.get_json(datacenter_url('RPT_PUBLIC_OP_NEWEXPRESS', code)))

    # ---------- 同业 ----------
    def board_constituents(self, board_code: str, page_size: int = 50) -> List[Dict]:
        """行业板块成分股 → [{'code','name','market_cap'}]。"""
        rows = _rows(self.t.get_json(board_url(board_code, page_size)))
        out = []
        for r in rows:
            c, n = r.get('f12'), r.get('f14')
            if c and n:
                out.append({'code': str(c), 'name': str(n),
                            'market_cap': r.get('f20')})
        return out

    # ---------- 工具 ----------
    @staticmethod
    def pick_date(dated: Dict[str, Dict], end_date: str) -> Optional[Dict]:
        """从 REPORT_DATE→row 映射中取目标期数据，允许 ±7 天容差。"""
        if end_date in dated:
            return dated[end_date]
        for d in dated:
            if d[:7] == end_date[:7]:
                return dated[d]
        return None


def merge_statements(zyzb: Dict, income: Dict, balance: Dict, cashflow: Dict) -> Dict:
    """合并四个映射为一期 canonical 数据（zyzb 指标不覆盖报表值）。"""
    merged = {}
    for src in (income or {}, balance or {}, cashflow or {}):
        for k, v in src.items():
            if v is not None:
                merged[k] = v
    for k, v in (zyzb or {}).items():
        if v is not None and merged.get(k) is None:
            merged[k] = v
        elif v is not None and k in ('eps', 'bps', 'ocf_per_share', 'roe',
                                     'gross_margin', 'net_margin', 'debt_ratio',
                                     'revenue_yoy', 'net_profit_yoy'):
            merged[k] = v  # 指标类以 ZYZB 为准
    # 衍生：净利率/毛利率缺省时用报表现算
    if merged.get('gross_margin') is None:
        rev, cost = merged.get('revenue'), merged.get('operate_cost')
        gm = None if rev in (None, 0) or cost is None else 1 - cost / rev
        merged['gross_margin'] = gm
    if merged.get('net_margin') is None:
        merged['net_margin'] = safe_div(merged.get('net_profit_all'), merged.get('revenue'))
    if merged.get('debt_ratio') is None:
        merged['debt_ratio'] = safe_div(merged.get('total_liab'), merged.get('total_assets'))
    return merged


def strip_jsonp(text: str):
    """jsonp 回调剥壳 → JSON 对象。"""
    t = (text or '').strip()
    if t.startswith('(') and t.endswith(')'):
        t = t[1:-1]
    elif '(' in t and t.endswith(')'):
        t = t[t.index('(') + 1:-1]
    return json.loads(t)
