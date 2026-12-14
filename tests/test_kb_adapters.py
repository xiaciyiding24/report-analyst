# -*- coding: utf-8 -*-
"""test_kb_adapters.py — 11 类知识库写入适配器（含 ima 三态幂等 + 失败路径）。"""
from __future__ import annotations

import glob
import json
import os
import sqlite3

import pytest


@pytest.fixture()
def bundle(res):
    from kb_render import build_bundle
    b = build_bundle(res)
    b['news'] = {'key': 'news:SH600519:2024A', 'title': '舆情',
                 'md': '# 舆情\n\nok'}   # 确保 4 段齐全
    return b


# ---------------- markdown / obsidian ----------------

def test_markdown_sync_writes_four_notes(bundle, tmp_path):
    from kb_adapters import sync_markdown
    target = {'name': 'md', 'type': 'markdown', 'path': str(tmp_path)}
    out = sync_markdown(target, bundle)
    assert len(out) == 4
    assert all(o.startswith(str(tmp_path / 'SH600519')) for o in out)
    names = {os.path.basename(p) for p in out}
    assert any(n.startswith('2024A_') and n.endswith('解读.md') for n in names)


def test_obsidian_frontmatter_and_moc(bundle, tmp_path):
    from kb_adapters import sync_markdown
    target = {'name': 'ob', 'type': 'obsidian', 'path': str(tmp_path)}
    out = sync_markdown(target, bundle, wikilinks=True)
    first = out[0]
    with open(first, encoding='utf-8') as f:
        text = f.read()
    assert text.startswith('---\ncode: SH600519\n')
    assert 'tags: [定期报告, 财报解读]' in text
    assert 'links: []' in text          # 空值键必须为 []，不能是空串
    moc = os.path.join(str(tmp_path), 'SH600519', 'README.md')
    with open(moc, encoding='utf-8') as f:
        moc_text = f.read()
    assert '定期报告索引' in moc_text
    for p in out:
        wikilink = '[[' + os.path.basename(p)[:-3] + ']]'
        assert wikilink in moc_text


def test_safe_name_replaces_illegal_chars():
    from kb_adapters import _safe_name
    assert _safe_name('a/b\\c:d*e?f"g<h>i|j') == 'a_b_c_d_e_f_g_h_i_j'


# ---------------- sqlite / json / csv ----------------

def test_sqlite_sync(bundle, tmp_path):
    from kb_adapters import sync_sqlite
    db = str(tmp_path / 'kb.db')
    out = sync_sqlite({'name': 's', 'type': 'sqlite', 'path': db}, bundle)
    assert out == [db]
    conn = sqlite3.connect(db)
    metrics = conn.execute('SELECT COUNT(*) FROM report_metrics').fetchone()[0]
    scores = conn.execute('SELECT COUNT(*) FROM report_scores').fetchone()[0]
    assert metrics == len(bundle['payload']['metrics'])
    assert scores == len(bundle['payload']['scores']['dims'])
    row = conn.execute('SELECT composite, rating FROM report_scores LIMIT 1').fetchone()
    assert row[0] == bundle['payload']['scores']['composite']
    conn.close()
    # 幂等重写不膨胀
    sync_sqlite({'name': 's', 'type': 'sqlite', 'path': db}, bundle)
    conn = sqlite3.connect(db)
    assert conn.execute('SELECT COUNT(*) FROM report_metrics').fetchone()[0] == metrics
    conn.close()


def test_json_sync(bundle, tmp_path):
    from kb_adapters import sync_json
    out = sync_json({'name': 'j', 'type': 'json', 'path': str(tmp_path)}, bundle)
    assert len(out) == 1 and out[0].endswith('SH600519_2024A_bundle.json')
    with open(out[0], encoding='utf-8') as f:
        data = json.load(f)
    assert data['meta']['code'] == 'SH600519'
    assert data['payload']['period_key'] == '2024A'


