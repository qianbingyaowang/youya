# -*- coding: utf-8 -*-
"""在桌面创建幼雅的两个快捷方式（免安装包用）。

用法：
    python tools/make_shortcut.py            # 建到当前用户桌面
    python tools/make_shortcut.py <目录>      # 建到指定目录（自测用）

优先用包内自带的 python\\pythonw.exe，没有就退回当前解释器。
"""

import glob
import os
import subprocess
import sys


def 找解释器(根):
    候选 = [os.path.join(根, "python", "pythonw.exe"), os.path.join(根, "python", "python.exe")]
    for p in 候选:
        if os.path.exists(p):
            return p
    return sys.executable


def 找IDE(根):
    名单 = glob.glob(os.path.join(根, "IDE", "*.pyw"))
    return 名单[0] if 名单 else None


def 找图标(根):
    名单 = glob.glob(os.path.join(根, "IDE", "*.ico"))
    return 名单[0] if 名单 else ""


def 建(桌面, 名字, 目标, 参数, 工作目录, 图标):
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
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, capture_output=True)
    print("  已建：" + os.path.join(桌面, 名字 + ".lnk"))


def 主():
    根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    桌面 = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.expanduser("~"), "Desktop")
    if not os.path.isdir(桌面):
        print("找不到桌面目录：" + 桌面)
        return 1

    解释器 = 找解释器(根)
    IDE = 找IDE(根)
    图标 = 找图标(根)

    print("桌面：" + 桌面)
    if IDE:
        建(桌面, "幼雅IDE", 解释器, '"%s"' % IDE, os.path.dirname(IDE), 图标)
    else:
        print("  [!] 没找到 IDE/*.pyw，跳过 IDE 快捷方式")

    bat = os.path.join(根, "幼雅.bat")
    if os.path.exists(bat):
        建(桌面, "幼雅（终端）", bat, "", 根, 图标)

    print("完事。双击桌面图标即可开始；第一次打开 IDE 若提示选打开方式，选它自带的即可。")
    return 0


if __name__ == "__main__":
    sys.exit(主())
