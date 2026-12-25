# -*- coding: utf-8 -*-
"""打发布包：源码包 与 免安装包。

用法（在仓库根目录执行）：
    python tools/打包发布.py 源码包
    python tools/打包发布.py 免安装包 --python D:\\dev\\python311
    python tools/打包发布.py 两个 --python D:\\dev\\python311

输出默认落在 输出/ 目录，文件名 youya-<版本>.zip 与 youya-<版本>-portable.zip。
免安装包会把指定解释器目录里够用的一套 Python（含 tkinter / tcl / sqlite3）一起塞进去，
解压即可双击 幼雅.bat 使用，不需要对方装 Python。
"""

import argparse
import glob
import os
import re
import shutil
import zipfile

版本 = ""          # 占位：真正的版本号统一从 zwyy/__init__.py 读（见 版本号()）
包名 = "幼雅"       # 占位：下面会按真实版本号重算，别在这里写死

跳过目录 = {".git", "__pycache__", "输出", "_备份", ".vscode", ".tmp-tool-results",
            "幼雅手机版", "教学AI", "s2.zip", "s3.zip"}
跳过后缀 = {".c", ".exe", ".pyc", ".zip", ".bin", ".log", ".vsix",
            ".db", ".sqlite", ".o", ".so"}
# 开发时留在根目录的临时散件（_压1.zwyy、a.txt 之类）一个都不许进发布包：
# 根目录下以 _ 开头的文件、以及下面点名的几个散件直接跳过。
跳过头字母 = "_"
跳过文件 = {"a.txt", "句.txt"}
# 根目录只认这几个文件。以前是「黑名单」，测试跑出来的 练.txt / 问候.txt / 日志.txt
# 一个不留神就混进发布包，所以改成白名单：新增要发布的根文件，必须显式加到这里。
根白名单 = {
    "README.md", "LICENSE", "先看我.txt", "语言规范v0.1.md",
    "幼雅.py", "幼雅.bat", "幼雅.sh", "幼雅IDE.sh", "创建桌面快捷方式.sh",
}
# 根目录上放着的测试垃圾（截图、试出来的小文件）也不许进包
根跳过后缀 = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".db"}

免安装去掉 = {"幼雅.bat"}


def 最新vsix(根):
    """只保留版本号最大的那个 vsix，别把历史 11 个一起塞进包。"""
    目录 = os.path.join(根, "编辑器")
    try:
        名们 = [f for f in os.listdir(目录) if f.startswith("zwyy-") and f.endswith(".vsix")]
    except OSError:
        return set()

    def 键(名):
        return tuple(int(x) if x.isdigit() else 0 for x in 名[5:-5].split("."))

    if not 名们:
        return set()
    return {"编辑器/" + max(名们, key=键)}


def 版本号(根):
    p = os.path.join(根, "zwyy", "__init__.py")
    try:
        with open(p, encoding="utf-8") as f:
            m = re.search(r'版本\s*=\s*"([^"]+)"', f.read())
        if m:
            return m.group(1)
    except OSError:
        pass
    return 版本


def 该收(rel, 保留, 免安装=False):
    if 免安装 and rel in 免安装去掉:
        return False
    if ":" in rel or "\\" in rel:
        return False      # D:\dev\tmp\x.py 这类误同步进来的绝对路径，一律不收
    上层 = os.path.dirname(rel)
    if 上层 == "":
        if os.path.basename(rel).startswith(跳过头字母) or rel in 跳过文件:
            return False
        if rel not in 根白名单:
            return False
        if os.path.splitext(rel)[1].lower() in 根跳过后缀:
            return False
    if os.path.splitext(rel)[1].lower() in 跳过后缀 and rel not in 保留:
        return False
    return True


def 源码清单(根, 免安装=False):
    global 包名
    包名 = "幼雅-" + 版本号(根)      # 目录名跟着 zwyy/__init__.py 走，不留旧版本号
    保留 = 最新vsix(根)
    for dp, dn, fn in os.walk(根):
        dn[:] = [d for d in dn if d not in 跳过目录]
        for f in fn:
            full = os.path.join(dp, f)
            rel = os.path.relpath(full, 根).replace("\\", "/")
            if 该收(rel, 保留, 免安装):
                yield full, rel


