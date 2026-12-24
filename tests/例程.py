# -*- coding: utf-8 -*-
"""例程自测（0.12.12）：拿孩子真写过的需求，一份一份验到底。

语料是 `tests/数据/小孩子使用痕迹.txt`（家长原样给的），每条需求都要：
要么给出一份**真能跑**的整份程序，要么老实说做不了 —— 不许糊。

跑：python3 -X utf8 tests/例程.py
"""

import io
import os
import sys

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

from zwyy.例程 import 生成                     # noqa: E402
from zwyy.语法 import 解析                      # noqa: E402
from zwyy.类型检查 import 检查                    # noqa: E402
from zwyy.运行时 import 跑源                     # noqa: E402

通过 = 失败 = 0


def 验(名, 条件, 细节=""):
    global 通过, 失败
    if 条件:
        通过 += 1
        print(f"✓ {名}")
    else:
        失败 += 1
        print(f"✗ {名}  {细节}")


痕迹 = open(os.path.join(根, "tests", "数据", "小孩子使用痕迹.txt"),
            encoding="utf-8").read()
需求们 = [x.strip() for x in 痕迹.split("-----") if x.strip()]

验("痕迹条数是 9 条", len(需求们) == 9, f"实际 {len(需求们)}")

# 每条需求 -> (期望认成什么 或 None, 喂进去的输入, 输出里必须有的)
期望 = [
    ("成年判断", "20\n", "你成年了"),
    ("判奇偶", "8\n", "这是偶数"),
    ("看看是数字还是文字", "abc\n", "这是文字"),
    ("猜数字小游戏", "".join(f"{i}\n" for i in range(1, 101)), "猜对了"),
    ("抽一组号码", "", "你的号码"),
    (None, "", "工程"),
    ("算总价", "苹果\n2\n香蕉\n1\n\n", "一共 13 元"),
    (None, "", "太大"),
    ("随机选一个", "", "今天就选"),
]

for i, (需求, (望名, 输入, 必有)) in enumerate(zip(需求们, 期望), 1):
    名, 码, 说法 = 生成(需求)
    if 望名 is None:
        验(f"[{i}] 做不了的照实说", 码 is None and 必有 in 说法, f"名={名} 说法={说法[:40]}")
        continue
    验(f"[{i}] 认成「{望名}」", 名 == 望名, f"实际 {名}")
    if not 码:
        continue
    树, _ = 解析(码)
    错 = 检查(树, "<例程>", 码)
    验(f"[{i}] 生成的程序检查干净", not 错, 错[0].渲染() if 错 else "")
    旧 = sys.stdin
    sys.stdin = io.StringIO(输入)
    缓 = io.StringIO()
    try:
        跑源(码, "<例程>", 缓)
        输出 = 缓.getvalue()
    except Exception as e:                       # noqa: BLE001
        输出 = f"<抛异常 {type(e).__name__}: {e}>"
    finally:
        sys.stdin = 旧
    验(f"[{i}] 真能跑出结果", 必有 in 输出, f"输出 {输出[-80:]!r}")

print(f"\n例程自测：{通过} 过 / {失败} 挂")
sys.exit(1 if 失败 else 0)
