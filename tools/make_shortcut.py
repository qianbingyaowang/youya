# -*- coding: utf-8 -*-
"""在桌面创建幼雅的两个快捷方式。

用法：
    python tools/make_shortcut.py            # 建到当前用户桌面
    python tools/make_shortcut.py <目录>      # 建到指定目录（自测用）

三个平台都认：
    Windows  —— .lnk（WScript.Shell）
    Linux    —— .desktop（同时装进 ~/.local/share/applications）
    macOS    —— ~/Desktop 下的 .command 脚本
优先用包内自带的 python（python\\python.exe / python/bin/python3），没有就退回当前解释器。
"""

import glob
import os
import shutil
import stat
import subprocess
import sys


def _像临时目录(路径):
    p = 路径.lower().replace("/", "\\")
    return any(k in p for k in ("sandbox_runtime", "\\temp\\", "\\tmp\\",
                                "appdata\\local\\temp", "\\windows\\temp"))


def _可用(解释器):
    """这个解释器真能开 IDE 吗：3.9+ 且 import tkinter 成功。

    Windows 的 WindowsApps 里有一堆假的 python.exe / python3.exe（微软商店的占位符），
    点下去只会弹商店——必须排除掉。
    """
    if "windowsapps" in 解释器.lower().replace("/", "\\"):
        return False
    try:
        r = subprocess.run([解释器, "-c",
                            "import sys, tkinter; raise SystemExit(0 if sys.version_info>=(3,9) else 1)"],
                           capture_output=True, timeout=20)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def 找解释器(根):
    # 一键配置会把这个环境变量传进来（它已经挑好一个装了 tkinter 的 Python），
    # 免得快捷方式指到一个临时 / 沙箱里的解释器上。
    指定 = os.environ.get("幼雅_解释器", "").strip()
    if 指定 and os.path.exists(指定):
        return 指定
    if os.name == "nt":
        候选 = [os.path.join(根, "python", "pythonw.exe"),
                os.path.join(根, "python", "python.exe")]
    else:
        候选 = [os.path.join(根, "python", "bin", "python3"),
                os.path.join(根, "python", "bin", "python")]
    for p in 候选:
        if os.path.exists(p):
            return p
    # 被临时 / 沙箱里的 Python 拉起来的，就别把它写进快捷方式——
    # 那种解释器过两天就没了，用户只会看到「图标点了没反应」。
    if _像临时目录(sys.executable):
        for 名 in ("pythonw.exe", "python.exe", "python3", "python"):
            p = shutil.which(名)
            if p and not _像临时目录(p) and _可用(p):
                return p
    return sys.executable


def 找IDE(根):
    名单 = sorted(glob.glob(os.path.join(根, "IDE", "*.pyw")))
    return 名单[0] if 名单 else None


def 找图标(根):
    名单 = sorted(glob.glob(os.path.join(根, "IDE", "*.ico")))
    return 名单[0] if 名单 else ""


def 找桌面():
    if len(sys.argv) > 1:
        return sys.argv[1]
    家 = os.path.expanduser("~")
    if os.name == "nt" or sys.platform == "darwin":
        return os.path.join(家, "Desktop")
    try:
        r = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True,
                           text=True, timeout=5)
        目录 = (r.stdout or "").strip()
        if 目录 and os.path.isdir(目录):
            return 目录
    except (OSError, subprocess.SubprocessError):
        pass
    for 名 in ("Desktop", "桌面"):
        if os.path.isdir(os.path.join(家, 名)):
            return os.path.join(家, 名)
    return os.path.join(家, "Desktop")


# ---------------------------------------------------------------- Windows

def 建lnk(桌面, 名字, 目标, 参数, 工作目录, 图标):
    ps = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}');"
        "$s.TargetPath='{t}';"
        "$s.Arguments='{a}';"
        "$s.WorkingDirectory='{w}';"
        "$s.IconLocation='{i}';"
        "$s.Description='幼雅（zwyy）中文编程语言';"
        "$s.Save()"
    ).format(
        lnk=os.path.join(桌面, 名字 + ".lnk").replace("'", "''"),
        t=目标.replace("'", "''"),
        a=参数.replace("'", "''"),
        w=工作目录.replace("'", "''"),
        i=(图标 or 目标).replace("'", "''"),
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                   check=True, capture_output=True)
    print("  已建：" + os.path.join(桌面, 名字 + ".lnk"))


# ---------------------------------------------------------------- Linux / macOS

