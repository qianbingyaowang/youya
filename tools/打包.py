# -*- coding: utf-8 -*-
"""打 0.9.5 全量/增量 zip（排除备份、缓存、构建产物）。"""
import os
import sys
import zipfile
import time

根 = r"/home/user/幼雅"
排除目录 = {"_备份", "__pycache__", ".git", ".vsix", "构建输出"}
排除后缀 = {".exe", ".c", ".o", ".zip", ".vsix", ".lnk", ".png", ".pyc"}


def 收(增=()):
    for 目录, 子目录们, 文件们 in os.walk(根):
        子目录们[:] = [d for d in 子目录们 if d not in 排除目录 and not d.startswith(".")]
        for f in 文件们:
            全 = os.path.join(目录, f)
            相对 = os.path.relpath(全, 根).replace("\\", "/")
            if f.startswith("_") and f != "__init__.py":
                continue
            if os.path.splitext(f)[1].lower() in 排除后缀:
                continue
            if f == "_压2":
                continue
            if 增 and 相对 not in 增:
                continue
            yield 全, 相对


时间 = time.strftime("%Y%m%d_%H%M%S")
模式 = sys.argv[1] if len(sys.argv) > 1 else "全量"
if 模式 == "全量":
    名 = f"/tmp/幼雅_095_全量_{时间}.zip"
else:
    raise SystemExit("增量模式要改 增 列表，先不用")

数量 = 0
with zipfile.ZipFile(名, "w", zipfile.ZIP_DEFLATED) as z:
    for 全, 相对 in 收():
        z.write(全, 相对)
        数量 += 1
print(名, 数量, "个文件", round(os.path.getsize(名) / 1e6, 3), "MB")
