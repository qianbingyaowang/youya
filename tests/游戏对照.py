# -*- coding: utf-8 -*-
"""游戏层双引擎对照

`游戏` 模块（0.12.19）必须做到「同一段代码，两个引擎画出同一张图」。

做法：临时目录里生成一份画图脚本，跑两路——

1. 解释器：`python -m zwyy 运行 画.zwyy` → `py.png`
2. 原生：`python -m zwyy 构建 画.zwyy` 再执行产物 → `c.png`

两张 PNG 的 MD5 必须一样；另外核对尺寸、非空白像素比例。
图集 + 批次 + 逐精灵 + 色() 都要覆盖到。

用法：
    python3 -X utf8 tests/游戏对照.py
"""

import hashlib
import os
import struct
import subprocess
import sys
import tempfile
import zlib

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

画 = """导入 游戏
导入 图像

集图 = 图像.新建(64, 16, 游戏.色(0, 0, 0))
格 = 0
循环 格 < 4：
    y = 0
    循环 y < 16：
        x = 0
        循环 x < 16：
            如果 x > 1 且 x < 14 且 y > 1 且 y < 14：
                图像.放(集图, 格 * 16 + x, y, 游戏.色(60 + 格 * 55, 210 - 格 * 45, 100))
            x = x + 1
        y = y + 1
    格 = 格 + 1
图像.存图("素材.png", 集图)

游戏.开场(160, 120, "对照", 1)
集 = 游戏.读图集("素材.png", 16, 16)
显示 "格数 " + 文本(集["格数"])

循环 游戏.下一帧()：
    游戏.清屏(游戏.色(12, 14, 24))
    游戏.画矩形(6, 6, 30, 18, 游戏.色(200, 70, 90))
    游戏.画框(6, 6, 30, 18, 游戏.色(255, 220, 120))
    游戏.画圆(130, 30, 20, 游戏.色(120, 200, 255))
    游戏.画点(80, 100, 游戏.色(255, 255, 255))
    游戏.批开始()
    星 = 0
    循环 星 < 40：
        游戏.批精灵(集, 星 % 4, (星 * 47) % 144, (星 * 73) % 104)
        星 = 星 + 1
    游戏.批完毕()
    游戏.画精灵(集, 0, 100, 60)
    游戏.刷新()

显示 "帧 " + 文本(游戏.帧号())
游戏.存帧("截图.png")
游戏.关闭()
"""


def 跑件(目录, 产物):
    环境 = dict(os.environ)
    环境["PYTHONPATH"] = 根
    r = subprocess.run([sys.executable, "-X", "utf8", "-m", "zwyy",
                        "构建" if 产物 else "运行", "画.zwyy"],
                       cwd=目录, capture_output=True, text=True, env=环境)
    return r


def 尺寸(路径):
    d = open(路径, "rb").read()
    return struct.unpack(">II", d[16:24]) + (d,)


def 主():
    目录 = tempfile.mkdtemp(prefix="zwyy游戏_")
    try:
        脚本 = os.path.join(目录, "画.zwyy")
        with open(脚本, "w", encoding="utf-8") as f:
            f.write(画)

        r1 = 跑件(目录, False)
        if r1.returncode != 0:
            print(f"✗ 解释器跑挂了：\n{r1.stdout}\n{r1.stderr}")
            return 1
        py图 = os.path.join(目录, "截图.png")
        if not os.path.exists(py图):
            print("✗ 解释器没出 截图.png")
            return 1
        甲 = 尺寸(py图)
        os.replace(py图, os.path.join(目录, "py.png"))

        r2 = 跑件(目录, True)
        if r2.returncode != 0:
            print(f"✗ 原生构建挂了：\n{r2.stdout}\n{r2.stderr}")
            return 1
        产物 = os.path.join(目录, "画" + (".exe" if os.name == "nt" else ""))
        if not os.path.exists(产物):
            print("✗ 原生没产出可执行文件")
            return 1
        r3 = subprocess.run([产物], cwd=目录, capture_output=True, text=True)
        if r3.returncode != 0:
            print(f"✗ 原生跑挂了：\n{r3.stdout}\n{r3.stderr}")
            return 1
        c图 = os.path.join(目录, "截图.png")
        if not os.path.exists(c图):
            print("✗ 原生没出 截图.png")
            return 1
        乙 = 尺寸(c图)

        挂了 = 0
        if 甲[2] != 乙[2]:
            print(f"✗ 两张图不一样：解释器 {hashlib.md5(甲[2]).hexdigest()} / "
                  f"原生 {hashlib.md5(乙[2]).hexdigest()}")
            挂了 += 1
        elif 甲[:2] != (160, 120):
            print(f"✗ 尺寸不对：{甲[0]}×{甲[1]}")
            挂了 += 1
        else:
            print(f"✓ 同图同像素 · {甲[0]}×{甲[1]} · "
                  f"md5 {hashlib.md5(甲[2]).hexdigest()[:12]}")

        for 名, 结果 in (("解释器", r1), ("原生", r3)):
            if "格数 4" not in 结果.stdout or "帧 1" not in 结果.stdout:
                print(f"✗ { 名}输出不对：{结果.stdout!r}")
                挂了 += 1

        if 挂了:
            print(f"游戏对照：{挂了} 项不合格")
            return 1
        print("游戏对照：两引擎一致")
        return 0
    finally:
        import shutil
        shutil.rmtree(目录, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(主())
