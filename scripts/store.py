# -*- coding: utf-8 -*-
"""store.py — SQLite 本地缓存与状态库。

表：
  reports   财务数据缓存（code+period → FinancialSet JSON）
  news      新闻缓存（code+kind → [NewsItem] JSON）
  analysis  分析结果快照（评分历史跟踪用）
  kb_state  知识库同步映射（幂等键：target+key → hash/远端ID）
  peers     同业识别缓存
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import time
from typing import Dict, List, Optional

sys.dont_write_bytecode = True

import config

_SCHEMA = """
CREATE TABLE IF NOT EXISTS reports (
  code TEXT NOT NULL, period TEXT NOT NULL, payload TEXT NOT NULL,
  fetched_at REAL NOT NULL, PRIMARY KEY (code, period));
CREATE TABLE IF NOT EXISTS news (
  code TEXT NOT NULL, kind TEXT NOT NULL, payload TEXT NOT NULL,
  fetched_at REAL NOT NULL, PRIMARY KEY (code, kind));
CREATE TABLE IF NOT EXISTS analysis (
  code TEXT NOT NULL, period TEXT NOT NULL, payload TEXT NOT NULL,
  created_at REAL NOT NULL, PRIMARY KEY (code, period));
CREATE TABLE IF NOT EXISTS kb_state (
  target TEXT NOT NULL, key TEXT NOT NULL, hash TEXT, remote TEXT,
  updated_at REAL NOT NULL, PRIMARY KEY (target, key));
CREATE TABLE IF NOT EXISTS peers (
  code TEXT NOT NULL, industry TEXT, payload TEXT, updated_at REAL NOT NULL,
  PRIMARY KEY (code));
