# -*- coding: utf-8 -*-
"""pipeline.py — 端到端分析流水线。

AnalystPipeline.analyze(code, period_text)：
  取数（东财 F10 + 巨潮公告 + 新闻，SQLite 缓存）→ FinancialSet/衍生指标 →
  纵向/横向/共性差异/异动/趋势/五维评分/红旗 → 解读引擎 → AnalysisResult。
随后可接 charts.build_all → export.export_result → kb_sync.push / kb_reader.pull_*。

全部网络经 Transport 注入，离线测试用 FakeTransport；
demo 模式用 sample/ 目录样本数据（load_demo_transport）。
"""
from __future__ import annotations

import datetime
import json
import os
import sys
from typing import Dict, List, Optional, Tuple

sys.dont_write_bytecode = True

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config  # noqa: E402
import compare  # noqa: E402
import financials  # noqa: E402
import insights  # noqa: E402
import quantify  # noqa: E402
import trends  # noqa: E402
from http_util import FakeTransport, HttpTransport, Transport  # noqa: E402
from models import (AnalysisResult, FinancialSet, NewsItem,  # noqa: E402
                    PeerInfo, ReportPeriod)
from normalize import normalize_code  # noqa: E402
from peers import PeerFinder  # noqa: E402
from source_cninfo import CninfoSource  # noqa: E402
from source_eastmoney import EastmoneyF10, merge_statements  # noqa: E402
from source_news import NewsAggregator, sentiment_score  # noqa: E402
from store import Store  # noqa: E402

_MD_KIND = {v: k for k, v in config.KIND_END_MD.items()}
_CACHE_ALL = '__all__'


def period_of_date(date_str: str) -> Optional[ReportPeriod]:
    """REPORT_DATE '2024-12-31' → ReportPeriod(2024, 'A')；非季末日期返回 None。"""
    if not date_str or len(date_str) < 10:
        return None
    kind = _MD_KIND.get(date_str[5:10])
    if not kind:
        return None
    try:
        return ReportPeriod(int(date_str[:4]), kind)
    except (ValueError, TypeError):
        return None


def load_demo_transport(sample_dir: Optional[str] = None) -> FakeTransport:
    """从 sample/ 目录装配 FakeTransport（文件不存在时跳过对应路由）。

    约定：sample 下每个 JSON 为 {'substr': URL子串, 'payload': 任意JSON} 的列表，
    或直接 {URL子串: payload} 的映射。
    """
    t = FakeTransport()
    d = sample_dir or str(config.sample_dir())
    if not os.path.isdir(d):
        return t
    for fn in sorted(os.listdir(d)):
        if not fn.endswith('.json'):
            continue
        try:
            with open(os.path.join(d, fn), 'r', encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict) and 'substr' in data:
            t.register(str(data['substr']), data.get('payload'))
        elif isinstance(data, dict):
            for substr, payload in data.items():
                t.register(str(substr), payload)
        elif isinstance(data, list):
            for item in data:
                if isinstance(item, dict) and 'substr' in item:
                    t.register(str(item['substr']), item.get('payload'))
    return t


