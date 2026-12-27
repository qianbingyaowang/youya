# -*- coding: utf-8 -*-
"""给《AI知识包》做体检 —— 它是 IDE 里 AI 助手的底稿，错了会教坏模型。

查四件事：

1. **§7 的库表跟 `帮助` 表对不对得上**：模块名、成员名，多写漏写都算错。
2. **每段 ```zwyy 代码块都得过 `幼雅 检查`**（要窗口 / 要钥匙 / 是清单文件的标 `片段` 跳过）。
3. **开头那句版本号**跟 `zwyy.版本` 一致。
4. **标题里的数字**（16 个模块、98 个库、24 处反例）跟实况一致。

用法：
    python tools/检查知识包.py
    python tools/检查知识包.py -v
"""
import io
import os
import re
import sys

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

from zwyy import 版本                                    # noqa: E402
from zwyy import 帮助                                    # noqa: E402
from tools.检查教程示例 import 读块, 查一块, 库目录        # noqa: E402

知识包 = os.path.join(根, "文档", "AI知识包.md")
表行 = re.compile(r"^\|\s*`([^`]+)`\s*\|[^|]*\|([^|]*)\|")


def 真库():
    """{模块名: set(成员名)}，取自 帮助 表里的「标准库 · X」。"""
    出 = {}
    for 名, 条 in 帮助.全部().items():
        类 = 条.get("类别", "")
        if not 类.startswith("标准库 · "):
            continue
        模块 = 类.split("·", 1)[1].strip()
        成员 = 名.split(".", 1)[-1]
        出.setdefault(模块, set()).add(成员)
    return 出


def 文档库(文):
    """从 §7 那张表里读 {模块名: set(成员名)}。"""
    出 = {}
    for 行 in 文.splitlines():
        m = 表行.match(行.strip())
        if not m:
            continue
        模块, 成员文 = m.group(1).strip(), m.group(2)
        名们 = {x for x in re.split(r"[、,\s]+", 成员文.strip()) if x}
        出[模块] = 名们
    return 出


def main():
    详细 = "-v" in sys.argv or "--详细" in sys.argv
    文 = io.open(知识包, encoding="utf-8").read()
    问题 = []

    # 1. 库表
    真, 记 = 真库(), 文档库(文)
    if len(真) != len(记):
        问题.append("§7 表里写了 %d 个模块，实现里是 %d 个：%s"
                  % (len(记), len(真), "、".join(sorted(set(真) ^ set(记)))))
    for 模块 in sorted(set(真) & set(记)):
        多 = 记[模块] - 真[模块]
        漏 = 真[模块] - 记[模块]
        if 多:
            问题.append("%s 表里多写了：%s" % (模块, "、".join(sorted(多))))
        if 漏:
            问题.append("%s 表里漏了：%s" % (模块, "、".join(sorted(漏))))
    if 详细:
        print("库表：文档 %d 个模块 / 实现 %d 个模块" % (len(记), len(真)))

    # 2. 版本号
    m = re.search(r"^> 版本：幼雅 (\d+\.\d+\.\d+)", 文, re.M)
    if not m:
        问题.append("开头没有「> 版本：幼雅 x.y.z」这一行")
    elif m.group(1) != 版本:
        问题.append("版本行写的是 %s，实现是 %s" % (m.group(1), 版本))
    elif 详细:
        print("版本行：%s" % 版本)

    # 3. 标题里的数字
    m = re.search(r"^## 7\. 标准库（(\d+) 个", 文, re.M)
    if m and int(m.group(1)) != len(真):
        问题.append("§7 标题写 %s 个模块，实现是 %d 个" % (m.group(1), len(真)))
    m = re.search(r"最?容易写错的 (\d+) 处", 文)
    if m:
        应 = len(re.findall(r"^\| \d+ \|", 文, re.M))
        if int(m.group(1)) != 应:
            问题.append("§10 标题写 %s 处，表里实际 %d 行" % (m.group(1), 应))
        反例数 = 应
    else:
        反例数 = 0
    m = re.search(r"（(\d+) 个，抄自", 文)
    if m:
        真库数 = len([f for f in os.listdir(库目录)
                     if f.endswith(".zwyy") and not f.endswith(".帮助.zwyy")
                     and not f.startswith(("自检", "自测", "例_"))])
        if int(m.group(1)) != 真库数:
            问题.append("生态库名单写 %s 个，目录里实际 %d 个" % (m.group(1), 真库数))
        if 详细:
            print("生态库：名单 %s 个 / 目录 %d 个" % (m.group(1), 真库数))

    # 4. 代码块
    块们 = 读块(知识包)
    过 = 挂 = 跳 = 0
    for 序, (行号, 标注, 代码) in enumerate(块们, 1):
        好, 细 = 查一块(标注, 代码, 序)
        if 好 is None:
            跳 += 1
            continue
        if 好:
            过 += 1
            continue
        挂 += 1
        问题.append("第 %d 行的代码块过不了 `检查`：%s" % (行号, (细 or [""])[0].strip()))
    if 详细:
        print("代码块：%d 过 · %d 挂 · %d 跳过（共 %d 块）" % (过, 挂, 跳, len(块们)))

    print("")
    if 问题:
        print("《AI知识包》有 %d 处对不上：" % len(问题))
        for 条 in 问题:
            print("  · " + 条)
        return 1
    print("《AI知识包》对得上：%d 个模块 / %d 个生态库 / %d 处反例 / %d 段代码（%d 段跑检查、%d 段跳过）"
          % (len(真), 真库数 if m else 0, 反例数, len(块们), 过, 跳))
    return 0


if __name__ == "__main__":
    sys.exit(main())
