# -*- coding: utf-8 -*-
"""runtests.py — 用当前 Python 跑 pytest（禁 pyc 缓存，防二进制上传被拒）。

用法：python runtests.py [pytest 参数...]
注意：hermes 等 venv 无 pip/pytest，须用系统 Python311 运行本脚本。
"""
import os
import shutil
import subprocess
import sys

os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.join(HERE, 'tests')


def _candidates():
    """优先当前解释器；Windows 上再尝试 py 启动器与其它 python。"""
    yield sys.executable
    if os.name == 'nt':
        launcher = shutil.which('py')
        if launcher:
            yield launcher
    for name in ('python3', 'python'):
        exe = shutil.which(name)
        if exe:
            yield exe


def main():
    extra = sys.argv[1:]
    for exe in _candidates():
        is_launcher = os.path.basename(exe).lower() in ('py.exe', 'py')
        prefix = [exe, '-3', '-m', 'pytest'] if is_launcher else [exe, '-m', 'pytest']
        try:
            probe = subprocess.call(prefix + ['--version'], cwd=HERE,
                                    stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
            if probe != 0:
                continue
            # py 启动器的 -3 已含在 prefix 中；其余解释器原样透传
            return subprocess.call(prefix + ['-q', TESTS] + extra, cwd=HERE)
        except OSError:
            continue
    print('未找到可用的 pytest 解释器', file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main())
