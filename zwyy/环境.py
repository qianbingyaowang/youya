# -*- coding: utf-8 -*-
"""幼雅 · 环境自检与一键配置

设计原则（很重要，别改坏）：

1. **能用就不打扰**。大多数项的结论是「好」，只在真有毛病时才说话。
2. **能自己修的自己修**。用户不该为「gcc 在哪」「快捷方式没建」这种事儿去查教程。
3. **修不了的给出一步到位的指引**。不是「请配置环境变量」，而是
   「装 Python 时把『Add python.exe to PATH』勾上，然后双击 一键配置.bat」。
4. **只动当前用户、只动本目录**。注册表只写 HKCU，不碰系统级设置，随时可撤。

入口：
    幼雅 环境           看一遍，只报告，不改任何东西
    幼雅 环境 --修      发现问题就顺手修掉（幂等，重复跑没副作用）
    幼雅 环境 --json    给 IDE / 脚本读的结构化结果
"""

import json
import os
import platform
import re
import shutil
import subprocess
import sys

好 = "好"
警告 = "警告"
缺 = "缺"


class 项:
    """一条检查结果。"""

    def __init__(self, 名, 状态, 值="", 说明="", 建议="", 可修=False, 修好=''):
        self.名 = 名
        self.状态 = 状态
        self.值 = 值
        self.说明 = 说明          # 这一项是什么、为什么要在乎
        self.建议 = 建议          # 用户该怎么做（修不了时最重要）
        self.可修 = 可修          # `--修` 能不能自动搞定
        self.修好 = 修好          # 修完之后的说明

    def 词(self):
        return {好: "好", 警告: "注意", 缺: "缺"}[self.状态]

    def 成字典(self):
        return {"名": self.名, "状态": self.状态, "值": self.值,
                "说明": self.说明, "建议": self.建议,
                "可修": self.可修, "修好": self.修好}


# ---------------------------------------------------------------- 路径

def 根目录():
    """幼雅 的工作树根（zwyy 包的上一层）。"""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _窗():
    return os.name == "nt"


# ---------------------------------------------------------------- 各检查项

def 查解释器():
    版 = ".".join(str(x) for x in sys.version_info[:3])
    行 = 项("Python 版本", 好 if sys.version_info >= (3, 9) else 缺, 版,
            "幼雅 自己就是这个 Python 在跑，版本不够连启动都不行。",
            "去 https://www.python.org/downloads/ 装 3.9 以上，"
            "安装时把「Add python.exe to PATH」勾上，装完重开一次这个窗口。")
    if sys.version_info < (3, 9):
        行.状态 = 缺
    return 行


def 查解释器位置():
    """包内自带解释器（便携版）还是系统 Python。"""
    根 = 根目录()
    自带 = [os.path.join(根, "python", "python.exe"),
            os.path.join(根, "python", "bin", "python3")]
    有自带 = next((p for p in 自带 if os.path.exists(p)), None)
    if 有自带:
        return 项("解释器来源", 好, "包内自带", "便携版不用另装 Python。")
    return 项("解释器来源", 好, sys.executable,
              "用的是系统的 Python 3.9+；换电脑时记得新机器也要有 Python。")


def 查界面库():
    try:
        import tkinter          # noqa: F401
    except Exception as e:
        return 项("图形界面（tkinter）", 缺, type(e).__name__,
                  "IDE 和 `界面` 标准库都要 tkinter；没有它只能命令行跑程序。",
                  "Windows 重装 Python 时勾上「tcl/tk and IDLE」；"
                  "Ubuntu/Debian 跑 sudo apt install python3-tk；"
                  "macOS 用 python.org 的安装包（自带 tkinter）。")
    return 项("图形界面（tkinter）", 好, "可用", "IDE 能开、`界面` 库能用。")


def _找gcc():
    """先看 PATH，再翻常见安装位置。找到就给完整路径。"""
    p = shutil.which("gcc")
    if p:
        return p
    根 = 根目录()
    候选目录 = [
        os.path.join(根, "gcc", "bin"),
        os.path.join(根, "mingw64", "bin"),
        r"D:\dev\msys64\ucrt64\bin",
        r"D:\dev\msys64\mingw64\bin",
        r"C:\msys64\ucrt64\bin",
        r"C:\msys64\mingw64\bin",
        r"C:\TDM-GCC-64\bin",
        r"C:\mingw64\bin",
        r"C:\MinGW\bin",
        r"D:\mingw64\bin",
        "/usr/bin", "/usr/local/bin", "/opt/homebrew/bin",
    ]
    for d in 候选目录:
        exe = os.path.join(d, "gcc.exe" if _窗() else "gcc")
        if os.path.exists(exe):
            return exe
    return None


