# -*- coding: utf-8 -*-
"""test_v110.py — v1.1.0 回归测试与交付守卫。

回归：
  1. 评分快照按报告期真实时序取上一期（period key 字符串序非时序）；
  2. 横向对标排名/分位分母用实际参与取值的家数（同业缺值不虚高、
     目标唯一有值不误判「领先」）；
  3. 巨潮 report_pdf 不重复发起公告查询。
守卫：
  4. 字节码源头禁用（入口脚本 dont_write_bytecode + pytest 禁 cacheprovider）；
  5. 交付零残留（缓存/二进制/隐藏文件——.gitignore 等也会被上传平台拒绝）。
"""
import os
import sys

sys.dont_write_bytecode = True

from conftest import make_fs
from compare import horizontal
from models import ReportPeriod

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ---------------- 1. 评分快照时序 ----------------

class TestPrevPeriodChronology:
    def test_sort_key_is_chronological(self):
        keys = [ReportPeriod(2024, k).sort_key for k in ('Q1', 'H1', 'Q3', 'A')]
        assert keys == sorted(keys)  # Q1 < H1 < Q3 < A
        assert ReportPeriod(2023, 'A').sort_key < ReportPeriod(2024, 'Q1').sort_key

    def test_h1_prev_is_q1(self, store):
        store.put_analysis('SH600519', '2024Q1', {'scores': {'composite': 71}})
        store.put_analysis('SH600519', '2024H1', {'scores': {'composite': 72}})
        store.put_analysis('SH600519', '2024A', {'scores': {'composite': 73}})
        prev = store.latest_analysis_before('SH600519', '2024H1')
        # 字符串序 '2024Q1' > '2024H1'，旧逻辑会漏掉 Q1
        assert prev['scores']['composite'] == 71

    def test_q3_prev_not_future_annual(self, store):
        store.put_analysis('SH600519', '2024H1', {'scores': {'composite': 72}})
        store.put_analysis('SH600519', '2024A', {'scores': {'composite': 73}})
        prev = store.latest_analysis_before('SH600519', '2024Q3')
        # 字符串序 '2024A' < '2024Q3'，旧逻辑会取到时序上更晚的年报
        assert prev['scores']['composite'] == 72

    def test_annual_prev_is_q3(self, store):
        store.put_analysis('SH600519', '2024Q3', {'scores': {'composite': 74}})
        store.put_analysis('SH600519', '2024A', {'scores': {'composite': 75}})
        prev = store.latest_analysis_before('SH600519', '2024A')
        # 字符串序 '2024Q3' > '2024A'，旧逻辑会跳过 Q3
        assert prev['scores']['composite'] == 74

    def test_cross_year(self, store):
        store.put_analysis('SH600519', '2023A', {'scores': {'composite': 70}})
        prev = store.latest_analysis_before('SH600519', '2024Q1')
        assert prev['scores']['composite'] == 70

    def test_invalid_period_returns_none(self, store):
        store.put_analysis('SH600519', '2024A', {'scores': {}})
        assert store.latest_analysis_before('SH600519', 'not-a-period') is None


# ---------------- 2. 横向对标分母 ----------------

class TestHorizontalActualTotal:
    def test_only_target_has_value_not_leading(self):
        target = make_fs(metrics={'roe': 0.30})
        peers = {'A': make_fs(code='SZ000858', metrics={}),
                 'B': make_fs(code='SZ000568', metrics={})}
        row = next(r for r in horizontal(target, peers, metrics=['roe'])['rows']
                   if r['metric'] == 'roe')
        assert row['total'] == 1
        assert row['percentile'] is None
        assert row['verdict'] == '缺同业数据'  # 不能因 rank=1 误判「领先」

    def test_total_reflects_actual_participants(self):
        # 3 家同业仅 1 家有值：实际参与者 = 2
        target = make_fs(metrics={'roe': 0.30})
        peers = {'A': make_fs(code='SZ000858', metrics={'roe': 0.40}),
                 'B': make_fs(code='SZ000568', metrics={}),
                 'C': make_fs(code='SH600809', metrics={})}
        row = next(r for r in horizontal(target, peers, metrics=['roe'])['rows']
                   if r['metric'] == 'roe')
        assert row['total'] == 2
        assert row['rank'] == 2
        assert row['percentile'] == 0.0  # 2 家中第 2 名；旧逻辑按 4 家算得 66.7
        assert row['verdict'] != '领先'

    def test_full_peers_unchanged(self):
        target = make_fs(metrics={'roe': 0.30})
        peers = {'A': make_fs(code='SZ000858', metrics={'roe': 0.20}),
                 'B': make_fs(code='SZ000568', metrics={'roe': 0.18}),
                 'C': make_fs(code='SH600809', metrics={'roe': 0.12})}
        row = next(r for r in horizontal(target, peers, metrics=['roe'])['rows']
                   if r['metric'] == 'roe')
        assert row['total'] == 4 and row['rank'] == 1
        assert row['percentile'] == 100.0
        assert row['verdict'] == '领先'

    def test_percentile_never_exceeds_100(self):
        target = make_fs(metrics={'roe': 0.99, 'revenue': 999.0})
        peers = {'A': make_fs(code='SZ000858', metrics={'roe': 0.01}),
                 'B': make_fs(code='SZ000568', metrics={}),
                 'C': make_fs(code='SH600809', metrics={}),
                 'D': make_fs(code='SH603369', metrics={})}
        for row in horizontal(target, peers, metrics=['roe', 'revenue'])['rows']:
            if row['percentile'] is not None:
                assert 0.0 <= row['percentile'] <= 100.0


