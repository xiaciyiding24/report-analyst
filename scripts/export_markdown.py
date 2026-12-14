# -*- coding: utf-8 -*-
"""markdown.py — 文档 IR → Markdown（知识库同步也复用此渲染）。"""
from __future__ import annotations

import os
import sys

sys.dont_write_bytecode = True


def to_markdown(doc: dict) -> str:
    lines = [f"# {doc['title']}", '', f"> {doc.get('subtitle', '')}", '']
    for blk in doc.get('blocks', []):
        t = blk['type']
        if t == 'h1':
            lines += ['', f"## {blk['text']}", '']
        elif t == 'h2':
            lines += ['', f"### {blk['text']}", '']
        elif t == 'p':
            lines += [blk['text'], '']
        elif t == 'quote':
            lines += [f"> {blk['text']}", '']
        elif t == 'bullets':
            lines += [f'- {i}' for i in blk['items']] + ['']
        elif t == 'kv':
            pairs = blk['pairs']
            lines.append('| 指标 | 数值 |')
            lines.append('| ---- | ---- |')
            for k, v in pairs:
                lines.append(f'| {k} | {v} |')
            lines.append('')
        elif t == 'table':
            lines.append('| ' + ' | '.join(blk['headers']) + ' |')
            lines.append('|' + ' ---- |' * len(blk['headers']))
            for row in blk['rows']:
                lines.append('| ' + ' | '.join(str(c) for c in row) + ' |')
            lines.append('')
        elif t == 'image':
            cap = blk.get('caption', '')
            path = blk.get('path', '')
            name = os.path.basename(path)
            lines += [f'![{cap}]({name})', f'*{cap}*', '']
        elif t == 'pagebreak':
            lines += ['', '---', '']
    return '\n'.join(lines).rstrip() + '\n'


def render(doc: dict, path: str) -> str:
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(to_markdown(doc))
    return path
