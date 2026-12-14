# -*- coding: utf-8 -*-
"""test_cli.py — 命令行入口（离线 demo 模式 + kb 子命令 + 错误码）。"""
from __future__ import annotations

import json
import os

import pytest

from cli import build_parser, main


@pytest.fixture()
def cli_env(tmp_path, monkeypatch):
    """CLI 测试环境：输出/数据目录隔离。"""
    monkeypatch.setenv('REPORT_ANALYST_OUT', str(tmp_path / 'out'))
    monkeypatch.setenv('REPORT_ANALYST_DATA_DIR', str(tmp_path / 'data'))
    return tmp_path


def test_demo_text_output(cli_env, capsys):
    rc = main(['demo'])
    assert rc == 0
    out = capsys.readouterr().out
    assert '演示股份' in out
    assert '综合评分' in out
    assert '五维：' in out
    assert '总评：' in out
    assert '要点：' in out


def test_demo_export_formats(cli_env, capsys):
    rc = main(['demo', '--formats', 'markdown,html'])
    assert rc == 0
    out = capsys.readouterr().out
    assert '导出：' in out and '.md' in out and '.html' in out
    outdir = cli_env / 'out'
    files = list(outdir.iterdir())
    assert len(files) == 2


def test_demo_json_output(cli_env, capsys):
    rc = main(['demo', '--json'])
    assert rc == 0
    out = capsys.readouterr().out
    obj = json.loads(out[out.index('{'):])   # demo 提示行之后才是 JSON
    assert obj['code'] == 'SH600519'
    assert obj['period']['key'] == '2024A'
    assert obj['scores']['rating']


def test_demo_bad_period_returns_2(cli_env, capsys):
    rc = main(['demo', '600519', 'not-a-period'])
    assert rc == 2
    assert '错误' in capsys.readouterr().err


def test_demo_unknown_period_returns_2(cli_env):
    assert main(['demo', '600519', '1999A']) == 2


def test_periods_command(cli_env, capsys):
    rc = main(['periods', '600519', '--sample-dir', ''])
    assert rc == 0
    out = capsys.readouterr().out
    assert '可用报告期' in out and '2024年报' in out


def test_kb_add_list_remove(cli_env, capsys):
    tmp = cli_env
    assert main(['kb', 'add', '我的笔记', 'markdown', str(tmp / 'v')]) == 0
    out = capsys.readouterr().out
    assert '完成' in out
    assert main(['kb', 'list']) == 0
    out = capsys.readouterr().out
    assert '我的笔记' in out and 'markdown' in out
    assert main(['kb', 'remove', '我的笔记']) == 0
    assert main(['kb', 'list']) == 0
    assert '尚未登记' in capsys.readouterr().out


def test_kb_add_invalid_type_exits_2(cli_env, capsys):
    with pytest.raises(SystemExit) as e:
        main(['kb', 'add', 'x', 'evernote'])
    assert e.value.code == 2
    assert '未知类型' in capsys.readouterr().err


def test_kb_add_duplicate_exits_2(cli_env, capsys):
    tmp = cli_env
    main(['kb', 'add', 'a', 'json', str(tmp)])
    capsys.readouterr()
    with pytest.raises(SystemExit) as e:
        main(['kb', 'add', 'a', 'json', str(tmp)])
    assert e.value.code == 2


def test_kb_push_and_pull(cli_env, capsys):
    tmp = cli_env
    assert main(['kb', 'add', 'md', 'markdown', str(tmp / 'v')]) == 0
    capsys.readouterr()
    assert main(['kb', 'push', 'md', '--code', '600519',
                 '--period', '2024A', '--sample-dir', '']) == 0
    out = capsys.readouterr().out
    assert '推送完成' in out and '4' in out
    # 读回
    assert main(['kb', 'pull', 'md', '--code', '600519', '--sample-dir', '']) == 0
    out = capsys.readouterr().out
    assert '评分历史' in out and '2024A' in out


def test_kb_pull_empty(cli_env, capsys):
    assert main(['kb', 'pull', 'md', '--code', '600519',
                 '--sample-dir', '']) == 0
    assert '未从知识库读到' in capsys.readouterr().out


def test_fetch_command(cli_env, capsys):
    rc = main(['fetch', '600519', '2024A', '--sample-dir', ''])
    assert rc == 0
    out = capsys.readouterr().out
    assert '演示股份' in out and 'revenue' in out


def test_fetch_missing_period(cli_env, capsys):
    rc = main(['fetch', '600519', '1999A', '--sample-dir', ''])
    assert rc == 0
    assert '缺少' in capsys.readouterr().out


def test_fetch_list_periods(cli_env, capsys):
    rc = main(['fetch', '600519', '--sample-dir', ''])
    assert rc == 0
    assert '可用报告期' in capsys.readouterr().out


def test_analyze_with_peers_and_formats(cli_env, capsys):
    rc = main(['analyze', '600519', '2024A', '--peers', '000858',
               '--formats', 'markdown', '--news-limit', '5',
               '--sample-dir', ''])
    assert rc == 0
    out = capsys.readouterr().out
    assert '同业对标' in out
    assert '.md' in out


def test_report_defaults_to_three_formats(cli_env, capsys):
    rc = main(['report', '600519', '2024A', '--sample-dir', ''])
    assert rc == 0
    out = capsys.readouterr().out
    for ext in ('.docx', '.pdf', '.pptx'):
        assert ext in out


def test_build_parser_kb_choices():
    p = build_parser()
    args = p.parse_args(['kb', 'push', 'x'])
    assert args.kb_action == 'push'
    assert args.code == '600519' and args.period == '2024A'


def test_cli_help_exits_clean(capsys):
    with pytest.raises(SystemExit) as e:
        main(['--help'])
    assert e.value.code == 0
    assert '上市公司定期报告解读' in capsys.readouterr().out