def _在PATH里(目录):
    for p in os.environ.get("PATH", "").split(os.pathsep):
        if p and os.path.normcase(os.path.abspath(p)) == os.path.normcase(os.path.abspath(目录)):
            return True
    return False


def _启动脚本里有(目录):
    """一键配置写过 gcc 路径没有？写过就不再唠叨。"""
    for 名 in ("幼雅.bat", "幼雅IDE.bat"):
        脚 = os.path.join(根目录(), 名)
        try:
            with open(脚, encoding="utf-8", errors="replace") as f:
                文 = f.read()
        except OSError:
            continue
        if 目录.lower() in 文.lower():
            return True
    return False


def 查编译器():
    gcc = _找gcc()
    if gcc:
        版 = ""
        try:
            r = subprocess.run([gcc, "-dumpversion"], capture_output=True,
                               text=True, timeout=8)
            版 = (r.stdout or "").strip().splitlines()[0] if r.stdout else ""
        except Exception:
            pass
        值 = gcc + (f" · {版}" if 版 else "")
        if _在PATH里(os.path.dirname(gcc)):
            return 项("C 编译器（gcc）", 好, 值,
                      "`构建`（F5 里带 c 块、Ctrl+B）靠它编机器码。")
        if _启动脚本里有(os.path.dirname(gcc)):
            return 项("C 编译器（gcc）", 好, 值 + "（已写进 幼雅.bat）",
                      "`构建` 要用它；从桌面图标 / 幼雅.bat 启动就自动带上这条路径。"
                      "直接开黑窗口敲命令的话，先跑一次 一键配置.bat 或者用 幼雅.bat。")
        return 项("C 编译器（gcc）", 警告, 值 + "（不在 PATH）",
                  "gcc 装是装了，但当前窗口的 PATH 里没有它——"
                  "这样直接 `幼雅 构建` 会说找不到 gcc。",
                  "点「一键配置」，它会把这条路径写进 幼雅.bat，"
                  "以后从桌面图标 / 幼雅.bat 启动就自动带上，不用你碰环境变量。",
                  可修=True)
    return 项("C 编译器（gcc）", 警告, "没找到",
              "没有 gcc 就不能 `构建` 成原生程序；解释器运行、IDE、所有库都不受影响。",
              "想构建就装一个：Windows 推荐 MSYS2（https://www.msys2.org/，"
              "装完执行 pacman -S mingw-w64-ucrt-x86_64-gcc），"
              "然后点「一键配置」——会自动把它找出来并写进启动脚本。",
              可修=True)


def 查输出目录():
    根 = 根目录()
    出 = os.path.join(根, "输出")
    if os.path.isdir(出):
        if os.access(出, os.W_OK):
            return 项("输出目录可写", 好, 出, "`打包`、`构建` 的产物落在这里。")
        return 项("输出目录可写", 缺, 出, "`打包` 要把 exe 放在这儿，写不进去就会失败。",
                  "把整个幼雅目录挪到自己的用户目录下（比如 D:\\幼雅），"
                  "别放在 C:\\Program Files 这种要管理员权限的地方。",
                  可修=True)
    try:
        os.makedirs(出, exist_ok=True)
        if os.path.isdir(出) and os.access(出, os.W_OK):
            return 项("输出目录可写", 好, 出 + "（刚建好）",
                      "`打包`、`构建` 的产物落在这里。")
    except OSError:
        pass
    return 项("输出目录可写", 警告, "输出/ 建不出来",
              "`打包` 要把产物放这儿。这份幼雅可能在只读的地方（光盘、只读盘、"
              "解压到 Program Files），或者权限被别人收走了。",
              "把幼雅整个目录挪到自己的用户目录下（比如 D:\\幼雅），再跑一次。",
              可修=True)