# ---------------- 3. 巨潮不重复查询 ----------------

class TestCninfoSingleQuery:
    def test_report_pdf_queries_once(self):
        from http_util import FakeTransport
        from source_cninfo import CninfoSource
        from models import ReportPeriod as RP
        t = FakeTransport()
        t.register('hisAnnouncement', {'announcements': [
            {'announcementTitle': '财务报表审计报告',   # 不含年份 → 走 fallback
             'announcementId': 'id1', 'adjunctUrl': 'final/pdf1',
             'announcementTime': 1700000000000}]})
        src = CninfoSource(t)
        item = src.report_pdf('SH600519', RP(2024, 'A'))
        assert item is not None and item.pdf_url.endswith('final/pdf1')
        queries = [u for m, u, _ in t.requests if 'hisAnnouncement' in u]
        assert len(queries) == 1  # 旧实现未命中标题时会重复查一轮


# ---------------- 4. 字节码源头禁用守卫 ----------------

class TestBytecodeGuard:
    ENTRY_SCRIPTS = ('scripts/cli.py', 'runtests.py', 'clean_pyc.py',
                     'tests/conftest.py')

    def test_entry_scripts_disable_bytecode(self):
        for rel in self.ENTRY_SCRIPTS:
            text = open(os.path.join(ROOT, rel), encoding='utf-8').read()
            assert 'sys.dont_write_bytecode = True' in text, f'{rel} 缺字节码防护'

    def test_pytest_disables_cache_provider(self):
        ini = open(os.path.join(ROOT, 'pytest.ini'), encoding='utf-8').read()
        assert '-p no:cacheprovider' in ini


# ---------------- 5. 交付零残留守卫 ----------------

class TestDeliveryGuard:
    BINARY_EXTS = {'.pyc', '.pyo', '.db', '.docx', '.xlsx', '.pptx',
                   '.pdf', '.png', '.jpg', '.jpeg', '.gif', '.zip'}
    DOC_ASSET = 'assets/cover.png'  # 仓库封面，不属于交付产物
    ALLOWED_HIDDEN = {'.gitignore'}

    @staticmethod
    def _session_start():
        return float(os.environ.get('REPORT_ANALYST_SESSION_START', 0))

    def test_no_cache_residual(self):
        offenders = []
        for dirpath, dirnames, filenames in os.walk(ROOT):
            for d in dirnames:
                if d in ('__pycache__', '.pytest_cache'):
                    offenders.append(os.path.join(dirpath, d))
            offenders += [os.path.join(dirpath, f) for f in filenames
                          if f.endswith(('.pyc', '.pyo'))]
        assert not offenders, f'缓存残留: {offenders}'

    def test_no_hidden_files(self):
        """临时隐藏文件不进交付包；仓库级 .gitignore 是唯一例外。"""
        offenders = []
        for dirpath, dirnames, filenames in os.walk(ROOT):
            dirnames[:] = [d for d in dirnames if d != '.git']
            offenders += [os.path.join(dirpath, f) for f in filenames
                          if f.startswith('.') and f not in self.ALLOWED_HIDDEN]
        assert not offenders, f'隐藏文件残留: {offenders}'

    def test_no_stale_binaries(self):
        session_start = self._session_start()
        offenders = []
        for dirpath, dirnames, filenames in os.walk(ROOT):
            dirnames[:] = [d for d in dirnames if d != '.git']
            for f in filenames:
                p = os.path.join(dirpath, f)
                ext = os.path.splitext(f)[1].lower()
                if ext not in self.BINARY_EXTS:
                    continue
                if os.path.relpath(p, ROOT).replace(os.sep, '/') == self.DOC_ASSET:
                    continue
                if os.path.getmtime(p) < session_start:
                    offenders.append(os.path.relpath(p, ROOT))
        assert not offenders, f'二进制残留: {offenders}'
