# -*- coding: utf-8 -*-
"""从 帮助 表生成《AI知识包》的附录章节。

知识包正文（§0–§11）是手写的；§12 附录必须与语言实现同源，所以每次改了
标准库就重跑一遍：

    python tools\\生成知识包.py

它只重写 `## 12. 附录` 之后的全部内容，前面的手写部分原样保留。
"""

import io
import os
import sys

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

from zwyy import 帮助  # noqa: E402

知识包 = os.path.join(根, "文档", "AI知识包.md")
分界 = "## 12. 附录：标准库成员逐条速查（自动生成）"
说明 = """
> 下面由 `tools\\生成知识包.py` 从 `帮助` 表直接生成，和语言实现同源，别手改。
> 每行格式：`名字`（类别）— 用法 ｜ 一句话。想细看就 `帮助 名字`。
"""


def 生成():
    表 = 帮助.全部()
    行们 = {}
    for 名, 条 in 表.items():
        类别 = 条.get("类别", "") or "其他"
        用法 = (条.get("用法", "") or "").replace("\n", " ")
        一句 = (条.get("一句", "") or "").replace("\n", " ")
        行们.setdefault(类别, []).append((名, 用法, 一句))

    次序 = ["内置函数", "关键字"] + sorted(k for k in 行们 if k not in ("内置函数", "关键字"))
    块 = [说明]
    for 类别 in 次序:
        项们 = sorted(行们.get(类别, []))
        if not 项们:
            continue
        块.append(f"\n### {类别}（{len(项们)}）\n")
        for 名, 用法, 一句 in 项们:
            块.append(f"- `{名}` — {用法} ｜ {一句}")
    return "\n".join(块) + "\n"


def main():
    原文 = io.open(知识包, encoding="utf-8").read()
    位置 = 原文.find(分界)
    if 位置 < 0:
        raise SystemExit(f"知识包里找不到分界行：{分界}")
    前 = 原文[:位置 + len(分界)]
    新 = 前 + "\n" + 生成()
    io.open(知识包, "w", encoding="utf-8").write(新)
    print(f"知识包附录已重写：{len(新)} 字")


if __name__ == "__main__":
    main()