def 查控制台编码():
    if not _窗():
        return 项("控制台中文", 好, "UTF-8", "Linux / macOS 默认就是 UTF-8。")
    码 = ""
    try:
        码 = subprocess.run(["chcp"], capture_output=True, text=True,
                            timeout=8, shell=True).stdout or ""
    except Exception:
        pass
    if "65001" in 码:
        return 项("控制台中文", 好, "UTF-8（65001）", "中文不会变乱码。")
    return 项("控制台中文", 警告, (码.strip() or "未知代码页"),
              "旧代码页下面中文可能显示成问号或方块。",
              "用 幼雅.bat 启动（它开头就 chcp 65001）；"
              "或者自己敲一次 chcp 65001。", 可修=True)


def _桌面目录():
    if _窗():
        p = os.path.join(os.path.expanduser("~"), "Desktop")
        if os.path.isdir(p):
            return p
    return os.path.join(os.path.expanduser("~"), "Desktop")


def _读lnk目标(路径):
    """读 Windows 快捷方式真正指向什么（目标 + 参数）。读不出来给 None。"""
    if not _窗():
        return None
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');"
          "Write-Output $s.TargetPath; Write-Output $s.Arguments") % 路径.replace("'", "''")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                           capture_output=True, text=True, timeout=20)
        行 = [x.strip() for x in (r.stdout or "").splitlines() if x.strip()]
        if not 行:
            return None
        return 行[0] + ((" " + 行[1]) if len(行) > 1 else "")
    except Exception:
        return None


def _读desktop执行(路径):
    try:
        with open(路径, encoding="utf-8", errors="replace") as f:
            for 行 in f:
                if 行.startswith("Exec="):
                    return 行[5:].strip()
    except OSError:
        pass
    return None


