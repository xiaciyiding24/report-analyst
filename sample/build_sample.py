# -*- coding: utf-8 -*-
"""build_sample.py — 生成 sample/ 离线演示 fixtures（虚构数据，仅供 demo/测试）。

运行：python sample/build_sample.py
产出：sample/demo_routes.json —— [{'substr': URL子串, 'payload': ...}] 列表，
由 pipeline.load_demo_transport 装配进 FakeTransport。

演示公司「演示股份」（虚构）：白酒式高毛利稳增长，2019A-2024A + 2023/2024 H1/Q3；
三家同业（演示同业A/B/C）毛利/ROE/增速各有高低，用于横向对比演示。
"""
from __future__ import annotations

import json
import os
import sys

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
SHARES = 1.256e9  # 股本 12.56 亿（虚构）

# (期末日, 营收亿, 归母净利亿) —— 演示股份主线
TARGET_PERIODS = [
    ('2019-12-31', 80.0, 40.0), ('2020-12-31', 92.0, 46.0),
    ('2021-12-31', 106.0, 53.0), ('2022-12-31', 124.0, 62.0),
    ('2023-12-31', 145.0, 70.0), ('2024-12-31', 158.0, 75.0),
    ('2024-09-30', 120.0, 56.0), ('2023-09-30', 108.0, 50.0),
    ('2024-06-30', 80.0, 38.0), ('2023-06-30', 71.0, 35.0),
]

# 同业：代码、简称、毛利率、负债率、ROE、两期数据（用于同比）
PEERS = [
    ('SZ000858', '演示同业A', 0.75, 0.42, 0.18,
     [('2023-12-31', 140.0, 42.0), ('2024-12-31', 150.0, 44.0)]),
    ('SZ000568', '演示同业B', 0.82, 0.38, 0.20,
     [('2023-12-31', 60.0, 12.0), ('2024-12-31', 66.0, 13.2)]),
    ('SH600809', '演示同业C', 0.70, 0.45, 0.12,
     [('2023-12-31', 55.0, 8.0), ('2024-12-31', 54.0, 7.5)]),
]


def _stmt_rows(periods, gm=0.91, debt=0.20, roe=0.30, name='演示股份'):
    """生成 zyzb/lrb/zcfzb/xjllb 四种接口行（按日期对齐，金额单位元）。"""
    prev = {}
    zyzb_rows, lrb_rows, zcfzb_rows, xjllb_rows = [], [], [], []
    for date, rev_yi, np_yi in periods:
        rev, np_ = rev_yi * 1e8, np_yi * 1e8
        cost = rev * (1 - gm)
        total_profit = np_ / 0.75
        ocf = np_ * 1.15
        equity = np_ / roe
        assets = equity / (1 - debt)
        liab = assets - equity
        md = date[5:10]
        yoy_rev = yoy_np = None
        if prev.get(md):
            prev_rev, prev_np = prev[md]
            yoy_rev = (rev / prev_rev - 1) * 100
            yoy_np = (np_ / prev_np - 1) * 100
        prev[md] = (rev, np_)
        common = {'REPORT_DATE': date + ' 00:00:00', 'SECURITY_NAME_ABBR': name}
        zyzb_rows.append({**common,
                          'EPSJB': round(np_ / SHARES, 2),
                          'BPS': round(equity / SHARES, 2),
                          'MGJYXJJE': round(ocf / SHARES, 2),
                          'ROETZD': round(np_ / equity * 100, 2),
                          'XSMLL': round(gm * 100, 2),
                          'XSJLL': round(np_ / 0.97 / rev * 100, 2),
                          'ZCFZL': round(liab / assets * 100, 2),
                          'TOTALOPERATEREVETZ': yoy_rev,
                          'PARENTNETPROFITTZ': yoy_np,
                          'TOTALOPERATEREVE': rev,
                          'PARENTNETPROFIT': np_,
                          'KCFJCXSYJLR': np_ * 0.98})
        lrb_rows.append({**common,
                         'TOTAL_OPERATE_INCOME': rev, 'OPERATE_COST': cost,
                         'OPERATE_PROFIT': total_profit * 0.98,
                         'TOTAL_PROFIT': total_profit,
                         'INCOME_TAX': total_profit - np_ / 0.97,
                         'NETPROFIT': np_ / 0.97, 'PARENT_NETPROFIT': np_,
                         'DEDUCT_PARENT_NETPROFIT': np_ * 0.98,
                         'FINANCE_EXPENSE': -rev * 0.008,
                         'SALE_EXPENSE': rev * 0.032,
                         'MANAGE_EXPENSE': rev * 0.068,
                         'RESEARCH_EXPENSE': rev * 0.005})
        zcfzb_rows.append({**common,
                           'TOTAL_ASSETS': assets, 'TOTAL_LIABILITIES': liab,
                           'TOTAL_EQUITY': equity, 'TOTAL_PARENT_EQUITY': equity,
                           'MONETARYFUNDS': assets * 0.55,
                           'ACCOUNTS_RECE': rev * 0.005,
                           'INVENTORY': rev * 0.20,
                           'ACCOUNTS_PAYABLE': rev * 0.04,
                           'TOTAL_CURRENT_ASSETS': assets * 0.8,
                           'TOTAL_CURRENT_LIAB': liab * 0.9,
                           'GOODWILL': 0, 'SHORT_LOAN': 0,
                           'LONG_LOAN': liab * 0.1, 'BOND_PAYABLE': 0})
        xjllb_rows.append({**common,
                           'NETCASH_OPERATE': ocf, 'SALES_SERVICES': rev * 1.13,
                           'CONSTRUCT_LONG_ASSET': rev * 0.025,
                           'NETCASH_INVEST': -rev * 0.06,
                           'NETCASH_FINANCE': -np_ * 0.55,
                           'CCE_ADD': ocf - rev * 0.025 - np_ * 0.55})
    return zyzb_rows, lrb_rows, zcfzb_rows, xjllb_rows