def test_csv_sync_utf8sig(bundle, tmp_path):
    from kb_adapters import sync_csv
    out = sync_csv({'name': 'c', 'type': 'csv', 'path': str(tmp_path)}, bundle)
    assert out[0].endswith('SH600519_2024A_metrics.csv')
    with open(out[0], encoding='utf-8-sig') as f:
        lines = f.read().strip().splitlines()
    assert lines[0] == 'code,name,period,metric,label,value'
    assert len(lines) == 1 + len(bundle['payload']['metrics'])


# ---------------- 联网适配器（monkeypatch kb_http） ----------------

@pytest.fixture()
def http_log(monkeypatch):
    calls = []

    def fake_post(url, payload, headers=None, timeout=None):
        calls.append(('POST', url, payload))
        return 200, {'document': {'id': 'doc-1'}, 'id': 'page-1',
                     'data': {'slug': 'sl', 'note_id': 'n1'}, 'code': 0}

    def fake_put(url, payload, headers=None, timeout=None):
        calls.append(('PUT', url, payload))
        return 200, {'data': {}}

    def fake_patch(url, payload, headers=None, timeout=None):
        calls.append(('PATCH', url, payload))
        return 200, {}

    import kb_http
    monkeypatch.setattr(kb_http, 'post_json', fake_post)
    monkeypatch.setattr(kb_http, 'put_json', fake_put)
    monkeypatch.setattr(kb_http, 'patch_json', fake_patch)
    return calls


def test_dify_create_update_unchanged(bundle, monkeypatch, http_log):
    from kb_init import kb_adapters
    monkeypatch.setenv('DIFY_API_KEY', 'k')
    target = {'name': 'df', 'type': 'dify',
              'options': {'dataset_id': 'ds1', 'api_key': 'k'}}
    sm = {}
    out1 = kb_adapters.sync_dify(target, bundle, sm)
    assert all(a.startswith('created:') for a in out1) and len(out1) == 4
    create_urls = [c[1] for c in http_log if 'create-by-text' in c[1]]
    assert len(create_urls) == 4 and '/datasets/ds1/' in create_urls[0]
    # 同内容 → unchanged，不再发请求
    n_calls = len(http_log)
    out2 = kb_adapters.sync_dify(target, bundle, sm)
    assert all(a.startswith('unchanged:') for a in out2)
    assert len(http_log) == n_calls
    # 内容变化 → update-by-text
    bundle['report']['md'] += '\n\n更新内容'
    out3 = kb_adapters.sync_dify(target, bundle, sm)
    assert out3[0].startswith('updated:')
    assert any('update-by-text' in c[1] for c in http_log)


def test_dify_missing_credentials_raises(bundle, monkeypatch):
    from kb_init import kb_adapters
    monkeypatch.delenv('DIFY_API_KEY', raising=False)
    with pytest.raises(RuntimeError, match='DIFY_API_KEY'):
        kb_adapters.sync_dify({'name': 'x', 'type': 'dify', 'options': {}},
                              bundle, {})


def test_notion_create_and_update(bundle, monkeypatch, http_log):
    from kb_init import kb_adapters
    monkeypatch.setenv('NOTION_TOKEN', 'tok')
    target = {'name': 'no', 'type': 'notion',
              'options': {'database_id': 'db1', 'token': 'tok'}}
    sm = {}
    out1 = kb_adapters.sync_notion(target, bundle, sm)
    assert all(a.startswith('created:') for a in out1)
    pages = sm['no']['pages']
    assert len(pages) == 4 and all(r['page_id'] == 'page-1' for r in pages.values())
    bundle['scores']['md'] += 'x'
    out2 = kb_adapters.sync_notion(target, bundle, sm)
    assert out2[-1].startswith('updated:')
    assert any(c[0] == 'PATCH' for c in http_log)


def test_notion_missing_options_raises(bundle, monkeypatch):
    from kb_init import kb_adapters
    monkeypatch.delenv('NOTION_TOKEN', raising=False)
    with pytest.raises(RuntimeError, match='database_id'):
        kb_adapters.sync_notion({'name': 'x', 'type': 'notion', 'options': {}},
                                bundle, {})


