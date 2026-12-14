# -*- coding: utf-8 -*-
"""html.py — 文档 IR → 自包含 HTML（图表 base64 内嵌，单文件可分发）。"""
from __future__ import annotations

import base64
import html as _h
import os
import sys

sys.dont_write_bytecode = True


def _img64(path: str) -> str:
    try:
        with open(path, 'rb') as f:
            return 'data:image/png;base64,' + base64.b64encode(f.read()).decode('ascii')
    except OSError:
        return ''


def to_html(doc: dict) -> str:
    e = _h.escape
    parts = ['<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
             f'<title>{e(doc["title"])}</title>',
             '<style>body{font-family:"Microsoft YaHei","PingFang SC",sans-serif;'
             'max-width:900px;margin:24px auto;color:#262626;line-height:1.7;padding:0 16px}'
             'h1{color:#1F4E78;border-bottom:2px solid #1F4E78;padding-bottom:6px}'
             'h2{color:#2E75B6}table{border-collapse:collapse;width:100%;margin:12px 0}'
             'th{background:#1F4E78;color:#fff;padding:8px}td{border:1px solid #ddd;'
             'padding:6px 8px}tr:nth-child(even){background:#F2F2F2}'
             'blockquote{background:#F2F7FB;border-left:4px solid #2E75B6;margin:12px 0;'
             'padding:10px 14px}img{max-width:100%}figcaption{color:#808080;'
             'text-align:center;font-size:13px}</style></head><body>']
    parts.append(f'<h1>{e(doc["title"])}</h1><p style="color:#595959">{e(doc.get("subtitle",""))}</p>')
    for blk in doc.get('blocks', []):
        t = blk['type']
        if t == 'h1':
            parts.append(f'<h2>{e(blk["text"])}</h2>')
        elif t == 'h2':
            parts.append(f'<h3>{e(blk["text"])}</h3>')
        elif t == 'p':
            parts.append(f'<p>{e(blk["text"])}</p>')
        elif t == 'quote':
            parts.append(f'<blockquote>{e(blk["text"])}</blockquote>')
        elif t == 'bullets':
            parts.append('<ul>' + ''.join(f'<li>{e(i)}</li>' for i in blk['items']) + '</ul>')
        elif t == 'kv':
            rows = ''.join(f'<tr><th>{e(k)}</th><td>{e(str(v))}</td></tr>' for k, v in blk['pairs'])
            parts.append(f'<table>{rows}</table>')
        elif t == 'table':
            head = ''.join(f'<th>{e(h)}</th>' for h in blk['headers'])
            rows = ''.join('<tr>' + ''.join(f'<td>{e(str(c))}</td>' for c in r) + '</tr>'
                           for r in blk['rows'])
            parts.append(f'<table><tr>{head}</tr>{rows}</table>')
        elif t == 'image':
            src = _img64(blk.get('path', ''))
            if src:
                parts.append(f'<figure><img src="{src}"><figcaption>{e(blk.get("caption",""))}</figcaption></figure>')
        elif t == 'pagebreak':
            parts.append('<hr>')
    parts.append('</body></html>')
    return '\n'.join(parts)


def render(doc: dict, path: str) -> str:
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(to_html(doc))
    return path
