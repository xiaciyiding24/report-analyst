# -*- coding: utf-8 -*-
"""kb_adapters.py — 十一类知识库写入适配器（report-analyst）。

目标：
  markdown   通用 Markdown 目录
  obsidian   Obsidian vault（frontmatter + 双链 MOC；Logseq 可读）
  sqlite     SQLite 结构化库（payload 行）
  json       JSON 交换包
  csv        CSV 指标表
  ima        腾讯 ima（三态幂等）
  dify       Dify Dataset API（create/update-by-text）
  notion     Notion API（database 页面行）
  yuque      语雀 REST v2（slug 映射 + 原地更新）
  siyuan     思源本地 API（createDocWithMd / updateBlock）
  flomo      flomo webhook（只推摘要卡，防刷屏）

联网适配器统一：幂等（sync_maps[target][key] 存 hash/远端ID）+ 失败由
kb_sync.run_sync 隔离。
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import sys
from typing import Dict, List

sys.dont_write_bytecode = True

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import kb_http, kb_render  # noqa: E402

TARGET_TYPES = ['markdown', 'obsidian', 'sqlite', 'json', 'csv',
                'ima', 'dify', 'notion', 'yuque', 'siyuan', 'flomo']
NET_TYPES = ('ima', 'dify', 'notion', 'yuque', 'siyuan', 'flomo')


def _md5(text: str) -> str:
    return hashlib.md5(text.encode('utf-8')).hexdigest()


def _write_text(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)


def _net_state(target: Dict, sync_maps) -> Dict:
    return (sync_maps if sync_maps is not None else {}).setdefault(
        target.get('name') or '?', {})


def _safe_name(title: str) -> str:
    for ch in '\\/:*?"<>|':
        title = title.replace(ch, '_')
    return title


# ---------------- 本地适配器 ----------------

def sync_markdown(target: Dict, bundle: Dict, wikilinks=False) -> List[str]:
    meta = bundle['meta']
    base = os.path.join(target['path'], meta['code'])
    out = []
    links = []
    for key, title, md in kb_render.doc_items(bundle):
        fname = f"{meta['period_key']}_{_safe_name(title)}.md"
        path = os.path.join(base, fname)
        if wikilinks:
            # frontmatter：空值键必须给 []（空字符串会让部分解析器报错）
            md = ('---\n'
                  f"code: {meta['code']}\n"
                  f"name: {meta.get('name', '')}\n"
                  f"period: {meta['period_key']}\n"
                  f"type: {key.split(':')[0]}\n"
                  'tags: [定期报告, 财报解读]\n'
                  'links: []\n'
                  '---\n\n') + md
            links.append(f'[[{fname[:-3]}]]')
        _write_text(path, md)
        out.append(path)
    if wikilinks and links:
        moc = (f"# {meta.get('name') or meta['code']} 定期报告索引\n\n"
               + '\n'.join(f'- {l}' for l in sorted(links)) + '\n')
        _write_text(os.path.join(target['path'], meta['code'], 'README.md'), moc)
    return out


def sync_sqlite(target: Dict, bundle: Dict) -> List[str]:
    import sqlite3
    path = target['path']
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute('''CREATE TABLE IF NOT EXISTS report_metrics (
        code TEXT, period TEXT, metric TEXT, value REAL,
        generated TEXT, PRIMARY KEY (code, period, metric))''')
    conn.execute('''CREATE TABLE IF NOT EXISTS report_scores (
        code TEXT, period TEXT, dim TEXT, score REAL,
        composite REAL, rating TEXT, PRIMARY KEY (code, period, dim))''')
    p = bundle['payload']
    meta = bundle['meta']
    for k, v in (p.get('metrics') or {}).items():
        conn.execute('INSERT OR REPLACE INTO report_metrics VALUES(?,?,?,?,?)',
                     (meta['code'], meta['period_key'], k, float(v), p['generated']))
    if p.get('scores'):
        for d, v in p['scores'].get('dims', {}).items():
            conn.execute('INSERT OR REPLACE INTO report_scores VALUES(?,?,?,?,?,?)',
                         (meta['code'], meta['period_key'], d, float(v),
                          p['scores']['composite'], p['scores']['rating']))
    conn.commit()
    conn.close()
    return [path]


def sync_json(target: Dict, bundle: Dict) -> List[str]:
    meta = bundle['meta']
    path = os.path.join(target['path'],
                        f"{meta['code']}_{meta['period_key']}_bundle.json")
    _write_text(path, json.dumps(bundle, ensure_ascii=False, indent=2, default=str))
    return [path]


def sync_csv(target: Dict, bundle: Dict) -> List[str]:
    meta = bundle['meta']
    path = os.path.join(target['path'],
                        f"{meta['code']}_{meta['period_key']}_metrics.csv")
    os.makedirs(target['path'], exist_ok=True)
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['code', 'name', 'period', 'metric', 'label', 'value'])
        import config
        for k, v in (bundle['payload'].get('metrics') or {}).items():
            label = config.METRIC_META.get(k, (k,))[0]
            w.writerow([meta['code'], meta.get('name', ''), meta['period_key'],
                        k, label, v])
    return [path]


# ---------------- 联网适配器 ----------------

def sync_ima(target: Dict, bundle: Dict, sync_maps=None) -> List[str]:
    import kb_ima_client as ima_client
    opts = target.get('options') or {}
    client = ima_client.ImaClient(client_id=opts.get('client_id'),
                                  api_key=opts.get('api_key'),
                                  pace=opts.get('pace'))
    sm = _net_state(target, sync_maps).setdefault('notes', {})
    kb_id = opts.get('kb_id') or opts.get('kb')
    out = []
    for key, title, md in kb_render.doc_items(bundle):
        prev = sm.get(key) or {}
        action, note_id, h = client.write_note(title, md, prev=prev,
                                               folder_id=opts.get('folder_id'))
        sm[key] = {'note_id': note_id, 'hash': h, 'title': title}
        out.append(f'{action}: {title}')
        if kb_id and action == 'created':
            try:
                media_id = client.add_note_to_kb(note_id, title, kb_id)
                sm[key]['media_id'] = media_id
            except ima_client.ImaError as e:
                out.append(f'⚠️ 挂到知识库失败（{title}）：{e.msg}')
                break
    return out


def sync_dify(target: Dict, bundle: Dict, sync_maps=None) -> List[str]:
    api_key = (target.get('options') or {}).get('api_key') or os.environ.get('DIFY_API_KEY')
    if not api_key:
        raise RuntimeError('dify 目标需要：环境变量 DIFY_API_KEY 或 --option api_key=xxx')
    base = (os.environ.get('DIFY_BASE_URL') or
            (target.get('options') or {}).get('base') or
            'https://api.dify.ai/v1').rstrip('/')
    headers = {'Authorization': f'Bearer {api_key}'}
    opts = target.get('options') or {}
    dataset_id = opts.get('dataset_id')
    if not dataset_id and opts.get('dataset'):
        _s, obj = kb_http.get_json(f'{base}/datasets?page=1&limit=100', headers)
        for ds in (obj.get('data') or []) if isinstance(obj, dict) else []:
            if ds.get('name') == opts['dataset']:
                dataset_id = ds.get('id')
                break
    if not dataset_id:
        raise RuntimeError('dify 目标需要 --option dataset_id=xxx 或 --option dataset=数据集名')
    sm = _net_state(target, sync_maps).setdefault('docs', {})
    out = []
    for key, title, md in kb_render.doc_items(bundle):
        h = _md5(md)
        rec = sm.get(key) or {}
        if rec.get('doc_id') and rec.get('hash') == h:
            out.append(f'unchanged: {title}')
            continue
        body = {'name': title[:200], 'text': md,
                'indexing_technique': opts.get('indexing_technique', 'high_quality'),
                'process_rule': {'mode': 'automatic'}}
        if rec.get('doc_id'):
            _s, obj = kb_http.post_json(
                f'{base}/datasets/{dataset_id}/documents/{rec["doc_id"]}/update-by-text',
                body, headers, timeout=60)
            action = 'updated'
        else:
            _s, obj = kb_http.post_json(
                f'{base}/datasets/{dataset_id}/document/create-by-text',
                body, headers, timeout=60)
            action = 'created'
        doc = (obj.get('document') or {}) if isinstance(obj, dict) else {}
        doc_id = doc.get('id') or rec.get('doc_id')
        if not doc_id:
            raise RuntimeError(f'dify 写入未返回 document id（{title}）')
        sm[key] = {'doc_id': doc_id, 'hash': h, 'title': title}
        out.append(f'{action}: {title}')
    return out


def sync_notion(target: Dict, bundle: Dict, sync_maps=None) -> List[str]:
    token = (target.get('options') or {}).get('token') or os.environ.get('NOTION_TOKEN')
    db_id = (target.get('options') or {}).get('database_id')
    if not token or not db_id:
        raise RuntimeError('notion 目标需要：NOTION_TOKEN + --option database_id=xxx')
    headers = {'Authorization': f'Bearer {token}', 'Notion-Version': '2022-06-28'}
    sm = _net_state(target, sync_maps).setdefault('pages', {})
    out = []
    for key, title, md in kb_render.doc_items(bundle):
        h = _md5(md)
        rec = sm.get(key) or {}
        if rec.get('page_id') and rec.get('hash') == h:
            out.append(f'unchanged: {title}')
            continue
        props = {'标题': {'title': [{'text': {'content': title[:1900]}}]},
                 '摘要': {'rich_text': [{'text': {'content': md[:1800]}}]}}
        if rec.get('page_id'):
            kb_http.patch_json(f'https://api.notion.com/v1/pages/{rec["page_id"]}',
                               {'properties': props}, headers)
            action = 'updated'
        else:
            _s, obj = kb_http.post_json('https://api.notion.com/v1/pages',
                                        {'parent': {'database_id': db_id},
                                         'properties': props}, headers)
            rec['page_id'] = (obj or {}).get('id', '') if isinstance(obj, dict) else ''
            if not rec['page_id']:
                raise RuntimeError(f'notion 写入失败（{title}）')
            action = 'created'
        sm[key] = {'page_id': rec['page_id'], 'hash': h, 'title': title}
        out.append(f'{action}: {title}')
    return out


def sync_yuque(target: Dict, bundle: Dict, sync_maps=None) -> List[str]:
    from urllib.parse import quote
    opts = target.get('options') or {}
    token = opts.get('token') or os.environ.get('YUQUE_TOKEN')
    repo = opts.get('repo')
    if not token or not repo:
        raise RuntimeError('yuque 目标需要：YUQUE_TOKEN + --option repo=用户名/知识库')
    base = 'https://www.yuque.com/api/v2'
    headers = {'X-Auth-Token': token}
    sm = _net_state(target, sync_maps).setdefault('docs', {})
    out = []
    for key, title, md in kb_render.doc_items(bundle):
        rec = sm.get(key) or {}
        h = _md5(md)
        if rec.get('slug') and rec.get('hash') == h:
            out.append(f'unchanged: {title}')
            continue
        if rec.get('slug'):
            kb_http.put_json(f'{base}/repos/{quote(repo, safe="")}/docs/{rec["slug"]}',
                             {'title': title, 'body': md, 'private': True}, headers)
            action = 'updated'
        else:
            slug = 'reportanalyst-' + _md5(key)[:10]
            _s, obj = kb_http.post_json(
                f'{base}/repos/{quote(repo, safe="")}/docs',
                {'title': title, 'slug': slug, 'format': 'markdown', 'body': md,
                 'private': True}, headers)
            rec['slug'] = (obj.get('data') or {}).get('slug') or slug \
                if isinstance(obj, dict) else slug
            action = 'created'
        sm[key] = {'slug': rec['slug'], 'hash': h, 'title': title}
        out.append(f'{action}: {title}')
    return out


def sync_siyuan(target: Dict, bundle: Dict, sync_maps=None) -> List[str]:
    opts = target.get('options') or {}
    endpoint = (opts.get('endpoint') or os.environ.get('SIYUAN_ENDPOINT')
                or 'http://127.0.0.1:6806').rstrip('/')
    notebook = opts.get('notebook')
    if not notebook:
        raise RuntimeError('siyuan 目标需要 --option notebook=笔记本ID')
    headers = {}
    token = opts.get('token') or os.environ.get('SIYUAN_TOKEN')
    if token:
        headers['Authorization'] = f'Token {token}'

    def post(path, body):
        _s, obj = kb_http.post_json(endpoint + path, body, headers, timeout=15)
        if not isinstance(obj, dict) or obj.get('code') not in (0, None):
            msg = obj.get('msg') if isinstance(obj, dict) else str(obj)[:200]
            raise RuntimeError(f'思源 {path} 失败：{msg}')
        return obj.get('data')

    sm = _net_state(target, sync_maps).setdefault('docs', {})
    meta = bundle['meta']
    out = []
    for key, title, md in kb_render.doc_items(bundle):
        sub = {'report': '解读', 'compare': '对比', 'news': '舆情',
               'scores': '评分'}[key.split(':')[0]]
        path_ = f"/定期报告/{meta.get('name') or meta['code']}/{sub}/{title}.md"
        rec = sm.get(key) or {}
        h = _md5(md)
        if rec.get('doc_id') and rec.get('hash') == h:
            out.append(f'unchanged: {title}')
            continue
        doc_id = rec.get('doc_id')
        action = 'created'
        if doc_id:
            try:
                post('/api/block/updateBlock',
                     {'id': doc_id, 'dataType': 'markdown', 'data': md})
                action = 'updated'
            except RuntimeError:
                doc_id, action = None, 'recreated'
        if not doc_id:
            doc_id = post('/api/filetree/createDocWithMd',
                          {'notebook': notebook, 'path': path_, 'markdown': md})
        sm[key] = {'doc_id': doc_id, 'hash': h, 'path': path_}
        out.append(f'{action}: {title}')
    return out


def sync_flomo(target: Dict, bundle: Dict, sync_maps=None) -> List[str]:
    opts = target.get('options') or {}
    webhook = opts.get('webhook') or os.environ.get('FLOMO_WEBHOOK')
    if not webhook:
        raise RuntimeError('flomo 目标需要：FLOMO_WEBHOOK 或 --option webhook=xxx')
    sm = _net_state(target, sync_maps).setdefault('memos', {})
    meta = bundle['meta']
    cards = []
    if 'report' in bundle:
        cards.append((bundle['report']['key'], bundle['report']['title'],
                      bundle['report']['md']))
    out = []
    for key, title, md in cards:
        h = _md5(md)
        if (sm.get(key) or {}).get('hash') == h:
            out.append(f'unchanged: {title}')
            continue
        content = '#定期报告\n\n' + md
        if len(content) > 8000:
            content = content[:8000] + '\n\n…（内容较长已截断）'
        _s, obj = kb_http.post_json(webhook, {'content': content}, timeout=15)
        code = obj.get('code') if isinstance(obj, dict) else -1
        if code != 0:
            msg = obj.get('message') if isinstance(obj, dict) else str(obj)[:200]
            raise RuntimeError(f'flomo 写入失败：{msg}')
        sm[key] = {'hash': h, 'title': title}
        out.append(f'sent: {title}')
    return out


# ---------------- 注册表 ----------------

def sync_target(target: Dict, bundle: Dict, sync_maps=None) -> List[str]:
    t = target.get('type')
    if t in ('markdown', 'obsidian'):
        return sync_markdown(target, bundle, wikilinks=(t == 'obsidian'))
    if t == 'sqlite':
        return sync_sqlite(target, bundle)
    if t == 'json':
        return sync_json(target, bundle)
    if t == 'csv':
        return sync_csv(target, bundle)
    if t == 'ima':
        return sync_ima(target, bundle, sync_maps)
    if t == 'dify':
        return sync_dify(target, bundle, sync_maps)
    if t == 'notion':
        return sync_notion(target, bundle, sync_maps)
    if t == 'yuque':
        return sync_yuque(target, bundle, sync_maps)
    if t == 'siyuan':
        return sync_siyuan(target, bundle, sync_maps)
    if t == 'flomo':
        return sync_flomo(target, bundle, sync_maps)
    raise RuntimeError(f'未知目标类型 {t}，支持：{"/".join(TARGET_TYPES)}')
