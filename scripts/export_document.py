# -*- coding: utf-8 -*-
"""document.py — 统一文档 IR：AnalysisResult → 渲染无关的块序列。

所有导出格式（Word/PPT/PDF/Markdown/HTML）消费同一份 IR，保证内容一致。
块类型：h1/h2/p/quote/bullets/table/image/pagebreak/kv。
"""
from __future__ import annotations

import datetime
import sys
from typing import Dict, List, Optional

sys.dont_write_bytecode = True

import config
from models import AnalysisResult
from normalize import fmt_pct, fmt_value


def _fv(key: str, v) -> str:
    return fmt_value(key, v, config.METRIC_META)


def _pct(v) -> str:
    return fmt_pct(v) if v is not None else '-'


def build_document(res: AnalysisResult, charts: Dict[str, str],
                   options: Optional[Dict] = None) -> Dict:
    meta = dict(res.meta or {})
    meta.setdefault('generated', datetime.datetime.now().strftime('%Y-%m-%d %H:%M'))
    meta.setdefault('version', config.VERSION)
    doc: Dict = {
        'title': f'{res.name}（{res.code[2:]}）{res.period.label}解读报告',
        'subtitle': f"生成时间 {meta['generated']} ｜ 数据源：东方财富F10/巨潮资讯 ｜ "
                    f'report-analyst v{config.VERSION}',
        'meta': meta,
        'blocks': [],
    }
    b: List = doc['blocks']

    # 摘要
    b.append({'type': 'h1', 'text': '摘要'})
    b.append({'type': 'quote', 'text': res.summary or '（摘要生成失败）'})

    # 一、核心指标
    b.append({'type': 'h1', 'text': '一、核心指标总览'})
    cur = res.current
    kv = []
    for mkey in config.CORE_METRICS:
        label = config.METRIC_META.get(mkey, (mkey,))[0]
        kv.append((label, _fv(mkey, cur.get(mkey))))
    b.append({'type': 'kv', 'pairs': kv, 'cols': 3})

    # 二、量化评分
    b.append({'type': 'h1', 'text': '二、量化评分'})
    if res.scores:
        s = res.scores
        rows = [[dim, f'{val:.0f}'] for dim, val in s.dims.items()]
        rows.append(['综合', f'{s.composite:.0f}（{s.rating}）'])
        if res.prev_scores and res.meta.get('score_delta'):
            d = res.meta['score_delta']
            rows.append(['较上期', f"{d['composite']:+.1f} 分（{d.get('rating_from','-')}→{d.get('rating_to','-')}）"])
        b.append({'type': 'table', 'headers': ['维度', '得分(0-100)'], 'rows': rows})
    if 'score_radar' in charts:
        b.append({'type': 'image', 'path': charts['score_radar'], 'caption': '五维评分雷达'})

    # 三、纵向对比
    b.append({'type': 'h1', 'text': '三、纵向对比（与历史同期）'})
    vrows = res.vertical.get('rows', [])
    if vrows:
        table = []
        for r in vrows:
            table.append([r['label'], _fv(r['metric'], r['current']),
                          _fv(r['metric'], r['prev_year']), _pct(r['yoy']),
                          _pct(r['qoq'])])
        b.append({'type': 'table',
                  'headers': ['指标', '本期', '上年同期', '同比', '环比'],
                  'rows': table})
    for key, cap in (('revenue_profit', '营收与净利趋势'),
                     ('profitability', '盈利能力趋势')):
        if key in charts:
            b.append({'type': 'image', 'path': charts[key], 'caption': cap})
    tfinds = [f for f in res.findings if f.category == '趋势']
    if tfinds:
        b.append({'type': 'h2', 'text': '趋势判断'})
        b.append({'type': 'bullets', 'items': [f'{f.title}：{f.detail}' for f in tfinds]})

    # 四、横向对比
    b.append({'type': 'h1', 'text': '四、横向对比（与同业公司）'})
    hrows = res.horizontal.get('rows', [])
    if hrows:
        table = []
        for r in hrows:
            rank = f"{r['rank']}/{r['total']}" if r.get('rank') else '-'
            table.append([r['label'], _fv(r['metric'], r['target']),
                          _fv(r['metric'], r['median']), rank,
                          f"{r['percentile']:.0f}%" if r.get('percentile') is not None else '-',
                          r.get('verdict', '-')])
        b.append({'type': 'table',
                  'headers': ['指标', '本公司', '同业中位', '排名', '分位', '判定'],
                  'rows': table})
        peers_names = '、'.join(p.name for p in res.peers if p.code in res.peer_financials)
        if peers_names:
            b.append({'type': 'p', 'text': f'同业样本：{peers_names}'})
    else:
        b.append({'type': 'p', 'text': '未提供同业数据（可用 --peers 指定同业公司代码）。'})
    if 'peer_bars' in charts:
        b.append({'type': 'image', 'path': charts['peer_bars'], 'caption': '同业对比'})
    for cat, title in (('共性', '相同点'), ('差异', '不同点')):
        finds = [f for f in res.findings if f.category == cat]
        if finds:
            b.append({'type': 'h2', 'text': title})
            b.append({'type': 'bullets', 'items': [f.detail for f in finds]})

    # 五、异动雷达
    b.append({'type': 'h1', 'text': '五、科目异动雷达'})
    if res.anomalies:
        table = [[a['label'], _fv(a['metric'], a['prev']), _fv(a['metric'], a['current']),
                  _pct(a['yoy'])] for a in res.anomalies[:12]]
        b.append({'type': 'table',
                  'headers': ['科目', '上年同期', '本期', '同比'], 'rows': table})
        if 'anomalies' in charts:
            b.append({'type': 'image', 'path': charts['anomalies'], 'caption': '异动雷达'})
    else:
        b.append({'type': 'p', 'text': f"本期无 |同比|≥{config.YOY_ALERT:.0%} 的重大异动科目。"})

    # 六、现金流与质量
    b.append({'type': 'h1', 'text': '六、现金流与盈利质量'})
    qkv = [('经营现金流净额', _fv('ocf', cur.get('ocf'))),
           ('净现比', _fv('net_cash_ratio', cur.get('net_cash_ratio'))),
           ('销售收现比', _fv('cash_income_ratio', cur.get('cash_income_ratio'))),
           ('自由现金流(估)', _fv('fcf', cur.get('fcf'))),
           ('扣非净利润', _fv('deducted_profit', cur.get('deducted_profit')))]
    b.append({'type': 'kv', 'pairs': qkv, 'cols': 3})
    for key, cap in (('cashflow', '利润 vs 现金流'), ('dupont', '杜邦分解')):
        if key in charts:
            b.append({'type': 'image', 'path': charts[key], 'caption': cap})

    # 七、财务红旗
    b.append({'type': 'h1', 'text': '七、财务红旗体检'})
    if res.red_flags:
        b.append({'type': 'table', 'headers': ['红旗', '严重度', '说明'],
                  'rows': [[f['flag'], '★' * f['severity'], f['detail']]
                           for f in res.red_flags]})
    else:
        b.append({'type': 'p', 'text': '未发现重大财务红旗。'})

    # 八、亮点与风险
    b.append({'type': 'h1', 'text': '八、亮点与风险解读'})
    for cat in ('亮点', '风险'):
        finds = [f for f in res.findings if f.category == cat]
        if finds:
            b.append({'type': 'h2', 'text': cat})
            b.append({'type': 'bullets',
                      'items': [f'{f.title}：{f.detail}' for f in finds]})

    # 九、新闻舆情
    if res.news:
        b.append({'type': 'h1', 'text': '九、相关新闻舆情'})
        agg = meta.get('news_sentiment') or {}
        if agg:
            b.append({'type': 'p',
                      'text': f"舆情概览：共 {agg.get('total', 0)} 条，正面 {agg.get('positive', 0)} / "
                              f"中性 {agg.get('neutral', 0)} / 负面 {agg.get('negative', 0)}，"
                              f"平均情感分 {agg.get('avg', 0):+.2f}。"})
        rows = []
        from source_news import sentiment_label
        for n in res.news[:15]:
            rows.append([n.published[:10], n.title[:40], n.source,
                         sentiment_label(n.sentiment)])
        b.append({'type': 'table', 'headers': ['日期', '标题', '来源', '情感'],
                  'rows': rows})

    # 附录
    b.append({'type': 'pagebreak'})
    b.append({'type': 'h1', 'text': '附录'})
    b.append({'type': 'h2', 'text': '指标口径'})
    b.append({'type': 'bullets', 'items': [
        '金额单位统一为人民币元（展示时自动折算亿/万）；比率为小数（0.15=15%）。',
        '净现比 = 经营现金流净额 / 归母净利润；销售收现比 = 销售商品收到现金 / 营业总收入。',
        '自由现金流(估) = 经营现金流净额 − 购建长期资产支付现金（资本开支近似）。',
        '周转天数按报告期累计天数折算（Q1=90/H1=180/Q3=270/年报=360）。',
        '五维评分：盈利30%/成长25%/偿债15%/营运15%/现金流15%，同业数据可得时以分位数修正50%。',
    ]})
    b.append({'type': 'h2', 'text': '免责声明'})
    b.append({'type': 'p', 'text': '本报告由 report-analyst 自动生成，数据来源为公开披露信息，'
                                   '仅供研究参考，不构成投资建议。'})
    return doc