"""


class Store:
    def __init__(self, path: Optional[str] = None):
        if path is None:
            d = config.data_dir()
            os.makedirs(d, exist_ok=True)
            path = str(d / 'report_analyst.db')
        self.path = path
        self.conn = sqlite3.connect(path)
        self.conn.executescript(_SCHEMA)

    def close(self):
        try:
            self.conn.close()
        except Exception:
            pass

    # ---------------- 通用 ----------------
    def _get(self, table, where, args):
        row = self.conn.execute(
            f'SELECT payload, fetched_at FROM {table} WHERE {where}', args).fetchone()
        return row

    @staticmethod
    def _fresh(ts, ttl) -> bool:
        return ttl is not None and ttl >= 0 and (time.time() - ts) <= ttl

    # ---------------- 财务缓存 ----------------
    def get_report(self, code: str, period_key: str, ttl=None) -> Optional[Dict]:
        row = self._get('reports', 'code=? AND period=?', (code, period_key))
        if not row:
            return None
        if ttl is None:
            ttl = config.cache_ttl()
        if not self._fresh(row[1], ttl):
            return None
        return json.loads(row[0])

    def put_report(self, code: str, period_key: str, payload: Dict):
        self.conn.execute(
            'INSERT OR REPLACE INTO reports(code,period,payload,fetched_at) VALUES(?,?,?,?)',
            (code, period_key, json.dumps(payload, ensure_ascii=False), time.time()))
        self.conn.commit()

    def list_reports(self, code: str) -> List[str]:
        rows = self.conn.execute(
            'SELECT period FROM reports WHERE code=? ORDER BY period', (code,)).fetchall()
        return [r[0] for r in rows]

    # ---------------- 新闻缓存 ----------------
    def get_news(self, code: str, kind='news', ttl=None) -> Optional[List[Dict]]:
        row = self._get('news', 'code=? AND kind=?', (code, kind))
        if not row:
            return None
        if ttl is None:
            ttl = config.cache_ttl()
        if not self._fresh(row[1], ttl):
            return None
        return json.loads(row[0])

    def put_news(self, code: str, kind: str, payload: List[Dict]):
        self.conn.execute(
            'INSERT OR REPLACE INTO news(code,kind,payload,fetched_at) VALUES(?,?,?,?)',
            (code, kind, json.dumps(payload, ensure_ascii=False), time.time()))
        self.conn.commit()

    # ---------------- 分析快照（评分历史） ----------------
    def put_analysis(self, code: str, period_key: str, payload: Dict):
        self.conn.execute(
            'INSERT OR REPLACE INTO analysis(code,period,payload,created_at) VALUES(?,?,?,?)',
            (code, period_key, json.dumps(payload, ensure_ascii=False), time.time()))
        self.conn.commit()

    def get_analysis(self, code: str, period_key: str) -> Optional[Dict]:
        row = self.conn.execute(
            'SELECT payload FROM analysis WHERE code=? AND period=?',
            (code, period_key)).fetchone()
        return json.loads(row[0]) if row else None

    def analysis_history(self, code: str) -> List[Dict]:
        """全部评分快照，按报告期真实时序升序（旧→新）。

        与 kb pull 不同：直接读本地 analysis 表，无需登记知识库目标。
        """
        from models import ReportPeriod
        out = []
        for pk, payload, created in self.conn.execute(
                'SELECT period, payload, created_at FROM analysis WHERE code=?',
                (code,)).fetchall():
            try:
                sort_key = ReportPeriod.parse(pk).sort_key
            except ValueError:
                continue
            row = json.loads(payload)
            # 快照中 composite/rating/dims 嵌在 scores 下；展平便于历史对比
            scores = row.get('scores') or {}
            for k in ('composite', 'rating', 'dims', 'subscores'):
                if k in scores and k not in row:
                    row[k] = scores[k]
            row.update({'period': pk, 'sort_key': sort_key, 'created_at': created})
            out.append(row)
        return sorted(out, key=lambda r: r['sort_key'])

    def latest_analysis_before(self, code: str, period_key: str) -> Optional[Dict]:
        """上一报告期的评分快照。

        必须按真实时序（year + KIND_ORDER）比较：period key 字符串序是
        ASCII 序（2024A < 2024H1 < 2024Q1 < 2024Q3），与报告期时序
        （Q1 < H1 < Q3 < A）不一致，直接 SQL 字符串比较会漏掉同年早序期、
        甚至取到时序上更晚的「未来」期。
        """
        from models import ReportPeriod
        try:
            target_key = ReportPeriod.parse(period_key).sort_key
        except ValueError:
            return None
        rows = self.conn.execute(
            'SELECT period, payload FROM analysis WHERE code=?', (code,)).fetchall()
        best = None
        for pk, payload in rows:
            try:
                sk = ReportPeriod.parse(pk).sort_key
            except ValueError:
                continue
            if sk < target_key and (best is None or sk > best[0]):
                best = (sk, payload)
        return json.loads(best[1]) if best else None

    # ---------------- KB 同步状态 ----------------
    def kb_get(self, target: str, key: str) -> Optional[Dict]:
        row = self.conn.execute(
            'SELECT hash, remote, updated_at FROM kb_state WHERE target=? AND key=?',
            (target, key)).fetchone()
        return {'hash': row[0], 'remote': row[1], 'updated_at': row[2]} if row else None

    def kb_put(self, target: str, key: str, hash_: str, remote: str = ''):
        self.conn.execute(
            'INSERT OR REPLACE INTO kb_state(target,key,hash,remote,updated_at) '
            'VALUES(?,?,?,?,?)', (target, key, hash_, remote, time.time()))
        self.conn.commit()

    # ---------------- 同业缓存 ----------------
    def get_peers(self, code: str, ttl=86400 * 7) -> Optional[Dict]:
        row = self.conn.execute(
            'SELECT payload, updated_at FROM peers WHERE code=?', (code,)).fetchone()
        if not row or not self._fresh(row[1], ttl):
            return None
        return json.loads(row[0])

    def put_peers(self, code: str, industry: str, payload: Dict):
        self.conn.execute(
            'INSERT OR REPLACE INTO peers(code,industry,payload,updated_at) VALUES(?,?,?,?)',
            (code, industry, json.dumps(payload, ensure_ascii=False), time.time()))
        self.conn.commit()
