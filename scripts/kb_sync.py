# -*- coding: utf-8 -*-
"""kb_sync.py — 知识库同步引擎：目标管理 + bundle 构建 + 失败隔离。

状态文件 {REPORT_ANALYST_DATA_DIR}/kb_state.json：
  targets:    [{'name','type','path','options','created'}...]
  sync_state: {目标名: {notes/docs/pages/memos: {key: {hash,...}}}}
  last_sync:  日期
"""
from __future__ import annotations

import datetime
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
import kb_adapters, kb_render  # noqa: E402

STATE_FILE = 'kb_state.json'


def state_dir() -> str:
    return str(config.data_dir())


def _state_path() -> str:
    return os.path.join(state_dir(), STATE_FILE)


def _today() -> str:
    return datetime.date.today().isoformat()


def load_state() -> Dict[str, Any]:
    p = _state_path()
    if not os.path.exists(p):
        return {'targets': [], 'sync_state': {}, 'last_sync': ''}
    try:
        with open(p, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError
    except (json.JSONDecodeError, OSError, ValueError):
        return {'targets': [], 'sync_state': {}, 'last_sync': ''}
    data.setdefault('targets', [])
    data.setdefault('sync_state', {})
    return data


def save_state(state: Dict[str, Any]) -> None:
    os.makedirs(state_dir(), exist_ok=True)
    with open(_state_path(), 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


# ---------------- 目标管理 ----------------

def add_target(name: str, type_: str, path: str = '',
               options: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    name = str(name or '').strip()
    if not name:
        return {'success': False, 'error': '目标名称不能为空'}
    if type_ not in kb_adapters.TARGET_TYPES:
        return {'success': False,
                'error': f'未知类型 {type_}，支持：{"/".join(kb_adapters.TARGET_TYPES)}'}
    if type_ not in kb_adapters.NET_TYPES and not path:
        return {'success': False, 'error': f'{type_} 目标需要 path（目录或 sqlite 文件）'}
    st = load_state()
    if any(t['name'] == name for t in st['targets']):
        return {'success': False, 'error': f'目标 {name} 已存在（remove 后可重建）'}
    st['targets'].append({'name': name, 'type': type_, 'path': path or '',
                          'options': dict(options or {}), 'created': _today()})
    save_state(st)
    return {'success': True, 'target': st['targets'][-1], 'total': len(st['targets'])}


def remove_target(name: str) -> Dict[str, Any]:
    st = load_state()
    before = len(st['targets'])
    st['targets'] = [t for t in st['targets'] if t['name'] != name]
    st['sync_state'].pop(name, None)
    if len(st['targets']) == before:
        return {'success': False, 'error': f'未找到目标 {name}'}
    save_state(st)
    return {'success': True, 'removed': name, 'total': len(st['targets'])}


def list_targets() -> List[Dict[str, Any]]:
    return [{'name': t['name'], 'type': t['type'], 'path': t.get('path') or '',
             'options': t.get('options') or {}, 'created': t.get('created', ''),
             'net': t['type'] in kb_adapters.NET_TYPES}
            for t in load_state()['targets']]


# ---------------- 同步 ----------------

def run_sync(targets: List[Dict], bundle: Dict,
             sync_maps: Dict) -> Tuple[List[str], List[str], Dict[str, List[str]]]:
    """逐目标同步（失败隔离）。返回 (成功名, 失败名, {目标名: 写入明细})。"""
    ok, failed, details = [], [], {}
    for t in targets:
        try:
            files = kb_adapters.sync_target(t, bundle, sync_maps)
        except Exception as e:  # 失败隔离：单目标异常不拖垮其它目标
            failed.append(t['name'])
            details[t['name']] = [f'❌ {type(e).__name__}: {e}']
            continue
        ok.append(t['name'])
        details[t['name']] = [str(f) for f in files]
    return ok, failed, details


def push(res, target: str = '',
         targets_override: Optional[List[Dict]] = None) -> Dict[str, Any]:
    """AnalysisResult → bundle → 同步到知识库目标。"""
    if targets_override is None:
        st = load_state()
        targets = [t for t in st['targets'] if not target or t['name'] == target]
        if not targets:
            return {'success': False,
                    'error': ('没有匹配的知识库目标。先 cli.py kb add 登记，支持：'
                              + '/'.join(kb_adapters.TARGET_TYPES))}
    else:
        targets = [t for t in targets_override if not target or t['name'] == target]
        if not targets:
            return {'success': False, 'error': f'未找到目标 {target}'}
    bundle = kb_render.build_bundle(res)
    if not bundle:
        return {'success': False, 'error': '没有可写入的内容'}
    st = load_state()
    sync_maps = st.setdefault('sync_state', {})
    ok, failed, details = run_sync(targets, bundle, sync_maps)
    if ok:
        st['last_sync'] = _today()
    save_state(st)
    return {'success': bool(ok), 'ok': ok, 'failed': failed, 'details': details,
            'period': bundle['meta']['period_key'],
            'notes': len(kb_render.doc_items(bundle))}
