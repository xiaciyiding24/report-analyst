# -*- coding: utf-8 -*-
"""news.py — 新闻舆情聚合 + 情感打分。

主通道：东财全网搜索（cmsArticleWebOld，JSONP 剥壳）。
情感打分：财经正负向词典计数法（pos-neg)/(pos+neg+1)，输出 -1..1。
"""
from __future__ import annotations

import json
import re
import sys
from typing import Dict, List
from urllib.parse import quote

sys.dont_write_bytecode = True

from models import NewsItem
from source_eastmoney import strip_jsonp

SEARCH_URL = 'https://search-api-web.eastmoney.com/search/jsonp'

POSITIVE = ['增长', '超预期', '创新高', '大增', '翻倍', '净利增', '分红', '回购', '中标',
            '获批', '签约', '利好', '突破', '扩产', '提价', '满产', '订单', '回暖',
            '修复', '突围', '领跑', '增持', '扭亏', '盈利']
NEGATIVE = ['下滑', '亏损', '违规', '处罚', '立案', '退市', '减持', '质押', '诉讼',
            '不及预期', '暴雷', '商誉减值', '裁员', '停产', '降价', '问询', '警示',
            '跌停', '冻结', '违约', '欠款', '虚增', '造假', '戴帽']

_HTML_TAG = re.compile(r'<[^>]+>')


def sentiment_score(text: str) -> float:
    """词典法情感分 -1..1；空文本 0。"""
    if not text:
        return 0.0
    pos = sum(text.count(w) for w in POSITIVE)
    neg = sum(text.count(w) for w in NEGATIVE)
    if pos == 0 and neg == 0:
        return 0.0
    return round((pos - neg) / (pos + neg + 1), 3)


def sentiment_label(score: float) -> str:
    if score >= 0.3:
        return '正面'
    if score <= -0.3:
        return '负面'
    return '中性'


def _search_param(keyword: str, page: int, page_size: int) -> str:
    param = {
        'uid': '', 'keyword': keyword, 'type': ['cmsArticleWebOld'],
        'client': 'web', 'clientType': 'web', 'clientVersion': 'curr',
        'param': {'cmsArticleWebOld': {
            'searchScope': 'default', 'sort': 'time', 'pageIndex': page,
            'pageSize': page_size, 'preTag': '', 'postTag': ''}},
    }
    return json.dumps(param, ensure_ascii=False, separators=(',', ':'))


def search_url(keyword: str, page: int = 1, page_size: int = 10) -> str:
    return f'{SEARCH_URL}?cb=cb&param={quote(_search_param(keyword, page, page_size))}'


def _find_article_lists(node, acc: List[List[Dict]]):
    """递归找含 title 键的 dict 列表（东财返回结构随版本漂移，防御性解析）。"""
    if isinstance(node, list):
        if node and all(isinstance(x, dict) for x in node) and any('title' in x for x in node):
            acc.append(node)
        for x in node:
            _find_article_lists(x, acc)
    elif isinstance(node, dict):
        for v in node.values():
            _find_article_lists(v, acc)


class NewsAggregator:
    def __init__(self, transport):
        self.t = transport

    def search(self, keyword: str, limit: int = 15, max_pages: int = 3) -> List[NewsItem]:
        items: List[NewsItem] = []
        seen = set()
        for page in range(1, max_pages + 1):
            text = self.t.get_text(search_url(keyword, page, min(limit, 20)))
            payload = strip_jsonp(text)
            lists: List[List[Dict]] = []
            _find_article_lists(payload, lists)
            rows = lists[0] if lists else []
            if not rows:
                break
            for r in rows:
                title = _HTML_TAG.sub('', str(r.get('title') or '')).strip()
                if not title or title in seen:
                    continue
                seen.add(title)
                summary = _HTML_TAG.sub('', str(r.get('content') or r.get('summary') or ''))[:200]
                items.append(NewsItem(
                    title=title,
                    url=str(r.get('url') or r.get('art_url') or ''),
                    source=str(r.get('mediaName') or r.get('source') or '东方财富'),
                    published=str(r.get('showTime') or r.get('publishTime') or '')[:16],
                    summary=summary,
                    kind='news',
                    sentiment=sentiment_score(title + ' ' + summary),
                ))
                if len(items) >= limit:
                    return items
        return items

    def company_news(self, code: str, name: str, limit: int = 15) -> List[NewsItem]:
        kw = name or code
        return self.search(kw, limit=limit)

    @staticmethod
    def aggregate_sentiment(items: List[NewsItem]) -> Dict:
        """舆情汇总：均分 + 正/中/负计数。"""
        if not items:
            return {'avg': 0.0, 'positive': 0, 'neutral': 0, 'negative': 0, 'total': 0}
        pos = sum(1 for i in items if i.sentiment >= 0.3)
        neg = sum(1 for i in items if i.sentiment <= -0.3)
        avg = sum(i.sentiment for i in items) / len(items)
        return {'avg': round(avg, 3), 'positive': pos,
                'neutral': len(items) - pos - neg, 'negative': neg, 'total': len(items)}
