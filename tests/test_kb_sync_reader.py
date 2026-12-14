# -*- coding: utf-8 -*-
"""test_kb_sync_reader.py — 目标管理 / 失败隔离 / 读回与评分历史。"""
from __future__ import annotations

import json
import os

import pytest


# ---------------- 目标管理 ----------------

def test_add_and_list_targets(data_dir, tmp_path):
    from kb_init import kb_sync
    r = kb_sync.add_target('本地库', 'markdown', str(tmp_path / 'vault'))
    assert r['success'] is True
    r2 = kb_sync.add_target('远程库', 'dify', options={'dataset_id': 'd1'})
    assert r2['success'] is True
    targets = {t['name']: t for t in kb_sync.list_targets()}
    assert targets['本地库']['net'] is False
    assert targets['远程库']['net'] is True
    assert targets['远程库']['options'] == {'dataset_id': 'd1'}
    assert targets['本地库']['created']  # 日期已记录


def test_add_target_validation(data_dir, tmp_path):
    from kb_init import kb_sync
    assert kb_sync.add_target('', 'markdown')['success'] is False
    assert kb_sync.add_target('x', 'evernote')['success'] is False
    r = kb_sync.add_target('本地', 'sqlite')            # 本地类型缺 path
    assert r['success'] is False and 'path' in r['error']
    assert kb_sync.add_target('a', 'json', str(tmp_path))['success']
    dup = kb_sync.add_target('a', 'json', str(tmp_path))
    assert dup['success'] is False and '已存在' in dup['error']


def test_remove_target(data_dir, tmp_path):
    from kb_init import kb_sync
    kb_sync.add_target('t1', 'json', str(tmp_path))
    assert kb_sync.remove_target('t1')['success'] is True
    assert kb_sync.remove_target('t1')['success'] is False
    assert kb_sync.list_targets() == []


def test_state_survives_reload(data_dir, tmp_path):
    """状态文件持久化：新一次 load（模拟新进程）仍可见。"""
    from kb_init import kb_sync
    kb_sync.add_target('持久', 'json', str(tmp_path))
    st = kb_sync.load_state()
    assert [t['name'] for t in st['targets']] == ['持久']
    assert st['sync_state'] == {}


def test_state_file_corrupted_recovers(data_dir):
    from kb_init import kb_sync
    os.makedirs(kb_sync.state_dir(), exist_ok=True)
    with open(kb_sync._state_path(), 'w', encoding='utf-8') as f:
        f.write('{bad json')
    assert kb_sync.load_state()['targets'] == []


# ---------------- run_sync 失败隔离 ----------------

def test_run_sync_isolates_failures(res, tmp_path):
    from kb_init import kb_sync
    targets = [{'name': 'ok1', 'type': 'json', 'path': str(tmp_path / 'a')},
               {'name': 'bad', 'type': 'evernote'},
               {'name': 'ok2', 'type': 'csv', 'path': str(tmp_path / 'b')}]
    from kb_render import build_bundle
    bundle = build_bundle(res)
    ok, failed, details = kb_sync.run_sync(targets, bundle, {})
    assert ok == ['ok1', 'ok2'] and failed == ['bad']
    assert 'RuntimeError' in details['bad'][0] or '未知目标类型' in details['bad'][0]
    assert len(details['ok1']) == 1


def test_push_and_idempotent_state(res, tmp_path, data_dir):
    from kb_init import kb_sync
    kb_sync.add_target('md', 'markdown', str(tmp_path / 'v'))
    out = kb_sync.push(res)
    assert out['success'] is True
    assert out['ok'] == ['md'] and out['failed'] == []
    assert out['period'] == '2024A'
    assert out['notes'] == len([n for n in out['details']['md']])
    st = kb_sync.load_state()
    assert st['last_sync']
    # 第二次推送：本地适配器直接覆写，状态仍成功
    out2 = kb_sync.push(res)
    assert out2['success'] is True


def test_push_target_filter(res, tmp_path, data_dir):
    from kb_init import kb_sync
    kb_sync.add_target('a', 'json', str(tmp_path / 'a'))
    kb_sync.add_target('b', 'json', str(tmp_path / 'b'))
    out = kb_sync.push(res, target='b')
    assert out['ok'] == ['b']
    assert os.path.exists(str(tmp_path / 'b' / 'SH600519_2024A_bundle.json'))
    assert not os.path.exists(str(tmp_path / 'a' / 'SH600519_2024A_bundle.json'))
    miss = kb_sync.push(res, target='zzz')
    assert miss['success'] is False and '没有匹配的知识库目标' in miss['error']


