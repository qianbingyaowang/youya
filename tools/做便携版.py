# -*- coding: utf-8 -*-
"""做 Windows 便携免安装版：幼雅 + 自带 Python，解压双击就能跑。

用法：
    python tools/做便携版.py                # 用当前解释器做包
    python tools/做便携版.py --解释器 D:\\某\\python.exe
    python tools/做便携版.py --不压缩      # 只铺目录，方便先看一眼

产出：
    输出/幼雅-便携版-<版本>.zip            （收件人解压 → 双击 幼雅.bat）
    输出/便携版暂存/                        （中间目录）

为什么这么干：`一键配置.bat` 再傻瓜，也还要人家去 python.org 下 Python、勾 PATH。
便携版把这一步也吃掉——压缩包里自带 python\\，`幼雅.bat` 直接用包内解释器。
"""
import argparse
import os
import shutil
import sys
import zipfile

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
输出 = os.path.join(根, "输出")

# 幼雅树里不进包的东西
树外 = {"输出", "_备份", ".git", "__pycache__", ".vscode", ".idea"}
树后缀外 = {".pyc", ".pyo", ".log", ".zip", ".c", ".exe", ".bin", ".pdb"}

# Python 目录里剪掉的（目的是从 2.3GB 压到几十 MB）
剪目录 = {"test", "tests", "idlelib", "turtledemo", "lib2to3", "ensurepip",
          "tkinter" + "_test", "site-packages" + "_prune", "Doc", "doc",
          "include", "libs", "Tools", "share", "fish", "etc", "Scripts"}
剪目录全路径关键词 = ("\\Lib\\test", "\\Lib\\idlelib", "\\Lib\\turtledemo",
                      "\\Lib\\lib2to3", "\\Lib\\ensurepip", "\\Doc\\", "\\include\\",
                      "\\libs\\", "\\Tools\\", "\\share\\", "\\Scripts\\")
剪后缀 = {".pdb", ".lib", ".exp", ".chm", ".a"}

# site-packages 只留这些（幼雅 真用得上的）
留包 = {"requests", "urllib3", "certifi", "idna", "charset_normalizer",
        "PIL", "pip", "_distutils_hack", "pkg_resources", "setuptools",
        "wheel", "distutils-precedence.pth"}


def 版本():
    import re
    with open(os.path.join(根, "zwyy", "__init__.py"), encoding="utf-8") as f:
        for 行 in f:
            m = re.search(r"版本\s*=\s*[\"']([^\"']+)", 行)
            if m:
                return m.group(1)
    return "0.0.0"


def 清暂存():
    if os.path.isdir(输出):
        for 名 in os.listdir(输出):
            if 名.startswith("幼雅-便携版-") and 名.endswith(".zip"):
                try:
                    os.remove(os.path.join(输出, 名))
                except OSError:
                    pass


def 拷幼雅(目标):
    跳过 = []
    for 当前, 目录们, 文件们 in os.walk(根):
        相对 = os.path.relpath(当前, 根)
        目录们[:] = [d for d in 目录们 if d not in 树外]
        到 = 目标 if 相对 == "." else os.path.join(目标, 相对)
        os.makedirs(到, exist_ok=True)
        for f in 文件们:
            if os.path.splitext(f)[1].lower() in 树后缀外:
                跳过.append(os.path.join(相对, f))
                continue
            shutil.copy2(os.path.join(当前, f), os.path.join(到, f))
    return 跳过


def 拷解释器(源, 目标):
    剪掉 = 0
    for 当前, 目录们, 文件们 in os.walk(源):
        相对 = os.path.relpath(当前, 源)
        上 = ("\\" + 相对.lower() + "\\") if 相对 != "." else "\\"
        if any(k.lower() in 上 for k in 剪目录全路径关键词):
            目录们[:] = []
            剪掉 += 1
            continue
        # site-packages 白名单
        if "site-packages" in 相对.lower().split(os.sep):
            段 = 相对.split(os.sep)
            i = [s.lower() for s in 段].index("site-packages")
            if len(段) > i + 1 and 段[i + 1] not in 留包:
                目录们[:] = []
                剪掉 += 1
                continue
        目录们[:] = [d for d in 目录们 if d not in ("__pycache__",)]
        到 = 目标 if 相对 == "." else os.path.join(目标, 相对)
        os.makedirs(到, exist_ok=True)
        for f in 文件们:
            if os.path.splitext(f)[1].lower() in 剪后缀:
                continue
            if f.endswith(".pyc") and False:
                continue
            try:
                shutil.copy2(os.path.join(当前, f), os.path.join(到, f))
            except OSError:
                pass
    return 剪掉


