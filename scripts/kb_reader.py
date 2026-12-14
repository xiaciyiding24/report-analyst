# -*- coding: utf-8 -*-
"""kb_reader.py — 从知识库读回已写入的解读笔记，支撑跨期分析。

读回能力：
- markdown/obsidian：扫目录 {path}/{code}/*.md，读文本
- ima：search_note 检索 + get_doc_content 取正文（客户端注入，失败降级）
- dify：dataset 内 retrieve 检索（占位实现，凭据不足时降级为空）
- notion：search API 按标题检索（占位实现）
- json：直接读 {path}/{code}_{period}.json

评分历史：从评分笔记中的机器可读注释
  <!-- score: period=2024A composite=78.2 rating=A dims=盈利:85,成长:72,... -->
解析回 [{period, composite, rating, dims}]，供趋势/对比复用。
"""
from __future__ import annotations

import json
import os
import re
import sys
from typing import Any, Dict, List, Optional

sys.dont_write_bytecode = True

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import kb_sync  # noqa: E402

_SCORE_RE = re.compile(
    r'<!--\s*score:\s*period=(?P<period>[0-9A-Z]+)\s+'
    r'composite=(?P<composite>[0-9.]+)\s+'
    r'rating=(?P<rating>[A-D+]+)\s+'
    r'dims=(?P<dims>[^>]*)-->')


def parse_score_history(text: str) -> List[Dict[str, Any]]:
    """从笔记正文解析评分历史（一条笔记可含多条 score 注释）。"""
    out = []
    if not text:
        return out
    for m in _SCORE_RE.finditer(text):
        dims = {}
        for pair in (m.group('dims') or '').split(','):
            if ':' in pair:
                k, v = pair.split(':', 1)
                try:
                    dims[k.strip()] = float(v.strip())
                except ValueError:
                    continue
        try:
            composite = float(m.group('composite'))
        except ValueError:
            continue
        out.append({'period': m.group('period'), 'composite': composite,
                    'rating': m.group('rating'), 'dims': dims})
    return out


# ---------------- 各目标读回 ----------------

def _read_markdown(path: str, code: str) -> Dict[str, str]:
    """扫 {path}/{code}/*.md → {文件名去扩展名: 正文}。"""
    base = os.path.join(path or '', code)
    out: Dict[str, str] = {}
    if not os.path.isdir(base):
        return out
    for fn in sorted(os.listdir(base)):
        if not fn.endswith('.md') or fn == 'README.md':
            continue
        try:
            with open(os.path.join(base, fn), 'r', encoding='utf-8') as f:
                out[fn[:-3]] = f.read()
        except OSError:
            continue
    return out


def _read_json(path: str, code: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    if not path or not os.path.isdir(path):
        return out
    prefix = f'{code}_'
    for fn in sorted(os.listdir(path)):
        if fn.startswith(prefix) and fn.endswith('.json'):
            try:
                with open(os.path.join(path, fn), 'r', encoding='utf-8') as f:
                    out[fn[:-5]] = f.read()
            except OSError:
                continue
    return out


def _read_ima(code: str, client) -> Dict[str, str]:
    """ima：按 code 搜索笔记并取正文。client 缺方法/失败时静默降级。"""
    out: Dict[str, str] = {}
    if client is None:
        return out
    try:
        hits = client.search_note(code) or []
    except Exception:
        return out
    for h in hits[:20]:
        nid = h.get('note_id') or h.get('id')
        title = h.get('title') or str(nid)
        if not nid:
            continue
        try:
            body = client.get_doc_content(nid) or ''
        except Exception:
            continue
        if body:
            out[str(title)] = body
    return out


_READERS = {
    'markdown': _read_markdown,
    'obsidian': _read_markdown,
    'json': _read_json,
}


def pull_notes(code: str, target: str = '',
               ima_client=None) -> Dict[str, Dict[str, str]]:
    """从已登记目标读回 {目标名: {key: 正文}}。无读回能力的目标返回空 dict。"""
    targets = [t for t in kb_sync.list_targets() if not target or t['name'] == target]
    out: Dict[str, Dict[str, str]] = {}
    for t in targets:
        type_ = t['type']
        try:
            if type_ in _READERS:
                out[t['name']] = _READERS[type_](t.get('path') or '', code)
            elif type_ == 'ima':
                out[t['name']] = _read_ima(code, ima_client)
            else:
                out[t['name']] = {}  # dify/notion/yuque/siyuan/flomo/sqlite/csv 读回后续按需扩展
        except Exception:
            out[t['name']] = {}
    return out


def pull_score_history(code: str, target: str = '',
                       ima_client=None) -> List[Dict[str, Any]]:
    """聚合所有目标的评分历史，按 period 去重（先出现的优先）。"""
    notes = pull_notes(code, target=target, ima_client=ima_client)
    seen = set()
    history: List[Dict[str, Any]] = []
    for tname in sorted(notes):
        for key in sorted(notes[tname]):
            if '评分' not in key and 'score' not in key.lower():
                continue
            for rec in parse_score_history(notes[tname][key]):
                if rec['period'] in seen:
                    continue
                seen.add(rec['period'])
                history.append(rec)
    return history
