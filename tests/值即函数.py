# -*- coding: utf-8 -*-
"""值即函数 / 任意值调实例方法 / 任意值取字段：双引擎必须一致。

这几条是库里（结构 / 迭代 / 缓存 / 韧性 / 符号表 / 打桩 / 表格 / 自检6）
真正依赖的地基，任何一条歪了，那一批库就构建不了。
"""
import os
import subprocess
import sys
import tempfile

源 = r'''
定义 加倍(值：整数) -> 整数：
    返回 值 * 2

定义 合并(甲：文本，乙：文本) -> 文本：
    返回 甲 + "|" + 乙

定义 累加(甲：整数，乙：整数) -> 整数：
    返回 甲 + 乙

定义 走一遍(列：列表<整数>，函：任意) -> 列表<整数>：
    出：列表<整数> = []
    遍历 列 中 项：
        出.追加(函(项))
    返回 出

定义 折一遍(列：列表<整数>，函：任意) -> 整数：
    积 = 0
    遍历 列 中 项：
        积 = 函(积，项)
    返回 积

类 盒子：
    名字：文本 = "盒"
    数：整数 = 0
    标签：列表<文本> = []

    构造（参名：文本 = "盒"，参数：整数 = 0）：
        自身.名字 = 参名
        自身.数 = 参数

    定义 加倍（倍：整数）-> 整数：
        返回 自身.数 * 倍

    属性 描述：文本：
        取：
            返回 "{名字}({数})"

定义 借来加（盒：任意，倍：整数）-> 整数：
    返回 盒.加倍(倍)

定义 借来描述（盒：任意）-> 文本：
    返回 盒.描述

定义 借来读字段（盒：任意）-> 整数：
    返回 盒.数

显示 走一遍([1, 2, 3], 加倍)
显示 折一遍([1, 2, 3, 4], 累加)
拼 = 合并
显示 拼("左", "右")
表：字典<文本，任意> = 【】
表["倍"] = 加倍
显示 表["倍"](9)
盒 = 新 盒子("甲", 7)
显示 借来加(盒，3)
显示 借来描述(盒)
显示 借来读字段(盒)
盒.标签.追加("一")
盒.标签.追加("二")
显示 盒.标签
'''

期望 = """[2，4，6]
10
左|右
18
21
甲(7)
7
[“一”，“二”]"""


def main():
    根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, 根)
    临时 = tempfile.mkdtemp(prefix="zy_fn_")
    路 = os.path.join(临时, "值即函数.zwyy")
    with open(路, "w", encoding="utf-8") as f:
        f.write(源)

    解 = subprocess.run([sys.executable, "-X", "utf8", "-m", "zwyy", "运行", 路],
                        cwd=根, capture_output=True, text=True, encoding="utf-8",
                        errors="replace")
    if 解.returncode != 0:
        print("解释器就没跑通：")
        print((解.stdout or "") + (解.stderr or ""))
        return 1
    解出 = "\n".join(x for x in 解.stdout.strip().splitlines() if x.strip())

    可执行 = os.path.join(临时, "原生" + (".exe" if os.name == "nt" else ""))
    构 = subprocess.run([sys.executable, "-X", "utf8", "-m", "zwyy", "构建", 路,
                         "--输出", 可执行],
                        cwd=根, capture_output=True, text=True, encoding="utf-8",
                        errors="replace")
    if 构.returncode != 0 or not os.path.exists(可执行):
        print("原生构建失败：")
        print((构.stdout or "") + (构.stderr or ""))
        return 1
    原 = subprocess.run([可执行], capture_output=True, text=True, encoding="utf-8",
                        errors="replace")
    原出 = "\n".join(x for x in 原.stdout.strip().splitlines() if x.strip())

    坏 = 0
    if 解出 != 期望:
        坏 += 1
        print("解释器输出不对：")
        print("  期望：\n" + 期望)
        print("  实际：\n" + 解出)
    if 原出 != 期望:
        坏 += 1
        print("原生输出不对：")
        print("  期望：\n" + 期望)
        print("  实际：\n" + 原出)
    if not 坏:
        print("值即函数：两引擎一致，8 条都对")
    return 0 if not 坏 else 1


if __name__ == "__main__":
    sys.exit(main())