def test_push_without_targets_fails(res, data_dir):
    from kb_init import kb_sync
    out = kb_sync.push(res)
    assert out['success'] is False and 'kb add' in out['error']


# ---------------- 读回 ----------------

def test_parse_score_history():
    from kb_init import kb_reader
    text = ('前文\n'
            '<!-- score: period=2023A composite=76.9 rating=A '
            'dims=盈利:88.2,成长:61.6,偿债:96.4 -->\n'
            '<!-- score: period=2024A composite=75.8 rating=A dims=盈利:98.8 -->\n'
            '坏行 <!-- score: period=2025A composite=xx rating=A dims=盈利:1 -->\n')
    recs = kb_reader.parse_score_history(text)
    assert [r['period'] for r in recs] == ['2023A', '2024A']
    assert recs[0]['composite'] == 76.9 and recs[0]['rating'] == 'A'
    assert recs[0]['dims']['偿债'] == 96.4
    assert recs[1]['dims'] == {'盈利': 98.8}
    assert kb_reader.parse_score_history('') == []
    assert kb_reader.parse_score_history('没有注释') == []


def test_pull_notes_markdown_and_json(res, tmp_path, data_dir):
    from kb_init import kb_sync
    vault = tmp_path / 'v'
    jdir = tmp_path / 'j'
    kb_sync.add_target('mv', 'markdown', str(vault))
    kb_sync.add_target('js', 'json', str(jdir))
    assert kb_sync.push(res)['success'] is True
    from kb_init import kb_reader
    notes = kb_reader.pull_notes('SH600519')
    assert set(notes) == {'mv', 'js'}
    md_names = list(notes['mv'])
    assert any('量化评分' in n for n in md_names)
    assert any('解读' in n for n in md_names)
    # json 读回文件名（去扩展名）
    assert any('bundle' in n for n in notes['js'])
    # 其它 code 无数据
    assert kb_reader.pull_notes('SZ999999') == {'mv': {}, 'js': {}}


def test_pull_score_history_dedup_and_order(res, tmp_path, data_dir):
    from kb_init import kb_sync
    v1, v2 = tmp_path / 'v1', tmp_path / 'v2'
    kb_sync.add_target('mv1', 'markdown', str(v1))
    kb_sync.add_target('mv2', 'markdown', str(v2))
    assert kb_sync.push(res)['success'] is True
    from kb_init import kb_reader
    hist = kb_reader.pull_score_history('SH600519')
    assert len(hist) == 1          # 同一 period 跨目标去重
    assert hist[0]['period'] == '2024A'
    assert hist[0]['composite'] == res.scores.composite


def test_pull_score_history_multi_period_order(res, tmp_path, data_dir):
    """手工放置两期评分笔记 → 历史按发现顺序返回。"""
    from kb_init import kb_reader
    from kb_init import kb_sync
    vault = tmp_path / 'v'
    kb_sync.add_target('mv', 'markdown', str(vault))
    base = vault / 'SH600519'
    base.mkdir(parents=True)
    for period, comp in (('2023A', 76.9), ('2024A', 75.8)):
        note = (f'# 量化评分 {period}\n\n'
                f'<!-- score: period={period} composite={comp} rating=A '
                f'dims=盈利:80.0,成长:60.0 -->')
        (base / f'{period}_量化评分.md').write_text(note, encoding='utf-8')
    hist = kb_reader.pull_score_history('SH600519')
    assert [h['period'] for h in hist] == ['2023A', '2024A']
    assert [h['composite'] for h in hist] == [76.9, 75.8]
    assert hist[0]['dims']['成长'] == 60.0


def test_pull_notes_ima_client(monkeypatch):
    from kb_init import kb_reader

    class FakeIma:
        def search_note(self, q):
            return [{'note_id': 'n1', 'title': 'T1'}, {'id': 'n2', 'title': 'T2'},
                    {}]                      # 无 id → 跳过

        def get_doc_content(self, nid):
            if nid == 'n1':
                return '正文一'
            raise RuntimeError('boom')   # 单条失败 → 跳过

    out = kb_reader._read_ima('SH600519', FakeIma())
    assert out == {'T1': '正文一'}
    assert kb_reader._read_ima('x', None) == {}

    class BadIma:
        def search_note(self, q):
            raise RuntimeError('search down')

    assert kb_reader._read_ima('x', BadIma()) == {}


def test_pull_notes_no_reader_targets(res, tmp_path, data_dir):
    from kb_init import kb_sync
    kb_sync.add_target('csv1', 'csv', str(tmp_path))
    from kb_init import kb_reader
    assert kb_reader.pull_notes('SH600519') == {'csv1': {}}
    assert kb_reader.pull_score_history('SH600519') == []
