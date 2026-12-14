# -*- coding: utf-8 -*-
"""conftest.py — 全局 fixtures：FakeTransport(样本) / Store(tmp) / Pipeline / 分析结果。

红线：任何测试不触网；REPORT_ANALYST_* 目录全部指向 tmp_path。
"""
from __future__ import annotations

import os
import shutil
import sys
import time

import pytest

sys.dont_write_bytecode = True
os.environ['PYTHONDONTWRITEBYTECODE'] = '1'

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPTS = os.path.join(ROOT, 'scripts')
for p in (SCRIPTS, ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

# 会话开始时间戳：交付守卫用它区分「历史残留」与「本次会话强制产物」
os.environ['REPORT_ANALYST_SESSION_START'] = str(time.time())


def _clean_caches():
    """全仓清理 __pycache__/.pyc/.pytest_cache（二进制上传禁令）。"""
    for dirpath, dirnames, filenames in os.walk(ROOT):
        for d in list(dirnames):
            if d in ('__pycache__', '.pytest_cache'):
                shutil.rmtree(os.path.join(dirpath, d), ignore_errors=True)
                dirnames.remove(d)
        for f in filenames:
            if f.endswith(('.pyc', '.pyo')):
                try:
                    os.remove(os.path.join(dirpath, f))
                except OSError:
                    pass


_clean_caches()  # 启动清理：干掉历史残留（含 conftest 自身刚写入的 pyc）


def pytest_sessionfinish(session, exitstatus):
    _clean_caches()  # 收尾兜底：直跑场景本次运行新生成的字节码


@pytest.fixture()
def data_dir(tmp_path, monkeypatch):
    d = tmp_path / 'data'
    monkeypatch.setenv('REPORT_ANALYST_DATA_DIR', str(d))
    return d


@pytest.fixture()
def out_dir(tmp_path, monkeypatch):
    d = tmp_path / 'out'
    d.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv('REPORT_ANALYST_OUT', str(d))
    return d


@pytest.fixture()
def charts_dir(tmp_path, monkeypatch):
    d = tmp_path / 'charts'
    d.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv('REPORT_ANALYST_CHARTS_DIR', str(d))
    return d


@pytest.fixture()
def fake_transport():
    from pipeline import load_demo_transport
    return load_demo_transport()


@pytest.fixture()
def store(tmp_path):
    from store import Store
    s = Store(str(tmp_path / 'test.db'))
    yield s
    s.close()


@pytest.fixture()
def pipe(fake_transport, store):
    from pipeline import AnalystPipeline
    return AnalystPipeline(transport=fake_transport, store=store)


@pytest.fixture()
def res(pipe):
    """演示股份 2024A 完整分析结果（离线）。"""
    return pipe.analyze('600519', '2024A')


def make_fs(code='SH600519', name='测试股份', year=2024, kind='A',
            income=None, balance=None, cashflow=None, metrics=None):
    """手工构造 FinancialSet 的快捷工厂。"""
    from models import FinancialSet, ReportPeriod
    return FinancialSet(code=code, name=name, period=ReportPeriod(year, kind),
                        income=dict(income or {}), balance=dict(balance or {}),
                        cashflow=dict(cashflow or {}), metrics=dict(metrics or {}))
