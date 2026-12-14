# -*- coding: utf-8 -*-
"""cli.py — report-analyst 命令行入口。

子命令：
  analyze  CODE PERIOD   完整分析（可加 --formats 导出 / --kb 推送知识库）
  fetch    CODE PERIOD   只取数打印核心指标
  compare  CODE PERIOD   横向对比（--peers 手工指定同业）
  report   CODE PERIOD   分析 + 默认导出 word,pdf,ppt
  demo     [CODE PERIOD] 离线演示（sample/ 样本数据，零网络）
  periods  CODE          列出可用报告期
  batch    CODE[,CODE...] [PERIOD[,PERIOD...]]  批量分析并输出评分排行
  history  CODE          本地评分历史（跨期走势，无需知识库）
  kb add/remove/list/push/pull   知识库目标管理与读写

PERIOD 也可用 --period 指定（与位置参数等价）。

PERIOD 支持：2024A / 2024H1 / 2024Q1 / 2024Q3 / 2024年报 / 2024半年报 / 2024-12-31
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config  # noqa: E402
from export_init import FORMATS  # noqa: E402
from pipeline import AnalystPipeline, result_to_dict  # noqa: E402


def _print_json(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2, default=str))


def _fmt_paths(paths: dict) -> str:
    lines = []
    for fmt, p in paths.items():
        lines.append(f'  {fmt:8s} {p}' if not str(p).startswith('❌')
                     else f'  {fmt:8s} ❌ {p}')
    return '\n'.join(lines)


def _resolve_period(args) -> None:
    """位置 period 与 --period 等价；兼容 README 中 --period 的旧写法。"""
    pos = getattr(args, 'period', None)
    opt = getattr(args, 'period_opt', None)
    if pos and opt and pos != opt:
        raise ValueError(f'报告期重复且不一致：位置参数 {pos} 与 --period {opt}')
    period = pos or opt
    if not period and getattr(args, 'cmd', None) in ('analyze', 'compare', 'report'):
        raise ValueError('缺少报告期：例 analyze 600519 2024A 或 '
                         'analyze 600519 --period 2024A')
    args.period = period or ''


def _make_pipe(args) -> AnalystPipeline:
    sample = getattr(args, 'sample_dir', None)
    if getattr(args, 'demo_mode', False) or sample is not None:
        # demo 模式或显式指定 --sample-dir 时走样本数据（--sample-dir '' 用默认样本）
        return AnalystPipeline.demo(sample or None)
    return AnalystPipeline()


def _do_analyze(args, pipe: AnalystPipeline):
    _resolve_period(args)
    res = pipe.analyze(args.code, args.period,
                       peers_arg=getattr(args, 'peers', '') or '',
                       peer_n=getattr(args, 'peer_n', None),
                       news_limit=getattr(args, 'news_limit', config.NEWS_LIMIT))
    if getattr(args, 'json_out', False):
        out = result_to_dict(res)
        if getattr(args, 'formats', ''):
            out['exports'] = pipe.export(res, args.formats.split(','))
        _print_json(out)
        return res
    s = res.scores
    print(f'\n=== {res.name}（{res.code}）{res.period.label} 解读 ===')
    if s:
        delta = res.meta.get('score_delta')
        dtxt = ''
        if delta:
            dtxt = (f'（较上期 {delta["rating_from"]}→{delta["rating_to"]} '
                    f'{delta["composite"]:+.1f} 分）')
        print(f'综合评分：{s.composite:.1f} 分（{s.rating} 级）{dtxt}')
        print('五维：' + ' / '.join(f'{k} {v:.0f}' for k, v in s.dims.items()))
    if res.summary:
        print(f'\n总评：{res.summary}')
    top = [f for f in res.findings[:6]]
    if top:
        print('\n要点：')
        for f in top:
            print(f'  [{f.category}] {f.title} — {f.detail}')
    if res.red_flags:
        print('\n财务红旗：')
        for fl in res.red_flags:
            print(f'  {"★" * fl["severity"]} {fl["flag"]}：{fl["detail"]}')
    if res.horizontal.get('rows'):
        lead = [r for r in res.horizontal['rows'] if r['verdict'] == '领先']
        lag = [r for r in res.horizontal['rows'] if r['verdict'] == '落后']
        print(f'\n同业对标（{res.horizontal["peer_count"]} 家）：'
              f'领先 {len(lead)} 项 / 落后 {len(lag)} 项')
    fmts = getattr(args, 'formats', '') or ''
    if fmts:
        paths = pipe.export(res, [f.strip() for f in fmts.split(',') if f.strip()])
        print('\n导出：\n' + _fmt_paths(paths))
    kb = getattr(args, 'kb', '') or ''
    if kb or getattr(args, 'kb_all', False):
        r = pipe.kb_push(res, target=kb)
        if r.get('success'):
            print(f'\n知识库：写入 {len(r["ok"])} 个目标（{r["notes"]} 篇笔记）'
                  + (f'；失败 {len(r["failed"])}：{",".join(r["failed"])}'
                     if r['failed'] else ''))
        else:
            print(f'\n知识库：{r.get("error", "写入失败")}')
    return res


def cmd_analyze(args):
    _do_analyze(args, _make_pipe(args))


def cmd_fetch(args):
    from models import ReportPeriod
    from normalize import normalize_code
    pipe = _make_pipe(args)
    name, merged = pipe._fetch_merged(normalize_code(args.code))
    dates = sorted(merged, reverse=True)
    per = getattr(args, 'period_opt', None) or args.period
    if per:
        p = ReportPeriod.parse(per)
        row = merged.get(p.end_date)
        if row is None:
            print(f'{name} 缺少 {p.label}（{p.end_date}）数据')
            print('可用：' + ', '.join(dates[:8]))
            return
        keys = ('revenue', 'net_profit', 'deducted_profit', 'gross_margin',
                'roe', 'debt_ratio', 'ocf', 'eps')
        print(f'{name} {p.label}：')
        for k in keys:
            if row.get(k) is not None:
                print(f'  {k:18s} {row[k]}')
    else:
        print(f'{name} 可用报告期（{len(dates)}）：' + ', '.join(dates[:12]))


def cmd_compare(args):
    args.formats = ''
    _do_analyze(args, _make_pipe(args))


def cmd_report(args):
    args.formats = args.formats or 'word,pdf,ppt'
    _do_analyze(args, _make_pipe(args))


def cmd_demo(args):
    args.demo_mode = True
    args.code = args.code or '600519'
    args.period = args.period or '2024A'
    if not args.formats:
        args.formats = ''
    print('（离线 demo：数据来自 sample/ 样本，不访问网络）')
    _do_analyze(args, _make_pipe(args))


def cmd_periods(args):
    pipe = _make_pipe(args)
    from normalize import normalize_code
    code = normalize_code(args.code)
    name, merged = pipe._fetch_merged(code)
    from pipeline import period_of_date
    periods = []
    for d in sorted(merged, reverse=True):
        p = period_of_date(d)
        if p:
            periods.append(f'{p.label}({p.key})')
    print(f'{name}（{code}）可用报告期 {len(periods)} 个：')
    print('  ' + ' '.join(periods[:20]))


# ---------------- 批量分析 / 本地评分历史 ----------------

_DIM_ORDER = ('盈利', '成长', '偿债', '营运', '现金流')


def _split_codes(text: str) -> list:
    return [x.strip() for x in (text or '').split(',') if x.strip()]


def _batch_rows(pipe: AnalystPipeline, args) -> tuple:
    """逐个 (代码×报告期) 分析；单目标失败隔离，结果按综合分降序。"""
    codes = _split_codes(args.code)
    periods = _split_codes(getattr(args, 'period_opt', None) or args.period) or ['2024A']
    rows, errors = [], []
    for code in codes:
        for period in periods:
            try:
                res = pipe.analyze(code, period,
                                   peers_arg=getattr(args, 'peers', '') or '',
                                   peer_n=getattr(args, 'peer_n', None),
                                   news_limit=getattr(args, 'news_limit', config.NEWS_LIMIT))
                s = res.scores
                rows.append({
                    'code': res.code, 'name': res.name, 'period': res.period.key,
                    'composite': s.composite if s else None,
                    'rating': s.rating if s else '',
                    'dims': dict(s.dims) if s else {},
                    'red_flags': len(res.red_flags),
                    'summary': res.summary,
                })
            except Exception as e:
                errors.append({'code': code, 'period': period,
                               'error': f'{type(e).__name__}: {e}'})
    rows.sort(key=lambda r: (r['composite'] is not None,
                             r['composite'] if r['composite'] is not None else 0),
              reverse=True)
    return rows, errors


def _fmt_batch(rows: list, errors: list) -> str:
    header = (f"{'代码':<11} {'名称':<10} {'报告期':<8} {'综合':>6} {'评级':<4} "
              + ' '.join(f'{d:>6}' for d in _DIM_ORDER) + '  红旗')
    lines = [header, '-' * len(header)]
    for r in rows:
        dims = r['dims']
        comp = f"{r['composite']:.1f}" if r['composite'] is not None else '-'
        lines.append(
            f"{r['code']:<11} {r['name']:<10} {r['period']:<8} {comp:>6} {r['rating']:<4} "
            + ' '.join(f"{dims.get(d, 0):>6.1f}" for d in _DIM_ORDER)
            + f"  {r['red_flags']}")
    if errors:
        lines += ['', f'失败 {len(errors)} 项：']
        lines += [f"  {e['code']} {e['period']} — {e['error']}" for e in errors]
    lines.append(f'\n成功 {len(rows)} 项 / 失败 {len(errors)} 项')
    return '\n'.join(lines)


def _write_batch_csv(rows: list, path: str) -> str:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['代码', '名称', '报告期', '综合分', '评级']
                   + list(_DIM_ORDER) + ['红旗数', '总评'])
        for r in rows:
            w.writerow([r['code'], r['name'], r['period'], r['composite'], r['rating']]
                       + [r['dims'].get(d, '') for d in _DIM_ORDER]
                       + [r['red_flags'], r['summary']])
    return str(out)


def cmd_batch(args):
    rows, errors = _batch_rows(_make_pipe(args), args)
    if getattr(args, 'json_out', False):
        _print_json({'rows': rows, 'errors': errors})
    else:
        print(_fmt_batch(rows, errors))
    if getattr(args, 'csv_out', ''):
        print('汇总 CSV：' + _write_batch_csv(rows, args.csv_out))


def cmd_history(args):
    from models import ReportPeriod  # noqa: F401  校验用（解析在 store 内）
    from normalize import normalize_code
    from store import Store

    code = normalize_code(args.code)
    store = Store()
    try:
        hist = store.analysis_history(code)
    finally:
        store.close()
    if getattr(args, 'json_out', False):
        _print_json(hist)
        return
    if not hist:
        print(f'{code} 暂无本地评分历史（先运行 analyze/report 生成快照）')
        return
    print(f'{code} 本地评分历史（{len(hist)} 期，按报告期时序）：')
    prev = None
    for h in hist:
        comp = h.get('composite')
        delta = ''
        if comp is not None and prev is not None:
            delta = f'  较上期 {comp - prev:+.1f}'
        dims = ' '.join(f'{k}:{v:.0f}' for k, v in (h.get('dims') or {}).items())
        comp_s = f'{comp:5.1f}' if comp is not None else '    -'
        print(f"  {h['period']:8s} {comp_s} 分 {h.get('rating', ''):3s}{delta}  {dims}")
        if comp is not None:
            prev = comp


# ---------------- 知识库 ----------------

def cmd_kb(args):
    from kb_init import kb_sync
    if args.kb_action == 'add':
        r = kb_sync.add_target(args.name, args.type, args.path or '',
                               options={'kb_id': args.kb_id} if args.kb_id else {})
    elif args.kb_action == 'remove':
        r = kb_sync.remove_target(args.name)
    elif args.kb_action == 'list':
        targets = kb_sync.list_targets()
        if not targets:
            print('尚未登记知识库目标。例：\n'
                  '  python scripts/cli.py kb add mymd markdown D:/notes\n'
                  '  python scripts/cli.py kb add myima ima')
            return
        print(f'已登记 {len(targets)} 个目标：')
        for t in targets:
            net = '（网络）' if t['net'] else ''
            print(f'  {t["name"]:12s} {t["type"]:10s} {t["path"]}{net}')
        return
    elif args.kb_action == 'push':
        pipe = _make_pipe(args)
        res = pipe.analyze(args.code, args.period)
        r = pipe.kb_push(res, target=args.name or '')
    elif args.kb_action == 'pull':
        pipe = _make_pipe(args)
        hist = pipe.kb_pull_scores(args.code, target=args.name or '')
        if not hist:
            print('未从知识库读到评分历史（先 kb push 写几期再读回）')
            return
        print(f'{args.code} 评分历史（{len(hist)} 期）：')
        from models import ReportPeriod

        def _period_sort(h):
            try:
                return ReportPeriod.parse(h['period']).sort_key
            except ValueError:
                return (9999, 9)  # 无法解析的排最后；period key 字符串序非时序，不能用字符串排序
        for h in sorted(hist, key=_period_sort):
            dims = ' '.join(f'{k}:{v:.0f}' for k, v in h['dims'].items())
            print(f'  {h["period"]:8s} {h["composite"]:5.1f} 分 {h["rating"]:3s} {dims}')
        return
    else:
        r = {'success': False, 'error': f'未知 kb 动作 {args.kb_action}'}
    if args.kb_action in ('add', 'remove', 'push'):
        if r.get('success'):
            if args.kb_action == 'push':
                print(f'推送完成：成功 {len(r["ok"])} 目标，{r["notes"]} 篇笔记'
                      + (f'；失败 {",".join(r["failed"])}' if r['failed'] else ''))
            else:
                print('完成：' + json.dumps({k: v for k, v in r.items()
                                            if k != 'success'},
                                           ensure_ascii=False))
        else:
            print('失败：' + r.get('error', '未知错误'), file=sys.stderr)
            sys.exit(2)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog='report-analyst',
        description='上市公司定期报告解读：取数→纵横对比→量化评分→导出→知识库')
    sub = p.add_subparsers(dest='cmd', required=True)

    def add_common(sp, period_required=True):
        sp.add_argument('code', help='股票代码，如 600519 / SH600519')
        sp.add_argument('period', nargs='?', default=None,
                        help='报告期：2024A/2024H1/2024Q1/2024Q3/2024年报/2024-12-31')
        sp.add_argument('--period', dest='period_opt', default=None,
                        help='报告期（与位置参数等价，兼容旧写法）')
        sp.add_argument('--peers', default='', help='手工同业代码，逗号分隔')
        sp.add_argument('--peer-n', type=int, default=None, help='自动同业家数')
        sp.add_argument('--news-limit', type=int, default=config.NEWS_LIMIT)
        sp.add_argument('--formats', default='',
                        help='导出格式逗号分隔：' + ','.join(FORMATS))
        sp.add_argument('--kb', default='', help='分析后推送到指定知识库目标名')
        sp.add_argument('--kb-all', action='store_true', help='推送到全部已登记目标')
        sp.add_argument('--json', dest='json_out', action='store_true')
        sp.add_argument('--sample-dir', default=None, help=argparse.SUPPRESS)

    add_common(sub.add_parser('analyze', help='完整分析'))
    add_common(sub.add_parser('compare', help='横向对比同业'))
    sp = sub.add_parser('fetch', help='只取数')
    sp.add_argument('code')
    sp.add_argument('period', nargs='?', default='')
    sp.add_argument('--period', dest='period_opt', default=None,
                    help='报告期（与位置参数等价）')
    sp.add_argument('--sample-dir', default=None, help=argparse.SUPPRESS)
    sp = sub.add_parser('report', help='分析并导出（默认 word,pdf,ppt）')
    add_common(sp)
    sp = sub.add_parser('demo', help='离线演示（sample/ 样本）')
    sp.add_argument('code', nargs='?', default='600519')
    sp.add_argument('period', nargs='?', default='2024A')
    sp.add_argument('--formats', default='')
    sp.add_argument('--json', dest='json_out', action='store_true')
    sp.add_argument('--sample-dir', default=None, help=argparse.SUPPRESS)
    sp = sub.add_parser('periods', help='列出可用报告期')
    sp.add_argument('code')
    sp.add_argument('--sample-dir', default=None, help=argparse.SUPPRESS)

    sp = sub.add_parser('batch', help='批量分析多股票/多报告期，按综合分排行')
    sp.add_argument('code', help='股票代码，逗号分隔多个')
    sp.add_argument('period', nargs='?', default='',
                    help='报告期，逗号分隔多个；默认 2024A')
    sp.add_argument('--period', dest='period_opt', default=None,
                    help='报告期（与位置参数等价）')
    sp.add_argument('--peers', default='', help='手工同业代码，逗号分隔')
    sp.add_argument('--peer-n', type=int, default=None, help='自动同业家数')
    sp.add_argument('--news-limit', type=int, default=config.NEWS_LIMIT)
    sp.add_argument('--json', dest='json_out', action='store_true',
                    help='输出 JSON（含 failures）')
    sp.add_argument('--csv-out', default='', help='汇总表 CSV 输出路径（UTF-8-BOM）')
    sp.add_argument('--sample-dir', default=None, help=argparse.SUPPRESS)

    sp = sub.add_parser('history', help='本地评分历史（跨期走势，无需知识库）')
    sp.add_argument('code', help='股票代码')
    sp.add_argument('--json', dest='json_out', action='store_true')
    sp.add_argument('--sample-dir', default=None, help=argparse.SUPPRESS)

    kb = sub.add_parser('kb', help='知识库目标管理与读写')
    kb.add_argument('kb_action', choices=['add', 'remove', 'list', 'push', 'pull'])
    kb.add_argument('name', nargs='?', default='', help='目标名（add/remove/推送过滤）')
    kb.add_argument('type', nargs='?', default='markdown',
                    help='add 时类型：markdown/obsidian/sqlite/json/csv/'
                         'ima/dify/notion/yuque/siyuan/flomo')
    kb.add_argument('path', nargs='?', default='', help='本地目标路径（markdown/obsidian/json/csv/sqlite）')
    kb.add_argument('--kb-id', default='', help='ima 知识库 ID（可选）')
    kb.add_argument('--code', default='600519', help='push/pull 的股票代码')
    kb.add_argument('--period', default='2024A', help='push 的报告期')
    kb.add_argument('--sample-dir', default=None, help=argparse.SUPPRESS)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    handlers = {'analyze': cmd_analyze, 'fetch': cmd_fetch,
                'compare': cmd_compare, 'report': cmd_report,
                'demo': cmd_demo, 'periods': cmd_periods,
                'batch': cmd_batch, 'history': cmd_history, 'kb': cmd_kb}
    try:
        handlers[args.cmd](args)
    except (ValueError, RuntimeError) as e:
        print(f'错误：{e}', file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == '__main__':
    sys.exit(main())
