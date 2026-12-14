# -*- coding: utf-8 -*-
"""financials.py — FinancialSet 构建 + 30+ 衍生指标 + 财务红旗体检。"""
from __future__ import annotations

import datetime
import sys
from typing import Dict, List, Optional

sys.dont_write_bytecode = True

from models import FinancialSet, ReportPeriod
from normalize import normalize_code, safe_div, yoy

_DAYS = {'Q1': 90, 'H1': 180, 'Q3': 270, 'A': 360}


def build_financial_set(code: str, name: str, period: ReportPeriod,
                        merged: Dict, source: str = 'eastmoney',
                        extra: Optional[Dict] = None) -> FinancialSet:
    """从 eastmoney.merge_statements 结果构建 FinancialSet。"""
    income_keys = {'revenue', 'operate_cost', 'operate_profit', 'total_profit',
                   'income_tax', 'net_profit_all', 'net_profit', 'deducted_profit',
                   'finance_expense', 'sale_expense', 'manage_expense', 'rd_expense'}
    balance_keys = {'total_assets', 'total_liab', 'total_equity', 'parent_equity',
                    'monetary', 'accounts_rece', 'inventory', 'accounts_pay',
                    'current_assets', 'current_liab', 'goodwill',
                    'short_loan', 'long_loan', 'bond_payable'}
    cash_keys = {'ocf', 'sales_cash', 'capex', 'icf', 'fcf_fin', 'cce_add'}
    fs = FinancialSet(
        code=normalize_code(code), name=name, period=period,
        income={k: merged.get(k) for k in income_keys if k in merged},
        balance={k: merged.get(k) for k in balance_keys if k in merged},
        cashflow={k: merged.get(k) for k in cash_keys if k in merged},
        metrics={k: merged.get(k) for k in merged
                 if k not in income_keys | balance_keys | cash_keys},
        extra=dict(extra or {}), source=source,
        fetched_at=datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
    )
    return fs


def compute_metrics(fs: FinancialSet, prev_year: Optional[FinancialSet] = None,
                    avg_base: Optional[FinancialSet] = None) -> Dict[str, Optional[float]]:
    """计算衍生指标，写回 fs.metrics 并返回。

    prev_year：上年同期（算同比）；avg_base：期初基准（算周转率分母均值，
    缺省时用期末值近似）。
    """
    m: Dict[str, Optional[float]] = dict(fs.metrics)
    g = fs.get
    base = avg_base or fs
    days = _DAYS.get(fs.period.kind, 360)

    # ---- 同比 ----
    if prev_year is not None:
        m['revenue_yoy'] = yoy(g('revenue'), prev_year.get('revenue'))
        m['net_profit_yoy'] = yoy(g('net_profit'), prev_year.get('net_profit'))
        m['deducted_yoy'] = yoy(g('deducted_profit'), prev_year.get('deducted_profit'))
        m['ocf_yoy'] = yoy(g('ocf'), prev_year.get('ocf'))
        m['assets_yoy'] = yoy(g('total_assets'), prev_year.get('total_assets'))

    # ---- 盈利 ----
    rev, cost = g('revenue'), g('operate_cost')
    if m.get('gross_margin') is None and rev not in (None, 0) and cost is not None:
        m['gross_margin'] = 1 - cost / rev
    if m.get('net_margin') is None:
        m['net_margin'] = safe_div(g('net_profit_all'), rev)
    equity = g('parent_equity') or g('total_equity')
    if m.get('roe') is None:
        m['roe'] = safe_div(g('net_profit'), equity)
    m['roa'] = safe_div(g('net_profit_all'), g('total_assets'))

    # 杜邦三因子
    m['dupont_margin'] = m.get('net_margin')
    m['dupont_turnover'] = safe_div(rev, _avg(g('total_assets'), base.get('total_assets')))
    m['dupont_leverage'] = safe_div(
        _avg(g('total_assets'), base.get('total_assets')),
        _avg(equity, base.get('parent_equity') or base.get('total_equity')))

    # ---- 偿债 ----
    if m.get('debt_ratio') is None:
        m['debt_ratio'] = safe_div(g('total_liab'), g('total_assets'))
    m['current_ratio'] = safe_div(g('current_assets'), g('current_liab'))
    inv = g('inventory') or 0
    ca, cl = g('current_assets'), g('current_liab')
    if ca is not None and cl not in (None, 0):
        m['quick_ratio'] = (ca - inv) / cl
    ebit = None
    if g('total_profit') is not None and g('finance_expense') is not None:
        ebit = g('total_profit') + g('finance_expense')
    fe = g('finance_expense')
    # 利息保障倍数仅在净利息支出为正时有意义；净利息收入（费用为负）记 None
    m['interest_cover'] = safe_div(ebit, fe) if (fe is not None and fe > 0) else None
    ib = sum(x for x in (g('short_loan'), g('long_loan'), g('bond_payable')) if x)
    m['interest_bearing_ratio'] = safe_div(ib, g('total_assets')) if ib else 0.0

    # ---- 营运（周转天数按报告期天数年化折算） ----
    cost_or_rev = cost if cost else rev
    m['ar_days'] = _turn_days(_avg(g('accounts_rece'), base.get('accounts_rece')), rev, days)
    m['inv_days'] = _turn_days(_avg(g('inventory'), base.get('inventory')), cost_or_rev, days)
    m['ap_days'] = _turn_days(_avg(g('accounts_pay'), base.get('accounts_pay')), cost_or_rev, days)
    if None not in (m.get('ar_days'), m.get('inv_days')):
        m['ccc'] = m['ar_days'] + m['inv_days'] - (m.get('ap_days') or 0)
    m['asset_turnover'] = m.get('dupont_turnover')

    # ---- 现金流 ----
    m['net_cash_ratio'] = safe_div(g('ocf'), g('net_profit'))
    m['cash_income_ratio'] = safe_div(g('sales_cash'), rev)
    if g('ocf') is not None:
        m['fcf'] = g('ocf') - (g('capex') or 0)

    # ---- 每股 ----
    if m.get('eps') is None and g('net_profit') is not None and equity is not None \
            and m.get('bps') not in (None, 0):
        m['eps'] = g('net_profit') / (equity / m['bps'])

    # ---- 风险科目 ----
    m['goodwill_ratio'] = safe_div(g('goodwill'), equity) if g('goodwill') else 0.0

    fs.metrics.update({k: v for k, v in m.items() if v is not None})
    return m


