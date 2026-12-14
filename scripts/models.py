# -*- coding: utf-8 -*-
"""models.py — 数据模型与报告期工具。

所有分析/导出/知识库模块共用的不可变数据结构。
金额统一为「元」（float），比率统一为小数（0.15 = 15%）。
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Optional

sys.dont_write_bytecode = True

from config import KIND_END_MD, KIND_ORDER, REPORT_KINDS

_PERIOD_PATTERNS = [
    (re.compile(r'^(\d{4})\s*[-/]?\s*(?:A|年报|annual)$', re.I), 'A'),
    (re.compile(r'^(\d{4})\s*[-/]?\s*(?:H1|半年报?|中报|semi)$', re.I), 'H1'),
    (re.compile(r'^(\d{4})\s*[-/]?\s*(?:Q1|一季报)$', re.I), 'Q1'),
    (re.compile(r'^(\d{4})\s*[-/]?\s*(?:Q3|三季报)$', re.I), 'Q3'),
    (re.compile(r'^(\d{4})-03-31$'), 'Q1'),
    (re.compile(r'^(\d{4})-06-30$'), 'H1'),
    (re.compile(r'^(\d{4})-09-30$'), 'Q3'),
    (re.compile(r'^(\d{4})-12-31$'), 'A'),
]


@dataclass(frozen=True)
class ReportPeriod:
    """报告期：年份 + 类型（Q1/H1/Q3/A）。"""

    year: int
    kind: str  # Q1/H1/Q3/A

    def __post_init__(self):
        if self.kind not in REPORT_KINDS:
            raise ValueError(f'未知报告类型: {self.kind}')
        if not (1990 <= self.year <= 2100):
            raise ValueError(f'非法年份: {self.year}')

    @property
    def label(self) -> str:
        return f'{self.year}{REPORT_KINDS[self.kind]}'

    @property
    def key(self) -> str:
        return f'{self.year}{self.kind}'

    @property
    def end_date(self) -> str:
        return f'{self.year}-{KIND_END_MD[self.kind]}'

    @property
    def sort_key(self) -> tuple:
        return (self.year, KIND_ORDER[self.kind])

    def prev_year(self) -> 'ReportPeriod':
        return ReportPeriod(self.year - 1, self.kind)

    def prev_quarter(self) -> 'ReportPeriod':
        """上一报告期（Q1→上年A 不合适时返回上年年报前的三季报逻辑：
        财报累计口径下环比用上一报告期）。"""
        order = KIND_ORDER[self.kind]
        if order == 1:
            return ReportPeriod(self.year - 1, 'A')
        prev_kind = {2: 'Q1', 3: 'H1', 4: 'Q3'}[order]
        return ReportPeriod(self.year, prev_kind)

    def is_annual(self) -> bool:
        return self.kind == 'A'

    @classmethod
    def parse(cls, text: str) -> 'ReportPeriod':
        t = (text or '').strip()
        for pat, kind in _PERIOD_PATTERNS:
            m = pat.match(t)
            if m:
                return cls(int(m.group(1)), kind)
        raise ValueError(f'无法解析报告期: {text!r}（支持 2024A/2024H1/2024Q1/2024Q3/2024年报/2024-12-31）')

    def __str__(self) -> str:
        return self.label


@dataclass
class FinancialSet:
    """一期财务数据：三大报表关键科目 + 衍生指标。"""
    code: str                      # SH600519 规范代码
    name: str
    period: ReportPeriod
    income: Dict[str, Optional[float]] = field(default_factory=dict)
    balance: Dict[str, Optional[float]] = field(default_factory=dict)
    cashflow: Dict[str, Optional[float]] = field(default_factory=dict)
    metrics: Dict[str, Optional[float]] = field(default_factory=dict)
    extra: Dict[str, object] = field(default_factory=dict)   # 审计意见/分红方案/披露日期等
    source: str = ''
    fetched_at: str = ''

    def get(self, key: str, default=None):
        if key in self.metrics:
            return self.metrics.get(key, default)
        for d in (self.income, self.balance, self.cashflow):
            if key in d:
                return d.get(key, default)
        return default


@dataclass
class NewsItem:
    title: str
    url: str = ''
    source: str = ''
    published: str = ''          # YYYY-MM-DD HH:MM 或 YYYY-MM-DD
    summary: str = ''
    kind: str = 'news'           # news / announcement / preview / express
    sentiment: float = 0.0       # -1..1
    pdf_url: str = ''

    def to_dict(self) -> Dict:
        return dict(title=self.title, url=self.url, source=self.source,
                    published=self.published, summary=self.summary, kind=self.kind,
                    sentiment=self.sentiment, pdf_url=self.pdf_url)


@dataclass
class PeerInfo:
    code: str
    name: str
    industry: str = ''
    market_cap: Optional[float] = None


@dataclass
class Finding:
    """解读引擎产出的结构化发现。"""
    category: str                # 亮点/风险/异动/趋势/共性/差异
    title: str
    detail: str
    severity: int = 3            # 1..5，5 最重
    metric: str = ''
    evidence: Dict[str, object] = field(default_factory=dict)

    def to_dict(self) -> Dict:
        return dict(category=self.category, title=self.title, detail=self.detail,
                    severity=self.severity, metric=self.metric, evidence=self.evidence)


@dataclass
class ScoreCard:
    dims: Dict[str, float]       # 五维 0-100
    composite: float             # 综合 0-100
    rating: str                  # A+/A/B+/B/C/D
    subscores: Dict[str, float] = field(default_factory=dict)  # 子指标得分（解释用）

    def to_dict(self) -> Dict:
        return dict(dims=dict(self.dims), composite=self.composite,
                    rating=self.rating, subscores=dict(self.subscores))


@dataclass
class AnalysisResult:
    """一次分析的完整产物（导出/知识库共用）。"""
    code: str
    name: str
    period: ReportPeriod
    current: FinancialSet
    series: List[FinancialSet] = field(default_factory=list)   # 同类型历史期（新→旧）
    peers: List[PeerInfo] = field(default_factory=list)
    peer_financials: Dict[str, FinancialSet] = field(default_factory=dict)
    vertical: Dict = field(default_factory=dict)               # compare.vertical 结果
    horizontal: Dict = field(default_factory=dict)             # compare.horizontal 结果
    commons: List[Dict] = field(default_factory=list)
    diffs: List[Dict] = field(default_factory=list)
    anomalies: List[Dict] = field(default_factory=list)
    trends: Dict = field(default_factory=dict)
    scores: Optional[ScoreCard] = None
    prev_scores: Optional[Dict] = None
    red_flags: List[Dict] = field(default_factory=list)
    findings: List[Finding] = field(default_factory=list)
    summary: str = ''
    news: List[NewsItem] = field(default_factory=list)
    meta: Dict = field(default_factory=dict)