class AnalystPipeline:
    def __init__(self, transport: Optional[Transport] = None,
                 store: Optional[Store] = None):
        self.t = transport or HttpTransport()
        self.store = store or Store()
        self.em = EastmoneyF10(self.t)
        self.cn = CninfoSource(self.t)
        self.news_agg = NewsAggregator(self.t)

    @classmethod
    def demo(cls, sample_dir: Optional[str] = None) -> 'AnalystPipeline':
        return cls(transport=load_demo_transport(sample_dir))

    # ---------------- 取数 ----------------
    def _fetch_merged(self, code: str) -> Tuple[str, Dict[str, Dict]]:
        """{REPORT_DATE: merged} 全量（新→旧由调用方排序），带缓存。"""
        cached = self.store.get_report(code, _CACHE_ALL)
        if cached:
            return cached.get('name', '') or code, cached.get('merged', {}) or {}
        name = code
        try:
            zyzb = self.em.key_indicators(code)
            income = self.em.income(code)
            balance = self.em.balance(code)
            cashflow = self.em.cashflow(code)
        except Exception as e:
            raise RuntimeError(f'财务数据获取失败：{type(e).__name__}: {e}') from e
        dates = sorted(set(zyzb) | set(income) | set(balance) | set(cashflow),
                       reverse=True)
        merged = {d: merge_statements(zyzb.get(d) or {}, income.get(d) or {},
                                      balance.get(d) or {}, cashflow.get(d) or {})
                  for d in dates}
        # 证券简称：ZYZB 行通常带 SECURITY_NAME_ABBR
        try:
            for r in self.em._get_rows('zyzb', code)[:1]:
                nm = r.get('SECURITY_NAME_ABBR') or r.get('SECURITY_NAME')
                if nm:
                    name = str(nm)
                    break
        except Exception:
            pass
        self.store.put_report(code, _CACHE_ALL, {'name': name, 'merged': merged})
        return name, merged

    def _build_fs_map(self, code: str, name: str,
                      merged: Dict[str, Dict]) -> Dict[str, FinancialSet]:
        """两趟：先建原始 FinancialSet，再各自带同比基准算衍生指标。"""
        fs_map: Dict[str, FinancialSet] = {}
        for d, row in merged.items():
            p = period_of_date(d)
            if p is not None:
                fs_map[p.key] = financials.build_financial_set(code, name, p, row)
        for key, fs in fs_map.items():
            prev = fs_map.get(fs.period.prev_year().key)
            financials.compute_metrics(fs, prev_year=prev, avg_base=prev)
        return fs_map

    def _peer_financials(self, peers: List[PeerInfo],
                         period: ReportPeriod) -> Dict[str, FinancialSet]:
        out: Dict[str, FinancialSet] = {}
        for p in peers:
            try:
                pname, pmerged = self._fetch_merged(p.code)
                row = EastmoneyF10.pick_date(pmerged, period.end_date)
                if not row:
                    continue
                fs = financials.build_financial_set(p.code, pname or p.name,
                                                    period, row)
                prev_row = EastmoneyF10.pick_date(
                    pmerged, period.prev_year().end_date)
                prev_fs = None
                if prev_row:
                    prev_fs = financials.build_financial_set(
                        p.code, pname or p.name, period.prev_year(), prev_row)
                financials.compute_metrics(fs, prev_year=prev_fs, avg_base=prev_fs)
                out[p.code] = fs
            except Exception:
                continue  # 单同业失败不拖垮整体
        return out

    def _news(self, code: str, name: str, period: ReportPeriod,
              limit: int) -> List[NewsItem]:
        cached = self.store.get_news(code, 'all')
        if cached is not None:
            return [NewsItem(**n) for n in cached][:limit]
        items: List[NewsItem] = []
        try:
            items += self.news_agg.company_news(code, name, limit)
        except Exception:
            pass
        try:
            items += self.cn.announcements(code, period=period, kind=period.kind)
        except Exception:
            pass
        for kind, fetch in (('preview', self.em.preview), ('express', self.em.express)):
            try:
                for r in (fetch(code) or [])[:5]:
                    title = str(r.get('NOTICETITLE') or r.get('NOTICE_TITLE')
                                or r.get('title') or '')
                    if not title:
                        continue
                    items.append(NewsItem(
                        title=title,
                        source='东方财富·业绩' + ('预告' if kind == 'preview' else '快报'),
                        published=str(r.get('NOTICEDATE') or r.get('NOTICE_DATE') or '')[:10],
                        kind=kind))
            except Exception:
                continue
        for it in items:
            if not it.sentiment:
                it.sentiment = sentiment_score(f'{it.title} {it.summary}')
        self.store.put_news(code, 'all', [n.to_dict() for n in items])
        return items[:limit]

    # ---------------- 主流水线 ----------------
    def analyze(self, code: str, period_text: str,
                peers_arg: str = '', peer_n: Optional[int] = None,
                news_limit: int = config.NEWS_LIMIT) -> AnalysisResult:
        code = normalize_code(code)
        period = ReportPeriod.parse(period_text)
        name, merged = self._fetch_merged(code)
        if not merged:
            raise RuntimeError(f'{code} 没有可用的财务数据（请检查股票代码）')
        fs_map = self._build_fs_map(code, name, merged)
        current = fs_map.get(period.key)
        if current is None:
            avail = sorted(fs_map, key=lambda k: fs_map[k].period.sort_key,
                           reverse=True)[:8]
            raise RuntimeError(
                f'{name}({code}) 缺少 {period.label} 数据；'
                f'可用报告期：{", ".join(fs_map[k].period.label for k in avail) or "无"}')

        # 历史序列：同类型期（新→旧，含本期在最后由 compare 自行并集）
        same_kind = sorted((fs for fs in fs_map.values()
                            if fs.period.kind == period.kind
                            and fs.period.key != period.key),
                           key=lambda s: s.period.sort_key, reverse=True)
        series = same_kind[:config.TREND_PERIODS]
        prev_year_fs = fs_map.get(period.prev_year().key)
        prev_q_fs = fs_map.get(period.prev_quarter().key)
        vertical_series = list(series)
        if prev_q_fs is not None and prev_q_fs.period.kind != period.kind:
            vertical_series = [prev_q_fs] + vertical_series

        # 同业
        peer_n = peer_n or config.PEER_DEFAULT_N
        finder = PeerFinder(self.em, store=self.store)
        peers = finder.resolve(code, peers_arg or None, limit=peer_n)
        peer_fs = self._peer_financials(peers, period)
        peer_names = {p.code: (peer_fs[p.code].name
                               if p.code in peer_fs and peer_fs[p.code].name != p.code
                               else p.name) for p in peers}

        # 新闻/公告/预告快报
        news = self._news(code, name, period, news_limit)

        # 组装
        res = AnalysisResult(code=code, name=name, period=period,
                             current=current, series=series,
                             peers=peers, peer_financials=peer_fs, news=news)
        res.vertical = compare.vertical(current, vertical_series)
        res.horizontal = compare.horizontal(current, peer_fs, peer_names)
        res.commons, res.diffs = compare.commons_diffs(current, peer_fs)
        res.anomalies = compare.anomaly_lines(current, prev_year_fs,
                                              threshold=config.YOY_ALERT)
        res.trends = trends.build_trends(list(reversed(series)) + [current])
        res.red_flags = financials.red_flags(current, prev_year=prev_year_fs,
                                             series=series)
        res.scores = quantify.score(current, peer_fs or None)
        prev_snap = self.store.latest_analysis_before(code, period.key)
        res.prev_scores = (prev_snap or {}).get('scores')
        res.meta = {
            'generated': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'version': config.VERSION,
            'sources': '东方财富F10/巨潮资讯/东方财富搜索',
            'peer_count': len(peer_fs),
            'score_delta': quantify.score_delta(res.scores, res.prev_scores),
        }
        res.findings = insights.generate(res)
        res.summary = insights.summarize(res)
        if news:
            res.meta['news_sentiment'] = NewsAggregator.aggregate_sentiment(news)

        self.store.put_analysis(code, period.key, {
            'scores': res.scores.to_dict() if res.scores else None,
            'summary': res.summary,
            'generated': res.meta['generated'],
            'version': config.VERSION,
        })
        return res

    # ---------------- 导出 / 知识库 ----------------
    def export(self, res: AnalysisResult, formats: Optional[List[str]] = None,
               out_dir: Optional[str] = None,
               with_charts: bool = True) -> Dict[str, str]:
        charts = {}
        if with_charts:
            import charts as charts_mod
            charts = charts_mod.build_all(res)
        from export_init import export_result
        return export_result(res, charts, formats, out_dir)

    def kb_push(self, res: AnalysisResult, target: str = '') -> Dict:
        from kb_init import kb_sync
        return kb_sync.push(res, target=target)

    def kb_pull_scores(self, code: str, target: str = '') -> List[Dict]:
        import kb_ima_client as ima_client, kb_reader
        client = None
        try:
            creds = ima_client.resolve_credentials()
            if creds:
                client = ima_client.ImaClient(*creds[:2])
        except Exception:
            client = None
        return kb_reader.pull_score_history(normalize_code(code), target=target,
                                            ima_client=client)


def result_to_dict(res: AnalysisResult) -> Dict:
    """AnalysisResult → JSON 可序列化 dict（cli --json 用）。"""
    cur = res.current
    return {
        'code': res.code, 'name': res.name,
        'period': {'label': res.period.label, 'key': res.period.key,
                   'end_date': res.period.end_date},
        'metrics': {k: v for k, v in sorted(cur.metrics.items())},
        'income': dict(cur.income), 'balance': dict(cur.balance),
        'cashflow': dict(cur.cashflow),
        'scores': res.scores.to_dict() if res.scores else None,
        'prev_scores': res.prev_scores,
        'score_delta': res.meta.get('score_delta'),
        'vertical': res.vertical, 'horizontal': res.horizontal,
        'commons': res.commons, 'diffs': res.diffs,
        'anomalies': res.anomalies, 'trends': res.trends,
        'red_flags': res.red_flags,
        'findings': [f.to_dict() for f in res.findings],
        'summary': res.summary,
        'news': [n.to_dict() for n in res.news],
        'peers': [{'code': p.code, 'name': p.name} for p in res.peers],
        'meta': res.meta,
    }