def _avg(cur, prev):
    if cur is None and prev is None:
        return None
    if cur is None:
        return prev
    if prev is None:
        return cur
    return (cur + prev) / 2


def _turn_days(avg_balance, flow, days) -> Optional[float]:
    if avg_balance is None or flow in (None, 0):
        return None
    return avg_balance / abs(flow) * days


def red_flags(fs: FinancialSet, prev_year: Optional[FinancialSet] = None,
              series: Optional[List[FinancialSet]] = None) -> List[Dict]:
    """财务红旗体检：返回 [{'flag', 'detail', 'severity'}]。"""
    flags: List[Dict] = []
    g = fs.get

    # 1. 净现比背离：净利为正但经营现金流显著背离
    ncr = g('net_cash_ratio')
    np_ = g('net_profit')
    if np_ is not None and np_ > 0 and ncr is not None and ncr < 0.5:
        flags.append({'flag': '现金流背离', 'severity': 5,
                      'detail': f'净利润为正但净现比仅 {ncr:.2f}，利润含金量不足'})
    # 2. 经营现金流连续为负
    seq = [s for s in (series or []) if s.get('ocf') is not None]
    if g('ocf') is not None and g('ocf') < 0:
        neg_prev = sum(1 for s in seq[:2] if (s.get('ocf') or 0) < 0)
        streak = 1 + neg_prev
        sev = 5 if streak >= 3 else 4
        flags.append({'flag': '经营现金流为负', 'severity': sev,
                      'detail': f'本期经营现金流为负（连续 {streak} 期为负）' if streak > 1
                      else '本期经营现金流为负'})
    # 3. 应收/存货增速显著超营收
    if prev_year is not None:
        ry = yoy(g('revenue'), prev_year.get('revenue')) or 0
        for key, label in (('accounts_rece', '应收账款'), ('inventory', '存货')):
            ky = yoy(g(key), prev_year.get(key))
            if ky is not None and ky - ry > 0.30 and ky > 0.30:
                flags.append({'flag': f'{label}异常增长', 'severity': 4,
                              'detail': f'{label}同比 {ky:+.1%}，显著高于营收同比 {ry:+.1%}'})
    # 4. 扣非亏损 / 扣非远低于净利
    dp, np2 = g('deducted_profit'), g('net_profit')
    if dp is not None and dp < 0:
        flags.append({'flag': '扣非亏损', 'severity': 5,
                      'detail': '扣非净利润为负，主业盈利能力存疑'})
    elif dp is not None and np2 not in (None, 0) and np2 > 0 and dp / np2 < 0.5:
        flags.append({'flag': '非经常损益占比高', 'severity': 3,
                      'detail': f'扣非净利仅占归母净利 {dp / np2:.0%}'})
    # 5. 商誉
    gr = g('goodwill_ratio')
    if gr is not None and gr > 0.30:
        flags.append({'flag': '商誉占比高', 'severity': 4,
                      'detail': f'商誉占净资产 {gr:.1%}，存在减值风险'})
    # 6. 审计意见
    audit = (fs.extra or {}).get('audit')
    if audit and audit not in ('标准无保留意见',):
        flags.append({'flag': '审计非标', 'severity': 5, 'detail': f'审计意见：{audit}'})
    # 7. 高杠杆
    dr = g('debt_ratio')
    if dr is not None and dr > 0.70:
        flags.append({'flag': '高杠杆', 'severity': 3,
                      'detail': f'资产负债率 {dr:.1%} 偏高'})
    return flags
