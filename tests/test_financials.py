# -*- coding: utf-8 -*-
"""test_financials.py — FinancialSet 构建 / 衍生指标 / 财务红旗。"""
from __future__ import annotations

import pytest

from conftest import make_fs
from financials import build_financial_set, compute_metrics, red_flags
from models import ReportPeriod


# ---------------- build_financial_set ----------------

def test_build_splits_statements():
    merged = {
        'revenue': 100.0, 'operate_cost': 60.0,          # income
        'total_assets': 500.0, 'goodwill': 5.0,          # balance
        'ocf': 30.0, 'capex': 8.0,                       # cashflow
        'roe': 0.18, 'custom_field': 1.5,                # → metrics
    }
    fs = build_financial_set('600519', '测试股份', ReportPeriod(2024, 'A'), merged,
                             extra={'audit': '标准无保留意见'})
    assert fs.code == 'SH600519'
    assert fs.income == {'revenue': 100.0, 'operate_cost': 60.0}
    assert fs.balance['total_assets'] == 500.0 and fs.balance['goodwill'] == 5.0
    assert fs.cashflow == {'ocf': 30.0, 'capex': 8.0}
    assert fs.metrics['custom_field'] == 1.5 and fs.metrics['roe'] == 0.18
    assert 'revenue' not in fs.metrics
    assert fs.extra['audit'] == '标准无保留意见'
    assert fs.fetched_at


def test_build_missing_keys_absent_not_none():
    fs = build_financial_set('000858', 'X', ReportPeriod(2024, 'A'), {'revenue': 1.0})
    assert 'total_assets' not in fs.balance
    assert fs.code == 'SZ000858'


# ---------------- compute_metrics ----------------

def _annual_fs(**over):
    income = {'revenue': 200.0, 'operate_cost': 120.0, 'net_profit': 40.0,
              'net_profit_all': 42.0, 'total_profit': 50.0, 'finance_expense': 5.0}
    balance = {'total_assets': 400.0, 'total_liab': 160.0, 'parent_equity': 240.0,
               'current_assets': 180.0, 'current_liab': 90.0, 'inventory': 30.0,
               'accounts_rece': 40.0, 'accounts_pay': 25.0}
    cashflow = {'ocf': 55.0, 'sales_cash': 220.0, 'capex': 10.0}
    kw = dict(income=income, balance=balance, cashflow=cashflow)
    for section, vals in over.items():
        kw[section].update(vals)
    return make_fs(**kw)


def test_profitability_metrics():
    fs = _annual_fs()
    m = compute_metrics(fs)
    assert m['gross_margin'] == pytest.approx(1 - 120 / 200)
    assert m['net_margin'] == pytest.approx(42 / 200)
    assert m['roe'] == pytest.approx(40 / 240)
    assert m['roa'] == pytest.approx(42 / 400)


def test_dupont_factors_present():
    fs = _annual_fs()
    m = compute_metrics(fs)
    # 杜邦三因子均存在且为正；产品与 ROE 近似但非严格相等
    # （dupont_margin 用 net_profit_all，roe 用 net_profit）
    assert m['dupont_margin'] > 0 and m['dupont_turnover'] > 0
    assert m['dupont_leverage'] > 1.0
    assert m['asset_turnover'] == m['dupont_turnover']


def test_solvency_metrics():
    fs = _annual_fs()
    m = compute_metrics(fs)
    assert m['debt_ratio'] == pytest.approx(160 / 400)
    assert m['current_ratio'] == pytest.approx(180 / 90)
    assert m['quick_ratio'] == pytest.approx((180 - 30) / 90)
    assert m['interest_cover'] == pytest.approx((50 + 5) / 5)
    assert m['interest_bearing_ratio'] == 0.0  # 无有息借款


def test_interest_cover_none_when_net_interest_income():
    """财务费用为负（净利息收入）时利息保障倍数无意义 → None。"""
    fs = _annual_fs(income={'finance_expense': -3.0})
    m = compute_metrics(fs)
    assert m['interest_cover'] is None
    assert 'interest_cover' not in fs.metrics  # None 不写回


def test_interest_bearing_ratio_with_loans():
    fs = _annual_fs(balance={'short_loan': 20.0, 'long_loan': 30.0,
                             'bond_payable': 10.0})
    m = compute_metrics(fs)
    assert m['interest_bearing_ratio'] == pytest.approx(60 / 400)


@pytest.mark.parametrize('kind,days', [('Q1', 90), ('H1', 180), ('Q3', 270), ('A', 360)])
def test_turnover_days_by_period_kind(kind, days):
    fs = _annual_fs()
    fs = make_fs(income=fs.income, balance=fs.balance, cashflow=fs.cashflow,
                 kind=kind)
    m = compute_metrics(fs)
    # 期末=期初（无 avg_base）：ar_days = 40/200*days
    assert m['ar_days'] == pytest.approx(40 / 200 * days)
    assert m['inv_days'] == pytest.approx(30 / 120 * days)
    assert m['ap_days'] == pytest.approx(25 / 120 * days)
    assert m['ccc'] == pytest.approx(m['ar_days'] + m['inv_days'] - m['ap_days'])


