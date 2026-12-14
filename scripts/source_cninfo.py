# -*- coding: utf-8 -*-
"""cninfo.py — 巨潮资讯公告源（定期报告 PDF 原文 + 业绩预告公告）。

POST http://www.cninfo.com.cn/new/hisAnnouncement/query
PDF 全文地址：http://static.cninfo.com.cn/{adjunctUrl}
"""
from __future__ import annotations

import datetime
import json
import sys
from typing import Dict, List, Optional

sys.dont_write_bytecode = True

import sys as _sys, os as _os
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

from models import NewsItem, ReportPeriod
from normalize import cninfo_column, split_code

QUERY_URL = 'http://www.cninfo.com.cn/new/hisAnnouncement/query'
PDF_BASE = 'http://static.cninfo.com.cn/'

# 巨潮分类 → 我们统一的 kind
CATEGORIES = {
    'A':  'category_ndbg_szsh',
    'H1': 'category_bndbg_szsh',
    'Q1': 'category_yjdbg_szsh',
    'Q3': 'category_sjdbg_szsh',
    'preview': 'category_yjygjxz_szsh',
}

# 摘要版剔除词（只要全文版）
_SKIP_TITLE = ('摘要', '英文', '已取消', '英文版')


def _ts_to_date(ms) -> str:
    try:
        return datetime.datetime.fromtimestamp(int(ms) / 1000).strftime('%Y-%m-%d')
    except Exception:
        return ''


class CninfoSource:
    def __init__(self, transport):
        self.t = transport

    def query(self, code: str, category: str, se_date: str,
              page: int = 1, page_size: int = 30) -> Dict:
        mkt, digits, _ = split_code(code)
        data = {
            'pageNum': page, 'pageSize': page_size,
            'column': cninfo_column(code), 'tabName': 'fulltext',
            'plate': '', 'stock': digits, 'searchkey': '',
            'secid': '', 'category': category, 'trade': '',
            'seDate': se_date, 'sortName': '', 'sortType': '',
            'isHLtitle': 'true',
        }
        # Transport.post_form 返回原始 bytes，此处统一解析为 JSON
        raw = self.t.post_form(QUERY_URL, data, headers={'User-Agent': 'Mozilla/5.0'})
        if isinstance(raw, bytes):
            raw = raw.decode('utf-8', 'replace')
        if isinstance(raw, str):
            try:
                return json.loads(raw)
            except ValueError:
                return {}
        return raw

    def announcements(self, code: str, period: Optional[ReportPeriod] = None,
                      kind: str = 'A', max_pages: int = 2) -> List[NewsItem]:
        """定期报告公告列表 → NewsItem(kind='announcement', pdf_url=...)。"""
        cat = CATEGORIES.get(kind, CATEGORIES['A'])
        if period is not None:
            se_date = f'{period.year}-01-01~{period.year + 1}-06-30'
        else:
            se_date = ''
        items: List[NewsItem] = []
        for page in range(1, max_pages + 1):
            resp = self.query(code, cat, se_date, page=page)
            anns = (resp or {}).get('announcements') or []
            if not anns:
                break
            for a in anns:
                title = (a.get('announcementTitle') or '').replace('<em>', '').replace('</em>', '')
                if any(w in title for w in _SKIP_TITLE):
                    continue
                adjunct = a.get('adjunctUrl') or ''
                items.append(NewsItem(
                    title=title,
                    url=f'http://www.cninfo.com.cn/new/disclosure/detail?announcementId={a.get("announcementId", "")}',
                    source='巨潮资讯',
                    published=_ts_to_date(a.get('announcementTime')),
                    kind='announcement',
                    pdf_url=(PDF_BASE + adjunct) if adjunct else '',
                ))
            if len(anns) < 30:
                break
        return items

    def report_pdf(self, code: str, period: ReportPeriod) -> Optional[NewsItem]:
        """定位指定报告期的正式报告 PDF（排除摘要/取消）。"""
        items = self.announcements(code, period=period, kind=period.kind)
        for item in items:
            if period.label[:4] in item.title or str(period.year) in item.title:
                return item
        return items[0] if items else None