幼雅BAT = """@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 幼雅 %(版)s

if not exist "python\\python.exe" goto nopython

if "%~1"=="" (
    "python\\python.exe" -u -m zwyy
    goto end
)
echo %%~x1 | findstr /i "^\\.zwyy$" >nul
if not errorlevel 1 (
    "python\\python.exe" -u -m zwyy 运行 %*
    goto end
)
"python\\python.exe" -u -m zwyy %*
goto end

:nopython
echo.
echo  [!] 包里的 python\\ 不见了（多半是解压不完整，或者把 python 目录删了）。
echo      重新解压一次这个压缩包就行；也可以双击 一键配置.bat 用机器上装的 Python。
echo.
pause
:end
"""

IDE_BAT = """@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 幼雅 IDE %(版)s

if exist "python\\pythonw.exe" (
    start "" "python\\pythonw.exe" "IDE\\幼雅IDE.pyw" %*
    goto end
)
if exist "python\\python.exe" (
    "python\\python.exe" "IDE\\幼雅IDE.pyw" %*
    goto end
)
echo.
echo  [!] 包里的 python\\ 不见了。重新解压一次这个压缩包即可；
echo      或者双击 一键配置.bat，让它找机器上装的 Python。
echo.
pause
:end
"""

说明 = """幼雅 %(版)s · 便携免安装版
==========================

双击 幼雅IDE.bat    → 打开写代码的窗口（推荐先点这个）
双击 幼雅.bat       → 打开终端，敲 例程 / 帮助 看例子
双击 一键配置.bat   → 检查这台机器还缺什么（自带 Python，一般全绿）

这个包自带 Python（python\\ 目录），所以：
  · 不用装 Python，不用改环境变量，不用配任何文件
  · 整个文件夹可以放在任何地方（U 盘也行），拷走就能用
  · 想删掉就整目录删，不写注册表、不留垃圾

注意：
  · 别把 python\\ 目录删掉，它是这个包的底气
  · 构建原生程序（幼雅 构建）还要 C 编译器；没有也能写代码、跑代码，
    要构建就装个 MSYS2，然后双击 一键配置.bat
  · 想双击 .zwyy 直接开 IDE：跑一次 一键配置.bat

这套代码永远两份：本地一份、云端一份，哪端丢了就从另一端补。
"""


def 主():
    ap = argparse.ArgumentParser()
    ap.add_argument("--解释器", default=sys.executable)
    ap.add_argument("--不压缩", action="store_true")
    a = ap.parse_args()

    版 = 版本()
    暂 = os.path.join(输出, "便携版暂存")
    if os.path.isdir(暂):
        shutil.rmtree(暂, ignore_errors=True)
    os.makedirs(暂, exist_ok=True)

    print(f"幼雅 {版} · 做便携版")
    print("  1/4 拷幼雅树 …", end="", flush=True)
    跳过 = 拷幼雅(暂)
    print(f" 完成（跳过 {len(跳过)} 个生成物）")

    print(f"  2/4 拷解释器 {a.解释器} …", end="", flush=True)
    源 = os.path.dirname(os.path.abspath(a.解释器))
    剪 = 拷解释器(源, os.path.join(暂, "python"))
    print(f" 完成（剪掉 {剪} 个大目录）")

    print("  3/4 写启动脚本 …", end="", flush=True)
    for 名, 文 in (("幼雅.bat", 幼雅BAT.replace("%(版)s", 版)),
                   ("幼雅IDE.bat", IDE_BAT.replace("%(版)s", 版)),
                   ("便携说明.txt", 说明.replace("%(版)s", 版))):
        with open(os.path.join(暂, 名), "w", encoding="utf-8", newline="\r\n") as f:
            f.write(文.replace("\r\n", "\n"))
    print(" 完成")

    大小 = 0
    for 当前, _d, 文件们 in os.walk(暂):
        for f in 文件们:
            try:
                大小 += os.path.getsize(os.path.join(当前, f))
            except OSError:
                pass
    print(f"  暂存目录 {大小 / 1048576:.1f} MB")

    压缩包 = os.path.join(输出, f"幼雅-便携版-{版}.zip")
    if a.不压缩:
        print("  --不压缩：只留暂存目录", 暂)
        return 0

    print("  4/4 压缩 …", end="", flush=True)
    清暂存()
    件数 = 0
    with zipfile.ZipFile(压缩包, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for 当前, _d, 文件们 in os.walk(暂):
            for f in 文件们:
                全 = os.path.join(当前, f)
                相对 = os.path.join("幼雅", os.path.relpath(全, 暂))
                z.write(全, 相对)
                件数 += 1
    z大小 = os.path.getsize(压缩包) / 1048576
    print(f" 完成：{件数} 个文件，{z大小:.1f} MB")
    print(f"\n产出：{压缩包}")
    print("收件人拿到后：解压 → 双击 幼雅IDE.bat（或 幼雅.bat）")
    return 0


if __name__ == "__main__":
    sys.exit(主())