def test_avg_base_uses_mean():
    cur = _annual_fs()
    base = make_fs(balance={'total_assets': 200.0, 'parent_equity': 120.0,
                            'accounts_rece': 20.0})
    m = compute_metrics(cur, avg_base=base)
    assert m['dupont_turnover'] == pytest.approx(200 / ((400 + 200) / 2))
    assert m['ar_days'] == pytest.approx(((40 + 20) / 2) / 200 * 360)


def test_yoy_metrics_with_prev_year():
    cur = _annual_fs()
    prev = make_fs(year=2023, income={'revenue': 160.0, 'net_profit': 32.0,
                                      'deducted_profit': 30.0},
                   balance={'total_assets': 320.0}, cashflow={'ocf': 40.0})
    m = compute_metrics(cur, prev_year=prev)
    assert m['revenue_yoy'] == pytest.approx(0.25)
    assert m['net_profit_yoy'] == pytest.approx(0.25)
    assert m['deducted_yoy'] is None          # 本期缺扣非
    assert m['ocf_yoy'] == pytest.approx(0.375)
    assert m['assets_yoy'] == pytest.approx(0.25)


def test_cashflow_metrics_and_fcf():
    fs = _annual_fs()
    m = compute_metrics(fs)
    assert m['net_cash_ratio'] == pytest.approx(55 / 40)
    assert m['cash_income_ratio'] == pytest.approx(220 / 200)
    assert m['fcf'] == pytest.approx(55 - 10)


def test_goodwill_ratio_zero_when_absent():
    fs = _annual_fs()
    assert compute_metrics(fs)['goodwill_ratio'] == 0.0
    fs2 = _annual_fs(balance={'goodwill': 48.0})
    assert compute_metrics(fs2)['goodwill_ratio'] == pytest.approx(48 / 240)


def test_metrics_none_not_written_back():
    fs = make_fs(income={'revenue': 100.0})
    compute_metrics(fs)
    assert all(v is not None for v in fs.metrics.values())


# ---------------- red_flags ----------------

def test_flag_cash_divergence():
    fs = make_fs(metrics={'net_profit': 10.0, 'net_cash_ratio': 0.3})
    flags = red_flags(fs)
    assert any(f['flag'] == '现金流背离' and f['severity'] == 5 for f in flags)
    # 净现比健康 → 不触发
    fs2 = make_fs(metrics={'net_profit': 10.0, 'net_cash_ratio': 1.2})
    assert not any(f['flag'] == '现金流背离' for f in red_flags(fs2))


def test_flag_negative_ocf_streak():
    cur = make_fs(cashflow={'ocf': -5.0})
    flags = red_flags(cur)
    f = next(f for f in flags if f['flag'] == '经营现金流为负')
    assert f['severity'] == 4 and '连续' not in f['detail']
    # 前两期也为负 → 连续 3 期 → severity 5
    hist = [make_fs(cashflow={'ocf': -1.0}), make_fs(cashflow={'ocf': -2.0})]
    f2 = next(f for f in red_flags(cur, series=hist) if f['flag'] == '经营现金流为负')
    assert f2['severity'] == 5 and '连续 3 期' in f2['detail']


def test_flag_abnormal_receivable_growth():
    cur = make_fs(income={'revenue': 110.0}, balance={'accounts_rece': 60.0})
    prev = make_fs(year=2023, income={'revenue': 100.0},
                   balance={'accounts_rece': 40.0})
    flags = red_flags(cur, prev_year=prev)
    assert any(f['flag'] == '应收账款异常增长' for f in flags)
    # 应收增速与营收同步 → 不触发
    cur2 = make_fs(income={'revenue': 150.0}, balance={'accounts_rece': 60.0})
    assert not any('异常增长' in f['flag'] for f in red_flags(cur2, prev_year=prev))


def test_flag_deducted_loss_and_nonrecurring():
    fs = make_fs(metrics={'deducted_profit': -1.0, 'net_profit': 5.0})
    assert any(f['flag'] == '扣非亏损' and f['severity'] == 5
               for f in red_flags(fs))
    fs2 = make_fs(metrics={'deducted_profit': 2.0, 'net_profit': 10.0})
    assert any(f['flag'] == '非经常损益占比高' and f['severity'] == 3
               for f in red_flags(fs2))
    fs3 = make_fs(metrics={'deducted_profit': 9.0, 'net_profit': 10.0})
    assert not any(f['flag'] in ('扣非亏损', '非经常损益占比高')
                   for f in red_flags(fs3))


def test_flag_goodwill_audit_leverage():
    fs = make_fs(metrics={'goodwill_ratio': 0.45, 'debt_ratio': 0.75},
                 )
    fs.extra['audit'] = '保留意见'
    flags = {f['flag']: f for f in red_flags(fs)}
    assert flags['商誉占比高']['severity'] == 4
    assert flags['审计非标']['severity'] == 5 and '保留意见' in flags['审计非标']['detail']
    assert flags['高杠杆']['severity'] == 3
    # 标准意见 + 低商誉 + 低杠杆 → 全不触发
    clean = make_fs(metrics={'goodwill_ratio': 0.1, 'debt_ratio': 0.4})
    clean.extra['audit'] = '标准无保留意见'
    assert red_flags(clean) == []
