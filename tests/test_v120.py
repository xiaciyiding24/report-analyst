# -*- coding: utf-8 -*-
"""v1.2.0 回归测试：batch 批量排行、history 本地评分历史、--period 兼容、版本一致性。"""
from __future__ import annotations

import csv
import json
import os
import sys

import pytest

from cli import build_parser, main

sys.dont_write_bytecode = True

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture()
def v12_env(tmp_path, monkeypatch):
    monkeypatch.setenv('REPORT_ANALYST_DATA_DIR', str(tmp_path / 'data'))
    monkeypatch.setenv('REPORT_ANALYST_OUT', str(tmp_path / 'out'))
    return tmp_path


class TestBatch:
    def test_ranking_and_failure_isolation(self, v12_env, capsys):
        # FakeTransport 对任意代码返回样本；用非法报告期触发单目标失败
        rc = main(['batch', '600519,999999', '2024A,not-a-period', '--sample-dir', ''])
        assert rc == 0
        out = capsys.readouterr().out
        assert 'SH600519' in out
        assert '成功 2 项' in out and '失败 2 项' in out
        assert 'not-a-period' in out

    def test_json_shape(self, v12_env, capsys):
        assert main(['batch', '600519', '2024A', '--json', '--sample-dir', '']) == 0
        out = capsys.readouterr().out
        obj = json.loads(out[out.index('{'):])
        assert len(obj['rows']) == 1 and obj['errors'] == []
        row = obj['rows'][0]
        assert row['code'] == 'SH600519'
        assert row['composite'] > 0 and row['rating']
        assert set(row['dims']) == {'盈利', '成长', '偿债', '营运', '现金流'}

    def test_csv_export(self, v12_env, capsys):
        path = v12_env / 'batch.csv'
        rc = main(['batch', '600519', '2024A,2024Q3',
                   '--csv-out', str(path), '--sample-dir', ''])
        assert rc == 0
        with open(path, encoding='utf-8-sig', newline='') as f:
            rows = list(csv.reader(f))
        assert rows[0][0] == '代码' and '综合分' in rows[0]
        assert any(r[0] == 'SH600519' for r in rows[1:])
        assert len(rows) == 3  # 表头 + 2 期

    def test_parser_multiple_codes_and_periods(self):
        args = build_parser().parse_args(
            ['batch', '600519,000858', '2024A,2024Q3', '--csv-out', 'x.csv'])
        assert args.code == '600519,000858'
        assert args.period == '2024A,2024Q3'
        assert args.csv_out == 'x.csv'


class TestHistory:
    def test_local_history_chronological(self, v12_env, capsys):
        # 先由 batch 写入评分快照（Q3 在 A 之前，字符串序相反）
        main(['batch', '600519', '2024Q3,2024A', '--sample-dir', ''])
        capsys.readouterr()
        assert main(['history', '600519']) == 0
        out = capsys.readouterr().out
        assert '2024Q3' in out and '2024A' in out
        assert out.index('2024Q3') < out.index('2024A')
        assert '分' in out and '较上期' in out

    def test_history_json(self, v12_env, capsys):
        main(['batch', '600519', '2024A', '--sample-dir', ''])
        capsys.readouterr()
        assert main(['history', '600519', '--json']) == 0
        hist = json.loads(capsys.readouterr().out)
        assert len(hist) == 1
        assert hist[0]['period'] == '2024A'
        assert hist[0]['composite'] > 0

    def test_history_empty(self, v12_env, capsys):
        assert main(['history', '600519']) == 0
        assert '暂无本地评分历史' in capsys.readouterr().out


class TestPeriodOption:
    @pytest.mark.parametrize('cmd', ['analyze', 'report', 'compare'])
    def test_period_option_equivalent(self, cmd, v12_env, capsys):
        extra = ['--formats', 'markdown'] if cmd == 'report' else []
        assert main([cmd, '600519', '--period', '2024A',
                     '--sample-dir', ''] + extra) == 0
        assert '2024年报' in capsys.readouterr().out

    def test_fetch_period_option(self, v12_env, capsys):
        assert main(['fetch', '600519', '--period', '2024A',
                     '--sample-dir', '']) == 0
        assert 'revenue' in capsys.readouterr().out

    def test_missing_period_reports_error(self, v12_env, capsys):
        assert main(['analyze', '600519', '--sample-dir', '']) == 2
        assert '缺少报告期' in capsys.readouterr().err

    def test_conflicting_period_reports_error(self, v12_env, capsys):
        assert main(['analyze', '600519', '2024A', '--period', '2024Q3',
                     '--sample-dir', '']) == 2
        assert '重复且不一致' in capsys.readouterr().err


def test_version_pinned():
    import config
    assert config.VERSION == '1.2.0'
    with open(os.path.join(ROOT, 'SKILL.md'), encoding='utf-8') as f:
        assert 'version: 1.2.0' in f.read()
    with open(os.path.join(ROOT, 'README.md'), encoding='utf-8') as f:
        assert 'v1.2.0' in f.read()