def test_yuque_create_update(bundle, monkeypatch, http_log):
    from kb_init import kb_adapters
    monkeypatch.setenv('YUQUE_TOKEN', 'yt')
    target = {'name': 'yq', 'type': 'yuque',
              'options': {'repo': 'me/repo', 'token': 'yt'}}
    sm = {}
    out1 = kb_adapters.sync_yuque(target, bundle, sm)
    assert all(a.startswith('created:') for a in out1)
    assert any('/repos/me%2Frepo/docs' in c[1] for c in http_log)
    bundle['report']['md'] += 'v2'
    out2 = kb_adapters.sync_yuque(target, bundle, sm)
    assert out2[0].startswith('updated:')


def test_siyuan_create_update_and_error(bundle, monkeypatch, http_log):
    from kb_init import kb_adapters
    target = {'name': 'sy', 'type': 'siyuan',
              'options': {'notebook': '20240101', 'endpoint': 'http://127.0.0.1:6806'}}
    sm = {}
    out1 = kb_adapters.sync_siyuan(target, bundle, sm)
    assert all(a.startswith('created:') for a in out1)
    assert any('createDocWithMd' in c[1] for c in http_log)
    bundle['report']['md'] += 'v2'
    out2 = kb_adapters.sync_siyuan(target, bundle, sm)
    assert out2[0].startswith('updated:')
    assert any('updateBlock' in c[1] for c in http_log)
    # 思源业务码非 0 → RuntimeError
    import kb_http
    monkeypatch.setattr(kb_http, 'post_json',
                        lambda *a, **k: (200, {'code': -1, 'msg': 'msg'}))
    sm2 = {}
    with pytest.raises(RuntimeError, match='思源'):
        kb_adapters.sync_siyuan(target, bundle, sm2)


def test_flomo_send_unchanged_and_error(bundle, monkeypatch, http_log):
    from kb_init import kb_adapters
    import kb_http
    monkeypatch.setenv('FLOMO_WEBHOOK', 'https://flomo.example/hook')
    target = {'name': 'fl', 'type': 'flomo',
              'options': {'webhook': 'https://flomo.example/hook'}}
    sm = {}
    out1 = kb_adapters.sync_flomo(target, bundle, sm)
    assert out1 == ['sent: ' + bundle['report']['title']]
    payload = http_log[0][2]
    assert payload['content'].startswith('#定期报告')
    out2 = kb_adapters.sync_flomo(target, bundle, sm)
    assert out2 == ['unchanged: ' + bundle['report']['title']]
    # 业务失败
    monkeypatch.setattr(kb_http, 'post_json',
                        lambda *a, **k: (200, {'code': -1, 'message': 'bad'}))
    with pytest.raises(RuntimeError, match='flomo'):
        kb_adapters.sync_flomo(target, bundle, {'memos': {}})


def test_flomo_truncates_long_content(bundle, monkeypatch, http_log):
    from kb_init import kb_adapters
    bundle['report']['md'] = 'x' * 9000
    kb_adapters.sync_flomo({'name': 'fl', 'type': 'flomo',
                            'options': {'webhook': 'https://x/h'}},
                           bundle, {'memos': {}})
    content = http_log[0][2]['content']
    assert len(content) <= 8100 and '已截断' in content


# ---------------- ima 三态幂等 ----------------

def _md5(text: str) -> str:
    import hashlib
    return hashlib.md5(text.encode('utf-8')).hexdigest()


class FakeIma:
    def __init__(self):
        self.imports = []
        self.appends = []
        self.kb_adds = []

    def write_note(self, title, md, prev=None, folder_id=None):
        h = _md5(md)
        prev = prev or {}
        if prev.get('note_id') and prev.get('hash') == h:
            return 'unchanged', prev['note_id'], h
        if prev.get('note_id'):
            self.appends.append(prev['note_id'])
            return 'updated', prev['note_id'], h
        nid = f'n{len(self.imports) + 1}'
        self.imports.append((title, md))
        return 'created', nid, h

    def add_note_to_kb(self, note_id, title, kb_id):
        self.kb_adds.append((note_id, kb_id))
        return 'm1'