def _快捷方式目标(路径):
    名 = os.path.basename(路径).lower()
    if 名.endswith(".lnk"):
        return _读lnk目标(路径)
    if 名.endswith(".desktop"):
        return _读desktop执行(路径)
    try:
        with open(路径, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return None


def _同目录(路径):
    """这个路径是不是落在本份幼雅目录里。"""
    return os.path.normcase(根目录()).replace("/", "\\") in \
        os.path.normcase(os.path.abspath(路径)).replace("/", "\\")


def 查快捷方式():
    桌 = _桌面目录()
    候选 = ["幼雅IDE.lnk", "幼雅 IDE.lnk", "幼雅.lnk",
            "幼雅IDE.desktop", "幼雅 IDE.desktop", "幼雅IDE.command"]
    找到 = [c for c in 候选 if os.path.exists(os.path.join(桌, c))]
    if not 找到:
        return 项("桌面快捷方式", 警告, "还没有",
                  "没有快捷方式就只能进目录双击 幼雅.bat，容易找不到。",
                  "点「一键配置」会自动建；也可以手动跑 "
                  "python tools/make_shortcut.py。", 可修=True)
    目标 = ""
    for c in 找到:
        目标 = _快捷方式目标(os.path.join(桌, c)) or ""
        if 目标:
            break
    if 目标 and not _同目录(目标):
        return 项("桌面快捷方式", 警告, "指向另一份幼雅",
                  f"桌面上那个图标打开的不是本目录（{根目录()}），而是：{目标}\n"
                  "      多半是以前把幼雅放到别处建的——双击会跑到旧代码上，改了也没用。",
                  "点「一键配置」会按现在这份目录重建（老的图标直接覆盖）。",
                  可修=True)
    return 项("桌面快捷方式", 好, "、".join(找到),
              "以后从桌面双击就能写代码。")


def _关联命令():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Classes\幼雅程序\shell\open\command") as k:
            v, _ = winreg.QueryValueEx(k, "")
        return v
    except Exception:
        return ""


def 查文件关联():
    if not _窗():
        return 项("双击 .zwyy 打开", 好, "本平台不适用",
                  "文件关联是 Windows 的事；Linux/macOS 用命令行或桌面快捷方式打开。")
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Classes\.zwyy") as k:
            v, _ = winreg.QueryValueEx(k, "")
    except Exception:
        return 项("双击 .zwyy 打开", 警告, "还没注册",
                  "注册之后资源管理器里双击 .zwyy 就直接进 IDE。",
                  "点「一键配置」会自动注册（只写当前用户，随时可撤）。",
                  可修=True)
    if v != "幼雅程序":
        return 项("双击 .zwyy 打开", 警告, f"指向别的东西：{v}",
                  "可能被别的编辑器抢走了。", "点「一键配置」重新注册到幼雅 IDE。",
                  可修=True)
    # 注册了不等于能用：得看打开命令里的解释器和 IDE 还在不在、是不是这份
    命令 = _关联命令()
    if not 命令.strip():
        return 项("双击 .zwyy 打开", 警告, "关联写了，打开命令是空的",
                  "双击 .zwyy 会没反应——Windows 找不到拿什么打开它。",
                  "点「一键配置」重写一遍。", 可修=True)
    引 = [x for x in 命令.split('"') if x.strip()]
    解释器 = 引[0] if 引 else 命令.split()[0]
    脚本 = 引[1] if len(引) > 1 else ""
    if not os.path.exists(解释器):
        return 项("双击 .zwyy 打开", 警告, "打开用的 Python 不在了",
                  f"注册表里还指着 {解释器}，这个文件已经没了（换过 Python 或删过目录），"
                  "双击 .zwyy 会没反应。", "点「一键配置」按现在的 Python 重挂一次。",
                  可修=True)
    if _像沙箱(解释器):
        return 项("双击 .zwyy 打开", 警告, "指向临时目录里的 Python",
                  f"{解释器} 是临时环境里的，过一阵就没了。",
                  "点「一键配置」，它会换成你自己装的那个。", 可修=True)
    if not 脚本 or not os.path.exists(脚本):
        return 项("双击 .zwyy 打开", 警告, "IDE 脚本找不到了",
                  f"打开命令指向的 {脚本 or '（空）'} 不存在，双击会报错。",
                  "点「一键配置」重挂；也可以跑 IDE/注册文件关联.ps1。", 可修=True)
    if not _同目录(脚本):
        return 项("双击 .zwyy 打开", 警告, "指向另一份幼雅",
                  f"双击 .zwyy 打开的是 {脚本}，不是本目录（{根目录()}）里的 IDE。",
                  "点「一键配置」改成现在这份。", 可修=True)
    return 项("双击 .zwyy 打开", 好, "已关联到这份幼雅 IDE",
              "双击、拖到桌面图标上都能直接打开。")


def 查IDE配置():
    配 = os.path.join(根目录(), "IDE", "配置.json")
    if os.path.exists(配):
        return 项("IDE 配置", 好, "有", "字号、主题那些偏好会存在这里。")
    return 项("IDE 配置", 警告, "还没有（第一次开 IDE 会自动生成）",
              "不写也行，IDE 会用默认值。", "", 可修=True)


def 查零依赖():
    """幼雅 声称零第三方依赖——这条是承诺，得能验证。"""
    坏 = []
    for 名 in ("json", "sqlite3", "socket", "threading", "struct", "regex"):
        if 名 == "regex":
            continue
        try:
            __import__(名)
        except Exception:
            坏.append(名)
    if 坏:
        return 项("标准库完整", 缺, "、".join(坏),
                  "幼雅 只用 Python 标准库，缺了说明这个 Python 装得不完整。",
                  "换一个官方的 python.org / 发行版自带的 Python，别用精简版。")
    return 项("标准库完整", 好, "齐", "零第三方依赖，装完就能跑，不用 pip install。")


def 查版本一致():
    from . import 版本
    根 = 根目录()
    先看 = os.path.join(根, "先看我.txt")
    报 = []
    if os.path.exists(先看):
        try:
            with open(先看, encoding="utf-8") as f:
                头 = f.readline()
            if 版本 not in 头:
                报.append("先看我.txt 首行版本不一致")
        except OSError:
            pass
    if 报:
        return 项("版本口径", 警告, "、".join(报),
                  "文档和代码版本号对不上，多半是拷贝时漏了文件。",
                  "重新解压一份完整的发行包；自己改过源码的话，"
                  "把 zwyy/__init__.py、先看我.txt、README.md 三处版本号统一。")
    return 项("版本口径", 好, 版本, "代码与文档版本一致。")


def 查副本():
    """别处还有没有第二份幼雅。

    用户手上的幼雅常常不止一份：换电脑拷过去的、解压出来试的、开源发布树。
    改了半天没反应，十有八九是「改的是 A，双击跑的是 B」。这条专门戳破它。
    """
    别处 = _别的副本()
    if not 别处:
        return 项("还有别的幼雅吗", 好, "就这一份",
                  "桌面上、盘里没有第二份幼雅，不会改错地方。")
    行 = [f"{d}（{v or '版本读不出'}）" for d, v, _t in 别处[:3]]
    多 = "" if len(别处) <= 3 else f"，另 {len(别处) - 3} 份没列"
    return 项("还有别的幼雅吗", 警告, f"另有 {len(别处)} 份",
              "除了这份，盘里还有：\n      " + "\n      ".join(行) + 多 + "\n"
              f"      现在这份是 {根目录()}。两份都在时，很容易改了这份、双击跑的是那份。",
              "用不上就删掉或改名；要留着就在名字里带版本号（如 幼雅-0.12.37 旧版）。"
              "这一项我不会替你动——删代码得你自己点头。")


def _别的副本():
    """找别处的幼雅副本。返回 [(目录, 版本, 修改时间), ...]。"""
    自己 = os.path.normcase(os.path.abspath(根目录()))
    起点 = []
    桌 = _桌面目录()
    if os.path.isdir(桌):
        起点.append((桌, 1))
    if os.path.isdir(os.path.expanduser("~")):
        起点.append((os.path.expanduser("~"), 1))
    if _窗():
        for d in "CDEF":
            盘 = d + ":\\"
            if os.path.isdir(盘):
                起点.append((盘, 1))
    else:
        for d in ("/home", "/opt", "/srv", "/data"):
            if os.path.isdir(d):
                起点.append((d, 1))
    黑 = {"windows", "program files", "program files (x86)", "programdata",
          "$recycle.bin", "system volume information", "appdata", "node_modules",
          "lib", "lib64", "bin", "etc", "usr", "var", "proc", "sys", "dev",
          ".git", "__pycache__", ".cache", ".local", ".vscode", "temp", "tmp"}
    命中 = []
    走过 = [0]

    def 走(目录, 深):
        if 深 < 0 or 走过[0] > 6000:
            return
        try:
            子 = [x for x in os.scandir(目录) if x.is_dir()]
        except OSError:
            return
        for x in 子:
            走过[0] += 1
            名 = x.name.lower()
            后 = os.path.join(x.path, "zwyy", "__init__.py")
            if os.path.isfile(后):
                p = os.path.normcase(os.path.abspath(x.path))
                if p != 自己 and p not in [h[0] for h in 命中]:
                    命中.append((x.path, _读版本(x.path),
                                 os.path.getmtime(后)))
                continue
            if 名 in 黑:
                continue
            走(x.path, 深 - 1)

    for d, 深 in 起点:
        走(d, 深)
    命中.sort(key=lambda h: -h[2])
    return 命中


def _读版本(目录):
    后 = os.path.join(目录, "zwyy", "__init__.py")
    try:
        with open(后, encoding="utf-8", errors="replace") as f:
            for 行 in f:
                m = re.search(r"版本\s*=\s*[\"']([^\"']+)", 行)
                if m:
                    return m.group(1)
    except OSError:
        pass
    return ""


def 全部检查():
    return [查解释器(), 查解释器位置(), 查界面库(), 查编译器(),
            查输出目录(), 查控制台编码(), 查快捷方式(), 查文件关联(),
            查IDE配置(), 查零依赖(), 查副本(), 查版本一致()]


# ---------------------------------------------------------------- 挑解释器

def _像沙箱(路径):
    p = 路径.lower().replace("/", "\\")
    return any(k in p for k in ("sandbox_runtime", "\\temp\\", "\\tmp\\",
                                "appdata\\local\\temp", "\\windows\\temp"))


def _能开界面(解释器):
    try:
        r = subprocess.run([解释器, "-c", "import tkinter"],
                           capture_output=True, timeout=20)
        return r.returncode == 0
    except Exception:
        return False


def 稳解释器():
    """挑一个「用户自己的、装了 tkinter 的」Python 写进快捷方式 / 文件关联。

    一键配置有时候是被临时环境里的 Python 拉起来的（沙箱、便携解压目录），
    把那个路径写进快捷方式，用户下次开机就点不开了——所以这里要挑。
    """
    根 = 根目录()
    候选 = []
    if _窗():
        候选.append(os.path.join(根, "python", "python.exe"))
    else:
        候选 += [os.path.join(根, "python", "bin", "python3"),
                 os.path.join(根, "python", "bin", "python")]
    if _窗():
        try:
            r = subprocess.run(["py", "-3", "-c", "import sys;print(sys.executable)"],
                               capture_output=True, text=True, timeout=20)
            行 = (r.stdout or "").strip().splitlines()
            if r.returncode == 0 and 行:
                候选.append(行[0])
        except Exception:
            pass
    for 名 in ("python", "python3"):
        p = shutil.which(名)
        if p:
            候选.append(p)
    候选.append(sys.executable)
    for p in 候选:
        if not p or not os.path.exists(p):
            continue
        if _像沙箱(p):
            continue
        if _能开界面(p):
            return p
    return sys.executable


# ---------------------------------------------------------------- 修复

def _修输出目录(日志):
    出 = os.path.join(根目录(), "输出")
    try:
        os.makedirs(出, exist_ok=True)
        日志.append(f"建好 输出/ 目录：{出}")
        return True
    except OSError as e:
        日志.append(f"输出/ 目录建不了：{e}")
        return False


def _修快捷方式(日志):
    脚 = os.path.join(根目录(), "tools", "make_shortcut.py")
    if not os.path.exists(脚):
        日志.append("找不到 tools/make_shortcut.py，跳过快捷方式")
        return False
    try:
        环境变量 = dict(os.environ)
        环境变量["幼雅_解释器"] = 稳解释器()
        r = subprocess.run([sys.executable, 脚], capture_output=True,
                           text=True, timeout=90, env=环境变量)
        if r.returncode == 0:
            日志.append("桌面快捷方式已建好")
            return True
        日志.append("快捷方式没建成：" + ((r.stderr or r.stdout or "").strip()[:200]))
    except Exception as e:
        日志.append(f"快捷方式没建成：{e}")
    return False


def _修文件关联(日志):
    if not _窗():
        return False
    脚 = os.path.join(根目录(), "IDE", "注册文件关联.ps1")
    if not os.path.exists(脚):
        日志.append("找不到 IDE/注册文件关联.ps1，跳过 .zwyy 关联")
        return False
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                            "-File", 脚, "-解释器", 稳解释器()],
                           capture_output=True, text=True, timeout=90)
        if r.returncode == 0:
            日志.append(".zwyy 已交给幼雅 IDE（只写了当前用户）")
            return True
        日志.append(".zwyy 关联没成功，可以右键「使用 PowerShell 运行」"
                    + os.path.basename(脚) + " 再试一次")
    except Exception as e:
        日志.append(f".zwyy 关联没成功：{e}")
    return False


