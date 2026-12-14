# -*- coding: utf-8 -*-
"""clean_pyc.py — 交付前清理 __pycache__ / .pyc / .pytest_cache（二进制上传禁令）。"""
import os
import shutil
import sys

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))


def clean(root=HERE):
    removed = 0
    for dirpath, dirnames, filenames in os.walk(root):
        for d in list(dirnames):
            if d in ('__pycache__', '.pytest_cache'):
                shutil.rmtree(os.path.join(dirpath, d), ignore_errors=True)
                dirnames.remove(d)
                removed += 1
        for f in filenames:
            if f.endswith(('.pyc', '.pyo')):
                try:
                    os.remove(os.path.join(dirpath, f))
                    removed += 1
                except OSError:
                    pass
    return removed


if __name__ == '__main__':
    n = clean()
    print(f'清理完成：移除 {n} 个缓存文件/目录')