def test_sync_ima_three_states_and_kb_attach(bundle):
    import kb_ima_client as ima_mod
    from kb_init import kb_adapters
    fake = FakeIma()
    target = {'name': 'ima1', 'type': 'ima',
              'options': {'kb_id': 'kb1', 'folder_id': 'f1'}}
    sm = {}

    class Patched:
        def __init__(self, *a, **k):
            pass

        write_note = fake.write_note

        def add_note_to_kb(self, note_id, title, kb_id):
            return fake.add_note_to_kb(note_id, title, kb_id)

    orig = ima_mod.ImaClient
    ima_mod.ImaClient = Patched
    try:
        out1 = kb_adapters.sync_ima(target, bundle, sm)
    finally:
        ima_mod.ImaClient = orig
    assert all(a.startswith('created:') for a in out1)
    notes = sm['ima1']['notes']
    assert len(notes) == 4 and all('media_id' in r for r in notes.values())
    assert len(fake.kb_adds) == 4   # 仅 created 时挂库


def test_sync_ima_updated_and_unchanged(bundle):
    import kb_ima_client as ima_mod
    from kb_init import kb_adapters
    fake = FakeIma()

    class Patched:
        def __init__(self, *a, **k):
            pass

        write_note = fake.write_note

        def add_note_to_kb(self, note_id, title, kb_id):
            return 'm1'

    orig = ima_mod.ImaClient
    ima_mod.ImaClient = Patched
    target = {'name': 'ima2', 'type': 'ima', 'options': {}}
    sm = {}
    try:
        kb_adapters.sync_ima(target, bundle, sm)
        out2 = kb_adapters.sync_ima(target, bundle, sm)
        assert all(a.startswith('unchanged:') for a in out2)
        assert not fake.appends
        bundle['report']['md'] += '\n追加'
        out3 = kb_adapters.sync_ima(target, bundle, sm)
        assert out3[0].startswith('updated:')
        assert len(fake.appends) == 1
    finally:
        ima_mod.ImaClient = orig


def test_sync_ima_kb_attach_failure_isolated(bundle):
    """挂库失败只记 warning，不抛出，其余笔记继续。"""
    import kb_ima_client as ima_mod
    from kb_init import kb_adapters
    from kb_ima_client import ImaError

    class Patched:
        def __init__(self, *a, **k):
            self.calls = 0

        def write_note(self, title, md, prev=None, folder_id=None):
            return ('created', 'n1', _md5(md))

        def add_note_to_kb(self, note_id, title, kb_id):
            raise ImaError(-1, 'kb down')

    orig = ima_mod.ImaClient
    ima_mod.ImaClient = Patched
    target = {'name': 'ima3', 'type': 'ima', 'options': {'kb_id': 'kb1'}}
    try:
        out = kb_adapters.sync_ima(target, bundle, {})
    finally:
        ima_mod.ImaClient = orig
    assert any('挂到知识库失败' in line for line in out)


def test_write_note_real_client_three_states(monkeypatch):
    """真实 ImaClient.write_note 逻辑（stub 网络），含 unchanged/updated/created。"""
    from kb_ima_client import ImaClient
    cli = ImaClient(client_id='cid', api_key='key', pace=0)
    calls = {'import': 0, 'append': 0}
    monkeypatch.setattr(cli, 'import_doc',
                        lambda title, content, folder_id=None:
                        calls.__setitem__('import', calls['import'] + 1) or 'nid9')
    monkeypatch.setattr(cli, 'append_doc',
                        lambda nid, content:
                        calls.__setitem__('append', calls['append'] + 1) or nid)
    a1, id1, h1 = cli.write_note('T', '正文')
    assert (a1, id1) == ('created', 'nid9') and calls == {'import': 1, 'append': 0}
    a2, id2, _ = cli.write_note('T', '正文', prev={'note_id': 'nid9', 'hash': h1})
    assert (a2, id2) == ('unchanged', 'nid9')
    a3, id3, _ = cli.write_note('T', '新正文', prev={'note_id': 'nid9', 'hash': h1})
    assert (a3, id3) == ('updated', 'nid9') and calls['append'] == 1


def test_sync_target_unknown_type():
    from kb_init import kb_adapters
    with pytest.raises(RuntimeError, match='未知目标类型'):
        kb_adapters.sync_target({'name': 'x', 'type': 'evernote'}, {}, {})
