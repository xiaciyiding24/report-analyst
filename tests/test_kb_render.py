# -*- coding: utf-8 -*-
"""test_kb_render.py — AnalysisResult → 知识库 bundle（4 笔记 + 机器可读评分行）。"""
from __future__ import annotations

import pytest


def test_stock_label():
    from kb_render import stock_label
    assert stock_label('600519', '贵州茅台') == '贵州茅台（600519）'
    assert stock_label('600519', '') == '600519'


def test_render_report_note(res):
    from kb_render import render_report_note
    md = render_report_note(res)
    assert md.startswith('# 演示股份（600519） 2024年报解读')
    assert '## 核心指标' in md and '| 营业总收入 |' in md
    assert '## 摘要' in md
    if res.red_flags:
        assert '## 财务红旗' in md and '★' in md


def test_render_compare_note(res):
    from kb_render import render_compare_note
    md = render_compare_note(res)
    assert '纵横对比' in md
    assert '## 纵向（同比/环比）' in md
    assert '## 横向（同业对标）' in md
    assert '| 指标 | 本公司 | 同业中位 | 排名 | 分位 | 判定 |' in md


def test_render_scores_note_machine_readable(res):
    from kb_init import kb_reader
    from kb_render import render_scores_note
    md = render_scores_note(res)
    recs = kb_reader.parse_score_history(md)
    assert len(recs) == 1
    rec = recs[0]
    assert rec['period'] == '2024A'
    assert rec['composite'] == pytest.approx(res.scores.composite)
    assert rec['rating'] == res.scores.rating
    assert rec['dims']['盈利'] == pytest.approx(res.scores.dims['盈利'])


def test_render_news_note(res):
    from kb_render import render_news_note
    if not res.news:
        pytest.skip('演示数据无新闻')
    md = render_news_note(res)
    assert '期间舆情' in md
    assert '平均情感' in md or '共' in md


def test_build_bundle_sections_and_order(res):
    from kb_render import build_bundle, doc_items
    bundle = build_bundle(res)
    assert set(bundle) >= {'meta', 'report', 'compare', 'scores', 'payload'}
    meta = bundle['meta']
    assert meta['code'] == 'SH600519' and meta['period_key'] == '2024A'
    items = doc_items(bundle)
    kinds = [k.split(':')[0] for k, _t, _md in items]
    assert kinds == [k for k in ('report', 'compare', 'news', 'scores')
                     if k in bundle]
    for key, title, md in items:
        assert key.startswith(f'{key.split(":")[0]}:SH600519:')
        assert title and md.strip()
    # payload：JSON 安全 + 数值指标
    payload = bundle['payload']
    assert payload['scores']['composite'] == pytest.approx(res.scores.composite)
    assert all(isinstance(v, (int, float)) for v in payload['metrics'].values())
    assert payload['red_flags'] == res.red_flags


def test_bundle_roundtrip_via_json(res):
    import json
    from kb_render import build_bundle
    text = json.dumps(build_bundle(res), ensure_ascii=False, default=str)
    assert '演示股份' in text


def test_doc_items_skips_missing_sections():
    from kb_render import doc_items
    bundle = {'report': {'key': 'report:C:2024A', 'title': 't', 'md': 'm'},
              'scores': {'key': 'scores:C:2024A', 'title': 't2', 'md': 'm2'}}
    assert [k for k, _t, _md in doc_items(bundle)] == ['report:C:2024A',
                                                       'scores:C:2024A']
