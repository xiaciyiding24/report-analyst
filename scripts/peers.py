# -*- coding: utf-8 -*-
"""peers.py — 同业公司识别：手工指定优先，自动识别走行业成分股。

自动识别链路：目标公司行业板块（东财 F10 或 datacenter 行业字段）→
板块成分股 → 按市值排序取 N 家（剔除自身）。全部失败时返回空列表并说明。
"""
from __future__ import annotations

import sys
from typing import Dict, List, Optional

sys.dont_write_bytecode = True

import config
from models import PeerInfo
from normalize import normalize_code


class PeerFinder:
    def __init__(self, f10_source, store=None):
        self.f10 = f10_source
        self.store = store

    def resolve(self, code: str, peers_arg: Optional[str] = None,
                limit: int = config.PEER_DEFAULT_N) -> List[PeerInfo]:
        """手工指定 '600000,000858' 优先；否则自动识别。"""
        code = normalize_code(code)
        if peers_arg:
            out = []
            for p in peers_arg.replace('，', ',').split(','):
                p = p.strip()
                if not p:
                    continue
                try:
                    out.append(PeerInfo(code=normalize_code(p), name=p))
                except ValueError:
                    continue
            return [p for p in out if p.code != code][:limit]
        return self._auto(code, limit)

    def _auto(self, code: str, limit: int) -> List[PeerInfo]:
        if self.store:
            cached = self.store.get_peers(code)
            if cached:
                return [PeerInfo(**p) for p in cached.get('peers', [])][:limit]
        peers = self._via_industry_analysis(code, limit)
        if peers and self.store:
            self.store.put_peers(code, '', {'peers': [p.__dict__ for p in peers]})
        return peers[:limit]

    def _via_industry_analysis(self, code: str, limit: int) -> List[PeerInfo]:
        """东财 F10「行业分析」页同行列表（免登录）→ 同业候选。"""
        url = ('https://emweb.securities.eastmoney.com/PC_HSF10/'
               f'IndustryAnalysis/PageAjax?code={code}')
        try:
            payload = self.f10.t.get_json(url)
        except Exception:
            return []
        candidates: List[PeerInfo] = []
        seen = {code}

        def walk(node):
            if isinstance(node, dict):
                c = node.get('SECURITY_CODE') or node.get('SECURITY_INNER_CODE')
                n = node.get('SECURITY_NAME_ABBR') or node.get('SECURITY_NAME')
                if c and n:
                    full = str(c)
                    if not full.startswith(('SH', 'SZ', 'BJ')):
                        try:
                            from normalize import normalize_code as _nc
                            full = _nc(full)
                        except ValueError:
                            full = ''
                    if full and full not in seen:
                        seen.add(full)
                        candidates.append(PeerInfo(code=full, name=str(n)))
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)

        walk(payload)
        return candidates[:limit]


def attach_names(peers: List[PeerInfo], names: Dict[str, str]) -> List[PeerInfo]:
    """用抓取到的公司名称回填手工指定的同业（code→name）。"""
    for p in peers:
        if p.code in names and names[p.code]:
            p.name = names[p.code]
    return peers