def _修IDE配置(日志):
    配 = os.path.join(根目录(), "IDE", "配置.json")
    if os.path.exists(配):
        return True
    try:
        os.makedirs(os.path.dirname(配), exist_ok=True)
        with open(配, "w", encoding="utf-8") as f:
            json.dump({"字号": 12, "主题": "浅色", "最近": []},
                      f, ensure_ascii=False, indent=2)
        日志.append("补了一份默认 IDE 配置")
        return True
    except OSError as e:
        日志.append(f"IDE 配置写不了：{e}")
        return False


def _修gcc路径(日志):
    """找到了 gcc 但不在 PATH？把它写进启动脚本，用户不用自己配环境变量。"""
    gcc = _找gcc()
    if not gcc:
        日志.append("没找到 gcc：想构建就去装 MSYS2，装完再点一次「一键配置」")
        return False
    目录 = os.path.dirname(gcc)
    # 已经在 PATH 里就不用管
    for p in os.environ.get("PATH", "").split(os.pathsep):
        if p and os.path.normcase(os.path.abspath(p)) == os.path.normcase(os.path.abspath(目录)):
            return True
    改 = False
    for 名 in ("幼雅.bat", "幼雅IDE.bat"):
        脚 = os.path.join(根目录(), 名)
        if not os.path.exists(脚):
            continue
        try:
            with open(脚, encoding="utf-8", newline="") as f:
                旧 = f.read()
        except OSError:
            continue
        标 = "rem 幼雅：gcc 路径（一键配置写的）"
        if 标 in 旧:
            continue
        # 追加到 PATH 末尾，不是插到最前面——gcc 目录里常常还带着自己的
        # python.exe，排到前面会把幼雅 拉到错误的解释器上。
        插 = (f'{标}\r\nif exist "{目录}\\gcc.exe" set "PATH=%PATH%;{目录}"\r\n')
        新 = 旧.replace("@echo off", "@echo off\r\n" + 插, 1) if "@echo off" in 旧 else 插 + 旧
        try:
            with open(脚, "w", encoding="utf-8", newline="") as f:
                f.write(新)
            改 = True
            日志.append(f"把 gcc 路径写进 {名}：{目录}")
        except OSError as e:
            日志.append(f"{名} 改不了：{e}")
    return 改 or True


