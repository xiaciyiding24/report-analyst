# -*- coding: utf-8 -*-
"""test_normalize.py — 代码规范化 / 数字清洗 / 格式化。"""
import sys

import pytest

sys.dont_write_bytecode = True

import config  # noqa: E402
from normalize import (clamp, cninfo_column, em_code, fmt_days, fmt_pct,  # noqa: E402
                       fmt_times, fmt_value, fmt_yi, normalize_code,
                       parse_number, safe_div, secucode, split_code, to_yuan, yoy)


class TestNormalizeCode:
    @pytest.mark.parametrize('raw,expect', [
        ('600519', 'SH600519'), ('sh600519', 'SH600519'),
        ('600519.SH', 'SH600519'), ('600519.XSHG', 'SH600519'),
        ('600519.SS', 'SH600519'), ('SH600519', 'SH600519'),
        ('000858', 'SZ000858'), ('000858.SZ', 'SZ000858'),
        ('000858.XSHE', 'SZ000858'), ('300750', 'SZ300750'),
        ('200001', 'SZ200001'), ('900901', 'SH900901'),
        ('430047', 'BJ430047'), ('830799', 'BJ830799'),
        ('HK00700', 'HK00700'), ('00700.HK', 'HK00700'),
    ])
    def test_ok(self, raw, expect):
        assert normalize_code(raw) == expect

    @pytest.mark.parametrize('bad', ['', '  ', 'ABC!@#', 'X12345', '600519.'])
    def test_bad(self, bad):
        with pytest.raises(ValueError):
            normalize_code(bad)

    def test_five_digits_defaults_sz(self):
        # 不足 6 位纯数字补零后按首位判市：12345 → 012345 → SZ
        assert normalize_code('12345') == 'SZ012345'

    def test_hk_pad(self):
        assert normalize_code('HK700') == 'HK00700'


class TestCodeForms:
    def test_split(self):
        assert split_code('600519') == ('SH', '600519', 'SH600519')

    def test_em(self):
        assert em_code('000858') == 'SZ000858'

    @pytest.mark.parametrize('code,col', [('600519', 'sse'), ('000858', 'szse'),
                                          ('430047', 'bj')])
    def test_cninfo_column(self, code, col):
        assert cninfo_column(code) == col

    def test_secucode(self):
        assert secucode('SH600519') == '600519.SH'
        assert secucode('000858') == '000858.SZ'


class TestParseNumber:
    @pytest.mark.parametrize('raw,expect', [
        ('123.45', 123.45), (123.45, 123.45), (88, 88.0),
        ('1,234.56', 1234.56), ('-3.2亿', -3.2e8), ('5亿', 5e8),
        ('1,234.56万', 1234.56e4), ('2.5万亿', 2.5e12),
        ('45%', 0.45), ('-12.5%', -0.125),
    ])
    def test_values(self, raw, expect):
        assert parse_number(raw) == pytest.approx(expect)

    @pytest.mark.parametrize('raw', [None, '', '--', '-', 'N/A', 'None', 'nan', 'abc'])
    def test_none(self, raw):
        assert parse_number(raw) is None


class TestUnits:
    def test_to_yuan(self):
        assert to_yuan(1, '亿元') == 1e8
        assert to_yuan(1, '万元') == 1e4
        assert to_yuan(5, '元') == 5
        assert to_yuan(None) is None

    def test_safe_div(self):
        assert safe_div(6, 3) == 2
        assert safe_div(1, 0) is None
        assert safe_div(None, 2) is None
        assert safe_div(1, 0, default=9) == 9

    def test_yoy(self):
        assert yoy(110, 100) == pytest.approx(0.10)
        assert yoy(90, 100) == pytest.approx(-0.10)
        assert yoy(-5, -10) == pytest.approx(0.5)   # 减亏
        assert yoy(5, -10) == pytest.approx(1.5)    # 扭亏
        assert yoy(5, 0) is None
        assert yoy(None, 5) is None
        assert yoy(5, None) is None

    def test_clamp(self):
        assert clamp(120) == 100
        assert clamp(-5) == 0
        assert clamp(50) == 50


class TestFmt:
    def test_fmt_yi(self):
        assert fmt_yi(1.2345e10) == '123.45亿'
        assert fmt_yi(-5e8) == '-5.00亿'
        assert fmt_yi(67890) == '6.79万'
        assert fmt_yi(123.456) == '123.46'
        assert fmt_yi(None) == '-'

    def test_fmt_pct(self):
        assert fmt_pct(0.1523) == '15.23%'
        assert fmt_pct(None) == '-'

    def test_fmt_times_days(self):
        assert fmt_times(1.234) == '1.23'
        assert fmt_times(None) == '-'
        assert fmt_days(45.67) == '45.7天'
        assert fmt_days(None) == '-'

    def test_fmt_value_by_meta(self):
        assert fmt_value('revenue', 1.5e10, config.METRIC_META) == '150.00亿'
        assert fmt_value('roe', 0.25, config.METRIC_META) == '25.00%'
        assert fmt_value('ar_days', 30.25, config.METRIC_META) == '30.2天'
        assert fmt_value('current_ratio', 2.5, config.METRIC_META) == '2.50'
        assert fmt_value('unknown_key', 1.5, config.METRIC_META) == '1.50'
        assert fmt_value('revenue', None, config.METRIC_META) == '-'