def _wrap(rows):
    return {'code': 0, 'data': rows}


def _f10_routes(code, rows):
    zyzb, lrb, zcfzb, xjllb = rows
    q = 'companyType=4&reportDateType=0&reportType=1&dates=&code='
    return [
        {'substr': f'ZYZBAjaxNew?type=0&code={code}', 'payload': _wrap(zyzb)},
        {'substr': f'lrbAjaxNew?{q}{code}', 'payload': _wrap(lrb)},
        {'substr': f'zcfzbAjaxNew?{q}{code}', 'payload': _wrap(zcfzb)},
        {'substr': f'xjllbAjaxNew?{q}{code}', 'payload': _wrap(xjllb)},
    ]


def main():
    routes = []

    # ---- 同业（特定 code 路由须先于通用路由注册）----
    for code, pname, gm, debt, roe, periods in PEERS:
        routes += _f10_routes(code, _stmt_rows(periods, gm=gm, debt=debt,
                                               roe=roe, name=pname))

    # ---- 目标公司（通用路由兜底）----
    zyzb, lrb, zcfzb, xjllb = _stmt_rows(TARGET_PERIODS)
    # 2024A 管理费用一次性抬升 → 触发科目异动雷达（demo 演示点）
    for row in lrb:
        if row.get('REPORT_DATE', '').startswith('2024-12-31'):
            rev = row['TOTAL_OPERATE_INCOME']
            row['MANAGE_EXPENSE'] = rev * 0.105
    routes += [
        {'substr': 'ZYZBAjaxNew', 'payload': _wrap(zyzb)},
        {'substr': 'lrbAjaxNew', 'payload': _wrap(lrb)},
        {'substr': 'zcfzbAjaxNew', 'payload': _wrap(zcfzb)},
        {'substr': 'xjllbAjaxNew', 'payload': _wrap(xjllb)},
        # 业绩预告 / 快报
        {'substr': 'RPT_PUBLIC_OP_NEWPREDICT', 'payload': {'result': {'data': [
            {'NOTICETITLE': '演示股份2024年年度业绩预告',
             'NOTICE_DATE': '2025-01-15'}]}}},
        {'substr': 'RPT_PUBLIC_OP_NEWEXPRESS', 'payload': {'result': {'data': [
            {'NOTICETITLE': '演示股份2024年年度业绩快报',
             'NOTICE_DATE': '2025-02-20'}]}}},
        # 巨潮公告
        {'substr': 'hisAnnouncement', 'payload': {
            'totalAnnouncement': 2,
            'announcements': [
                {'announcementId': '1210001',
                 'announcementTitle': '演示股份：2024年年度报告',
                 'adjunctUrl': 'finalpage/2025-03-30/1210001.PDF',
                 'announcementTime': 1743264000000},
                {'announcementId': '1210002',
                 'announcementTitle': '演示股份：2024年年度报告摘要',
                 'adjunctUrl': 'finalpage/2025-03-30/1210002.PDF',
                 'announcementTime': 1743264000000}]}},
        # 新闻搜索（jsonp 字符串）
        {'substr': 'search-api-web', 'payload': 'cb(' + json.dumps({'data': {'list': [
            {'title': '演示股份2024年报：营收净利双增，毛利率维持高位',
             'content': '公司发布年报，营收同比增长9%，归母净利润增长7%，分红率提升',
             'url': 'https://example.com/n1', 'mediaName': '演示财经',
             'showTime': '2025-03-30 10:00:00'},
            {'title': '演示股份拟每10股派现25元，股息率具吸引力',
             'content': '分红方案超预期，现金流充裕',
             'url': 'https://example.com/n2', 'mediaName': '演示证券',
             'showTime': '2025-03-30 12:30:00'},
            {'title': '行业批价承压，演示股份一季度动销引关注',
             'content': '渠道库存去化偏慢，市场担忧需求疲软',
             'url': 'https://example.com/n3', 'mediaName': '演示酒业观察',
             'showTime': '2025-04-02 09:00:00'},
        ]}}, ensure_ascii=False) + ')'},
        # 同业识别（F10 行业分析页）
        {'substr': 'IndustryAnalysis/PageAjax', 'payload': {'data': {
            'hangye': [{'SECURITY_CODE': '000858', 'SECURITY_NAME_ABBR': '演示同业A'},
                       {'SECURITY_CODE': '000568', 'SECURITY_NAME_ABBR': '演示同业B'},
                       {'SECURITY_CODE': '600809', 'SECURITY_NAME_ABBR': '演示同业C'}]}}},
    ]

    out = os.path.join(HERE, 'demo_routes.json')
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(routes, f, ensure_ascii=False, indent=1)
    print(f'写入 {out}：{len(routes)} 条路由')
    return out


if __name__ == '__main__':
    main()
