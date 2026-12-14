# -*- coding: utf-8 -*-
"""test_pipeline.py — 端到端流水线（离线 demo 数据）：缓存/对比/评分/导出/KB。"""
from __future__ import annotations

import json
import os

import pytest

from pipeline import (AnalystPipeline, load_demo_transport, period_of_date,
                      result_to_dict)


# ---------------- period_of_date / load_demo_transport ----------------

@pytest.mark.parametrize('date,key', [
    ('2024-12-31', '2024A'), ('2024-06-30', '2024H1'),
    ('2024-03-31', '2024Q1'), ('2024-09-30', '2024Q3'),
    ('', None), ('2024-13-01', None), ('2024-05-15', None), ('abc', None),
])
def test_period_of_date(date, key):
    p = period_of_date(date)
    assert (p.key if p else None) == key


def test_load_demo_transport_routes(fake_transport):
    assert fake_transport.requests is not None
    # 样本路由可命中（东财 ZYZB）
    obj = fake_transport.get_json(
        'https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis/'
        'ZYZBAjaxNew?type=0&code=SH600519')
    assert obj['code'] == 0 and obj['data']


def test_load_demo_transport_missing_dir(tmp_path):
    t = load_demo_transport(str(tmp_path / 'nope'))
    assert t is not None   # 空路由 transport


# ---------------- AnalystPipeline.analyze ----------------

def test_analyze_full_result(pipe):
    res = pipe.analyze('600519', '2024A')
    assert res.code == 'SH600519'
    assert res.name == '演示股份'
    assert res.period.key == '2024A'
    assert res.current.get('revenue') == 158e8
    # 纵向：2023A（145 亿）为上年同期
    rev_row = next(r for r in res.vertical['rows'] if r['metric'] == 'revenue')
    assert rev_row['prev_year'] == 145e8
    assert rev_row['yoy'] == pytest.approx(158 / 145 - 1)
    # 横向：3 家同业，且数据互不串台
    assert res.horizontal['peer_count'] == 3
    roe_row = next(r for r in res.horizontal['rows'] if r['metric'] == 'roe')
    assert roe_row['peers']['SZ000858'] == pytest.approx(0.18)
    assert roe_row['peers']['SZ000568'] == pytest.approx(0.20)
    assert roe_row['target'] != roe_row['peers']['SZ000858']
    # 评分与解读
    assert res.scores.composite > 60
    assert res.findings and res.summary
    assert set(res.trends) >= {'revenue', 'net_profit', 'revenue_cagr'}
    assert isinstance(res.red_flags, list)
    # 样本含管理费用异动 + 舆情聚合
    assert any(a['metric'] == 'manage_expense' for a in res.anomalies)
    assert (res.meta.get('news_sentiment') or {}).get('total', 0) >= 1


def test_analyze_unknown_period_lists_available(pipe):
    with pytest.raises(RuntimeError, match='缺少 1999年报'):
        pipe.analyze('600519', '1999A')


def test_analyze_no_data_raises(store):
    """空路由 transport → 财务数据获取失败 → RuntimeError。"""
    from http_util import FakeTransport
    pipe = AnalystPipeline(transport=FakeTransport(), store=store)
    with pytest.raises(RuntimeError, match='财务数据获取失败'):
        pipe.analyze('600519', '2024A')


def test_analyze_semiannual_period(pipe):
    res = pipe.analyze('600519', '2024H1')
    assert res.period.kind == 'H1'
    assert res.series  # 历史半年报序列存在
    assert all(s.period.kind == 'H1' for s in res.series)


def test_score_delta_from_previous_snapshot(pipe, store):
    r23 = pipe.analyze('600519', '2023A')
    r24 = pipe.analyze('600519', '2024A')
    assert r23.prev_scores is None
    delta = r24.meta['score_delta']
    assert delta is not None
    assert delta['rating_from'] == r23.scores.rating
    assert delta['rating_to'] == r24.scores.rating
    assert delta['composite'] == pytest.approx(
        round(r24.scores.composite - r23.scores.composite, 1))
    assert store.get_analysis('SH600519', '2024A')


def test_cache_hit_avoids_second_fetch(pipe, store, fake_transport):
    pipe.analyze('600519', '2024A')
    n_before = len(fake_transport.requests)
    pipe.analyze('600519', '2024A')
    # 财务走缓存；新闻/同业也有缓存，第二次几乎无新请求
    assert len(fake_transport.requests) <= n_before + 2
    assert store.get_report('SH600519', '__all__')


def test_manual_peers_override(pipe):
    res = pipe.analyze('600519', '2024A', peers_arg='000858,600809')
    assert res.horizontal['peer_count'] == 2


def test_peer_failure_isolated(pipe, monkeypatch):
    """单家同业取数失败只跳过该家，不拖垮整体分析。"""
    orig = type(pipe)._fetch_merged

    def flaky(self, code):
        if code == 'SZ000858':
            raise RuntimeError('peer down')
        return orig(self, code)

    monkeypatch.setattr(type(pipe), '_fetch_merged', flaky)
    res = pipe.analyze('600519', '2024A')
    assert 'SZ000858' not in res.peer_financials
    assert res.horizontal['peer_count'] == 2


# ---------------- 缓存行为 ----------------

def test_store_cache_roundtrip(pipe, store):
    pipe.analyze('600519', '2024A')
    cached = store.get_report('SH600519', '__all__')
    assert cached and cached['name'] == '演示股份'
    assert '2024-12-31' in cached['merged']
    # 过期后重取
    assert store.get_report('SH600519', '__all__', ttl=-1) is None


def test_news_cached(pipe):
    r1 = pipe.analyze('600519', '2024A')
    n = len(r1.news)
    assert pipe.store.get_news('SH600519', 'all') is not None


# ---------------- 导出 / KB / 序列化 ----------------

def test_pipeline_export_all_formats(pipe, res, out_dir):
    paths = pipe.export(res, formats=['word', 'pdf', 'ppt', 'excel',
                                      'markdown', 'html'],
                        out_dir=str(out_dir), with_charts=False)
    assert len(paths) == 6
    assert all(os.path.exists(p) for p in paths.values())


def test_pipeline_kb_push_and_pull(pipe, res, tmp_path, data_dir, monkeypatch):
    from kb_init import kb_sync
    kb_sync.add_target('kbmd', 'markdown', str(tmp_path / 'v'))
    out = pipe.kb_push(res, target='kbmd')
    assert out['success'] is True
    # kb_pull_scores 不依赖 ima 凭证（resolve 失败降级 client=None）
    monkeypatch.delenv('IMA_CLIENT_ID', raising=False)
    monkeypatch.delenv('IMA_API_KEY', raising=False)
    hist = pipe.kb_pull_scores('600519', target='kbmd')
    assert len(hist) == 1 and hist[0]['period'] == '2024A'


def test_result_to_dict_json_safe(res):
    d = result_to_dict(res)
    text = json.dumps(d, ensure_ascii=False, default=str)
    obj = json.loads(text)
    assert obj['code'] == 'SH600519'
    assert obj['period']['key'] == '2024A'
    assert obj['scores']['composite'] == res.scores.composite
    assert len(obj['findings']) == len(res.findings)
    # 报表科目/衍生指标分桶正确
    assert obj['income']['revenue'] == 158e8
    assert 'roe' in obj['metrics']
    assert 'revenue' not in obj['metrics']


# ---------------- demo 类工厂 ----------------

def test_demo_classmethod():
    pipe = AnalystPipeline.demo()
    res = pipe.analyze('600519', '2024A')
    assert res.name == '演示股份'