def 写源码包(根, 输出目录, 名):
    if os.name == "nt":
        路径 = os.path.join(输出目录, "youya-%s.zip" % 名)
        n = 0
        with zipfile.ZipFile(路径, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for full, rel in 源码清单(根):
                z.write(full, 包名 + "/" + rel)
                n += 1
    else:
        # POSIX 侧用 tar.gz：zip 存不住可执行位，解压后 幼雅.sh 就跑不起来
        import tarfile
        路径 = os.path.join(输出目录, "youya-%s.tar.gz" % 名)
        n = 0
        with tarfile.open(路径, "w:gz") as t:
            for full, rel in 源码清单(根):
                info = t.gettarinfo(full, arcname=包名 + "/" + rel)
                if rel.endswith(".sh"):
                    info.mode = 0o755
                with open(full, "rb") as f:
                    t.addfile(info, f)
                n += 1
    print("源码包：%s  %d 个文件  %.2f MB" % (路径, n, os.path.getsize(路径) / 1048576))
    return 路径


BAT_主 = """@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY="

if exist "%~dp0python\\python.exe" set "PY=%~dp0python\\python.exe"
if not defined PY (where python >nul 2>&1 && set "PY=python")
if not defined PY (where py >nul 2>&1 && set "PY=py -3")
if not defined PY goto nopython

if "%~1"=="" (
    "%PY%" -m zwyy repl
    goto end
)

echo %~x1 | findstr /i "^\\.zwyy$" >nul
if not errorlevel 1 (
    "%PY%" -m zwyy run %*
    goto end
)

"%PY%" -m zwyy %*
goto end

:nopython
echo.
echo  [!] Python 3.9+ not found, and no bundled python\\ folder beside this file.
echo      Download: https://www.python.org/downloads/   (tick "Add python.exe to PATH")
echo.
start "" "README.md"
pause
goto end

:end
"""

BAT_IDE = """@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PYW="

if exist "%~dp0python\\pythonw.exe" set "PYW=%~dp0python\\pythonw.exe"
if not defined PYW (where pythonw >nul 2>&1 && set "PYW=pythonw")
if not defined PYW goto nopython

for %%f in ("%~dp0IDE\\*.pyw") do (
    start "" "%PYW%" "%%~f"
    goto end
)

:nopython
echo.
echo  [!] pythonw.exe not found. Keep the python\\ folder beside this file.
echo.
pause

:end
"""

BAT_快捷 = """@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY="
if exist "%~dp0python\\python.exe" set "PY=%~dp0python\\python.exe"
if not defined PY (where python >nul 2>&1 && set "PY=python")
if not defined PY goto nopython
"%PY%" "%~dp0tools\\make_shortcut.py"
pause
goto end
:nopython
echo.
echo  [!] python not found. Keep the python\\ folder beside this file.
pause
:end
"""


def 写bat(目录):
    if os.name != "nt":
        return
    for 名, 内容 in (("幼雅.bat", BAT_主), ("幼雅IDE.bat", BAT_IDE), ("创建桌面快捷方式.bat", BAT_快捷)):
        with open(os.path.join(目录, 名), "wb") as f:
            f.write(内容.replace("\n", "\r\n").encode("ascii"))


def 便携解释器(目标, 源):
    排除Lib = {"site-packages", "test", "idlelib", "ensurepip", "lib2to3",
               "turtledemo", "distutils", "venv", "pydoc_data", "__pycache__"}
    os.makedirs(目标, exist_ok=True)
    for f in ("python.exe", "pythonw.exe", "python3.dll", "python311.dll",
              "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt"):
        源文件 = os.path.join(源, f)
        if os.path.exists(源文件):
            shutil.copy2(源文件, os.path.join(目标, f))
    for d in ("DLLs", "tcl"):
        源目录 = os.path.join(源, d)
        if os.path.isdir(源目录):
            shutil.copytree(源目录, os.path.join(目标, d), dirs_exist_ok=True)
    lib源 = os.path.join(源, "Lib")
    lib目标 = os.path.join(目标, "Lib")
    os.makedirs(lib目标, exist_ok=True)
    for 项 in os.listdir(lib源):
        if 项 in 排除Lib:
            continue
        s = os.path.join(lib源, 项)
        t = os.path.join(lib目标, 项)
        if os.path.isdir(s):
            shutil.copytree(s, t, dirs_exist_ok=True)
        else:
            shutil.copy2(s, t)
    for dp, dn, fn in os.walk(lib目标):
        if "__pycache__" in dn:
            shutil.rmtree(os.path.join(dp, "__pycache__"), ignore_errors=True)
            dn.remove("__pycache__")


def 写免安装包(根, 输出目录, python源):
    暂存 = os.path.join(输出目录, "暂存", 包名)
    if os.path.exists(os.path.dirname(暂存)):
        shutil.rmtree(os.path.dirname(暂存), ignore_errors=True)
    n = 0
    for full, rel in 源码清单(根, 免安装=True):
        dst = os.path.join(暂存, *rel.split("/"))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(full, dst)
        n += 1
    写bat(暂存)
    便携解释器(os.path.join(暂存, "python"), python源)

    路径 = os.path.join(输出目录, "youya-%s-portable.zip" % 版本号(根))
    with zipfile.ZipFile(路径, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for dp, dn, fn in os.walk(os.path.dirname(暂存)):
            for f in fn:
                full = os.path.join(dp, f)
                z.write(full, os.path.relpath(full, os.path.dirname(暂存)).replace("\\", "/"))
    print("免安装包：%s  %.2f MB" % (路径, os.path.getsize(路径) / 1048576))
    return 路径


def 主():
    解析 = argparse.ArgumentParser()
    解析.add_argument("目标", choices=["源码包", "免安装包", "两个"])
    解析.add_argument("--python", default=os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Python"))
    解析.add_argument("--输出", default="输出")
    参数 = 解析.parse_args()

    根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    输出目录 = 参数.输出 if os.path.isabs(参数.输出) else os.path.join(根, 参数.输出)
    os.makedirs(输出目录, exist_ok=True)

    if 参数.目标 in ("源码包", "两个"):
        写源码包(根, 输出目录, 版本号(根))
    if 参数.目标 in ("免安装包", "两个"):
        if os.name != "nt":
            raise SystemExit(
                "免安装包（内置解释器）目前只有 Windows 版：\n"
                "  · 便携 Python 必须从完整安装裁剪，且要和目标系统 ABI 一致，\n"
                "    Linux / macOS 上把整个 prefix 拷走并不通用。\n"
                "  · 这两个平台请直接发源码包：Linux / macOS 基本都自带 python3，\n"
                "    解压后 `sh 幼雅.sh` 就能用；要单文件就用 `幼雅 构建` 出原生程序。")
        源 = 参数.python
        if not os.path.exists(os.path.join(源, "python.exe")):
            raise SystemExit("找不到解释器：%s（用 --python 指定 Python 安装目录）" % 源)
        写免安装包(根, 输出目录, 源)
    return 0


if __name__ == "__main__":
    raise SystemExit(主())
