# -*- coding: utf-8 -*-
"""fonts.py — 中文字体三端统一注册（matplotlib / python-docx / reportlab）。

防「字体错误」设计：
- 检测链：微软雅黑 → 苹方 → 华文黑体 → 文泉驿 → Noto → Source Han → SimHei；
- matplotlib：rcParams 注入 + axes.unicode_minus=False（负号不乱码）；
- reportlab(PDF)：注册系统 TTF/TTC 文件，找不到时抛 FontNotFound（带解决指引），
  绝不静默产出乱码 PDF；
- python-docx / python-pptx：提供 run 级 eastAsia 字体写入工具。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True

CN_FONT_CANDIDATES = [
    'Microsoft YaHei', 'PingFang SC', 'Hiragino Sans GB', 'WenQuanYi Zen Hei',
    'Noto Sans CJK SC', 'Source Han Sans CN', 'SimHei', 'SimSun', 'DejaVu Sans',
]
EN_FONT_CANDIDATES = ['Arial', 'Helvetica', 'DejaVu Sans', 'Liberation Sans', 'Calibri']

# 系统字体文件候选（reportlab 需要文件路径）
_CN_FONT_FILES = [
    r'C:\Windows\Fonts\msyh.ttc',
    r'C:\Windows\Fonts\msyh.ttf',
    r'C:\Windows\Fonts\simhei.ttf',
    r'C:\Windows\Fonts\simsun.ttc',
    '/System/Library/Fonts/PingFang.ttc',
    '/System/Library/Fonts/STHeiti Light.ttc',
    '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
    '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc',
    '/usr/share/fonts/truetype/arphic/uming.ttc',
]

_cache = {}


class FontNotFound(RuntimeError):
    pass


def detect_cn_font() -> str | None:
    """返回可用的中文字体名（matplotlib 字体族名）。"""
    if 'cn' in _cache:
        return _cache['cn']
    env = os.environ.get('REPORT_ANALYST_CN_FONT')
    if env and not os.path.exists(env):
        _cache['cn'] = env
        return env
    found = None
    try:
        from matplotlib import font_manager
        installed = {f.name for f in font_manager.fontManager.ttflist}
        for name in CN_FONT_CANDIDATES:
            if name in installed:
                found = name
                break
    except Exception:
        found = None
    if found is None:
        found = _cn_font_file() and _name_from_file(_cn_font_file()) or None
    _cache['cn'] = found
    return found


def detect_en_font() -> str | None:
    if 'en' not in _cache:
        try:
            from matplotlib import font_manager
            installed = {f.name for f in font_manager.fontManager.ttflist}
            _cache['en'] = next((n for n in EN_FONT_CANDIDATES if n in installed), None)
        except Exception:
            _cache['en'] = None
    return _cache['en']


def _cn_font_file() -> str | None:
    env = os.environ.get('REPORT_ANALYST_CN_FONT')
    if env and os.path.exists(env):
        return env
    for p in _CN_FONT_FILES:
        if os.path.exists(p):
            return p
    return None


def _name_from_file(path: str) -> str | None:
    name = Path(path).stem.lower()
    return {'msyh': 'Microsoft YaHei', 'simhei': 'SimHei', 'simsun': 'SimSun',
            'pingfang': 'PingFang SC'}.get(name)


def register_matplotlib():
    """注入 matplotlib 中文字体；返回实际使用的字体名（None=未找到中文）。"""
    cn = detect_cn_font()
    en = detect_en_font()
    try:
        import matplotlib
        matplotlib.use('Agg', force=True)
        import matplotlib.pyplot as plt
        chain = [f for f in (cn, en, 'DejaVu Sans') if f]
        plt.rcParams.update({
            'font.sans-serif': chain,
            'font.family': 'sans-serif',
            'axes.unicode_minus': False,
            'figure.dpi': 120,
        })
    except Exception:
        pass
    return cn


def register_reportlab_font() -> str:
    """注册 reportlab 中文字体，返回字体名；找不到 TTF/TTC 时抛 FontNotFound。"""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    path = _cn_font_file()
    if not path:
        raise FontNotFound(
            '未找到可注册的中文字体文件（PDF 必须内嵌 TTF 才能避免乱码）。'
            '请安装中文字体，或设置环境变量 REPORT_ANALYST_CN_FONT 指向 ttf/ttc 文件。')
    name = 'RACJK'
    try:
        pdfmetrics.getFont(name)
        return name
    except Exception:
        pass
    try:
        pdfmetrics.registerFont(TTFont(name, path, subfontIndex=0))
    except TypeError:  # 旧版 reportlab 无 subfontIndex
        pdfmetrics.registerFont(TTFont(name, path))
    return name


# ---------- python-docx / python-pptx run 级字体 ----------

def set_docx_run_font(run, size_pt=None, bold=None, color_hex=None,
                      cn=None, en=None):
    """python-docx：中文必须写 rPr/rFonts 的 w:eastAsia，否则中文回退成宋体/乱码。"""
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    from docx.shared import Pt, RGBColor
    cn = cn or detect_cn_font() or 'Microsoft YaHei'
    en = en or detect_en_font() or 'Arial'
    font = run.font
    font.name = en
    if size_pt is not None:
        font.size = Pt(size_pt)
    if bold is not None:
        font.bold = bold
    if color_hex:
        font.color.rgb = RGBColor.from_string(color_hex.lstrip('#'))
    rpr = font.element.get_or_add_rPr()
    rfonts = rpr.find(qn('w:rFonts'))
    if rfonts is None:
        rfonts = OxmlElement('w:rFonts')
        rpr.append(rfonts)
    rfonts.set(qn('w:eastAsia'), cn)
    rfonts.set(qn('w:ascii'), en)
    rfonts.set(qn('w:hAnsi'), en)


def set_pptx_run_font(run, size_pt=None, bold=None, color_hex=None,
                      cn=None, en=None):
    """python-pptx：latin + ea 双字体节点。"""
    from pptx.util import Pt
    from pptx.dml.color import RGBColor
    from pptx.oxml.ns import qn
    cn = cn or detect_cn_font() or 'Microsoft YaHei'
    en = en or detect_en_font() or 'Arial'
    font = run.font
    font.name = en
    if size_pt is not None:
        font.size = Pt(size_pt)
    if bold is not None:
        font.bold = bold
    if color_hex:
        font.color.rgb = RGBColor.from_string(color_hex.lstrip('#'))
    rPr = run._r.get_or_add_rPr()
    for tag in ('a:latin', 'a:ea'):
        node = rPr.find(qn(tag))
        if node is None:
            node = rPr.makeelement(qn(tag), {})
            rPr.append(node)
        node.set('typeface', en if tag == 'a:latin' else cn)