def _引号(路径):
    """Desktop Entry / shell 里都能用：带空格就给双引号。"""
    if " " in 路径 or "\t" in 路径:
        return '"' + 路径.replace('"', '\\"') + '"'
    return 路径


def 写desktop(目标文件, 名字, 命令, 工作目录, 图标, 终端=False):
    行 = [
        "[Desktop Entry]",
        "Type=Application",
        "Version=1.0",
        "Name=" + 名字,
        "Comment=幼雅（zwyy）中文编程语言",
        "Exec=" + 命令,
        "Path=" + 工作目录,
        "Terminal=" + ("true" if 终端 else "false"),
        "Categories=Development;Education;",
        "StartupNotify=false",
    ]
    if 图标 and 图标.lower().endswith((".png", ".svg", ".xpm")):
        行.append("Icon=" + 图标)
    with open(目标文件, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(行) + "\n")
    os.chmod(目标文件, os.stat(目标文件).st_mode | stat.S_IXUSR)
    # GNOME 桌面要打上「可信」标记才肯双击运行（失败不影响）
    try:
        subprocess.run(["gio", "set", 目标文件, "metadata::trusted", "true"],
                       capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass


def 写command(目标文件, 解释器, 脚本):
    脚本行 = "#!/bin/sh\nexec %s %s\n" % (_引号(解释器), _引号(脚本))
    with open(目标文件, "w", encoding="utf-8", newline="\n") as f:
        f.write(脚本行)
    os.chmod(目标文件, 0o755)


def 建posix(桌面, 根, 解释器, IDE, 图标):
    if sys.platform == "darwin":
        if IDE:
            文件 = os.path.join(桌面, "幼雅IDE.command")
            写command(文件, 解释器, IDE)
            print("  已建：" + 文件)
        sh = os.path.join(根, "幼雅.sh")
        if os.path.exists(sh):
            文件 = os.path.join(桌面, "幼雅（终端）.command")
            写command(文件, "/bin/sh", sh)
            print("  已建：" + 文件)
        return

    应用目录 = os.path.join(os.path.expanduser("~"), ".local", "share", "applications")
    os.makedirs(应用目录, exist_ok=True)
    sh = os.path.join(根, "幼雅.sh")

    if IDE:
        命令 = "%s %s" % (_引号(解释器), _引号(IDE))
        for 目录 in (桌面, 应用目录):
            if not os.path.isdir(目录):
                continue
            文件 = os.path.join(目录, "幼雅IDE.desktop")
            写desktop(文件, "幼雅IDE", 命令, os.path.dirname(IDE), 图标)
            print("  已建：" + 文件)

    if os.path.exists(sh):
        命令 = "%s %s" % (_引号("/bin/sh"), _引号(sh))
        for 目录 in (桌面, 应用目录):
            if not os.path.isdir(目录):
                continue
            文件 = os.path.join(目录, "幼雅（终端）.desktop")
            写desktop(文件, "幼雅（终端）", 命令, 根, 图标, 终端=True)
            print("  已建：" + 文件)


# ---------------------------------------------------------------- 主流程

def 主():
    根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    桌面 = 找桌面()
    if not os.path.isdir(桌面):
        try:
            os.makedirs(桌面, exist_ok=True)
        except OSError as e:
            print("桌面目录建不出来：" + 桌面 + f"（{e}）")
            return 1

    解释器 = 找解释器(根)
    IDE = 找IDE(根)
    图标 = 找图标(根)

    print("桌面：" + 桌面)
    if os.name == "nt":
        if IDE:
            建lnk(桌面, "幼雅IDE", 解释器, '"%s"' % IDE, os.path.dirname(IDE), 图标)
        else:
            print("  [!] 没找到 IDE/*.pyw，跳过 IDE 快捷方式")
        bat = os.path.join(根, "幼雅.bat")
        if os.path.exists(bat):
            建lnk(桌面, "幼雅（终端）", bat, "", 根, 图标)
    else:
        if not IDE:
            print("  [!] 没找到 IDE/*.pyw，跳过 IDE 图标")
        建posix(桌面, 根, 解释器, IDE, 图标)

    print("完事。双击桌面图标即可开始。")
    if os.name == "nt":
        print("第一次打开 IDE 若提示选打开方式，选它自带的即可。")
    elif sys.platform.startswith("linux"):
        print("有的桌面环境第一次双击会问「是否信任」，选「信任并启动」即可。")
    return 0


if __name__ == "__main__":
    sys.exit(主())