def _修控制台编码(日志):
    日志.append("控制台编码：用 幼雅.bat 启动就是 UTF-8；"
               "手动开窗口的话敲一次 chcp 65001")
    return True


def 修复(项们=None):
    """把能自动搞定的项做掉，返回 (改过的日志, 修完的检查结果)。"""
    日志 = []
    for 一 in (项们 or 全部检查()):
        if 一.状态 == 好 or not 一.可修:
            continue
        if 一.名 == "输出目录可写":
            _修输出目录(日志)
        elif 一.名 == "桌面快捷方式":
            _修快捷方式(日志)
        elif 一.名 == "双击 .zwyy 打开":
            _修文件关联(日志)
        elif 一.名 == "IDE 配置":
            _修IDE配置(日志)
        elif 一.名 == "C 编译器（gcc）":
            _修gcc路径(日志)
        elif 一.名 == "控制台中文":
            _修控制台编码(日志)
    return 日志, 全部检查()


# ---------------------------------------------------------------- 打印

def 打印(项们, 日志=None, 流=None):
    流 = 流 or sys.stdout
    if 日志:
        for 一 in 日志:
            流.write(f"  · {一}\n")
        流.write("\n")
    列 = []
    for 一 in 项们:
        标 = {"好": "✓", "警告": "!", "缺": "✗"}[一.状态]
        列.append((标, 一))
    宽 = max((len(一.名) for _, 一 in 列), default=8)
    for 标, 一 in 列:
        流.write(f" {标} {一.名.ljust(宽)}  {一.值}\n")
    坏 = [一 for 一 in 项们 if 一.状态 != 好]
    if not 坏:
        流.write("\n都没问题。想写代码：双击桌面「幼雅 IDE」，"
                 "或者在命令行敲 幼雅 新建 我的第一个程序\n")
        return
    流.write(f"\n有 {len(坏)} 项要处理：\n")
    for 一 in 坏:
        流.write(f"\n[{一.词()}] {一.名}\n")
        流.write(f"  {一.说明}\n")
        if 一.建议:
            流.write(f"  怎么办：{一.建议}\n")
        流.write("  能自动修：是（跑 幼雅 环境 --修，或双击 一键配置.bat）\n"
                 if 一.可修 else "  能自动修：不行，得按上面写的动手一次\n")


def 成JSON():
    项们 = 全部检查()
    好数 = sum(1 for 一 in 项们 if 一.状态 == 好)
    return {"幼雅": _版本(), "平台": platform.system(), "Python": sys.version.split()[0],
            "解释器": sys.executable, "根目录": 根目录(),
            "好": 好数, "共": len(项们),
            "项": [一.成字典() for 一 in 项们]}


def _版本():
    from . import 版本
    return 版本


def 命令环境(参数):
    """CLI 入口：幼雅 环境 [--修] [--json]"""
    要修 = "--修" in 参数 or "--fix" in 参数
    要JSON = "--json" in 参数
    if 要JSON:
        print(json.dumps(成JSON(), ensure_ascii=False, indent=2))
        return 0
    项们 = 全部检查()
    日志 = None
    if 要修:
        日志, 项们 = 修复(项们)
    if not 要修 and not 日志:
        print(f"幼雅 {_版本()} · 环境自检（只看不改；加 --修 就自动修）\n")
    打印(项们, 日志)
    坏 = [一 for 一 in 项们 if 一.状态 != 好 and not 一.可修]
    return 0 if not 坏 else 1
