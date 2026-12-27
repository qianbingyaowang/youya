# -*- coding: utf-8 -*-
"""查文档里提到的 `模块.成员` 到底存不存在 —— 防"教一个不存在的 API"。

起因：`文件.打开读取` 这个 API **从来没实现过**，却同时出现在教程、速查、知识包里，
读者照着写必然运行时报错。人能记错，机器不会。

扫两份公开文档 + 知识包，把 `模块.成员` 逐个拿去 `帮助` 表里点名；`错` / `片段` 段
跳过（那两段本来就在讲错的写法）。

用法：
    python tools/检查文档API.py
    python tools/检查文档API.py -v     # 连"查过多少处"一起打
"""
import io
import os
import re
import sys

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

from zwyy import 帮助  # noqa: E402

文档们 = ["幼雅完全教程.md", "语法速查.md", "AI知识包.md"]

模块们 = sorted({v["类别"].split("·", 1)[1].strip() for v in 帮助.全部().values()
               if v.get("类别", "").startswith("标准库 · ")})
提到 = re.compile("(%s)[.．]([\\u4e00-\\u9fa5][\\u4e00-\\u9fa5A-Za-z0-9_]*)" % "|".join(模块们))
跳过的标注 = {"错", "片段"}


def 扫(路径):
    """返回 [(行号, 模块.成员)]，跳过 错 / 片段 段。"""
    出 = []
    段标注 = None          # None = 正文
    for 号, 行 in enumerate(io.open(路径, encoding="utf-8").read().split("\n"), 1):
        去 = 行.strip()
        if 去.startswith("```"):
            if 段标注 is None:
                标 = 去[3:].strip().replace("，", " ").replace(",", " ")
                段标注 = set(x for x in 标.split() if x)
            else:
                段标注 = None
            continue
        if 段标注 is not None and (段标注 & 跳过的标注):
            continue
        for m in 提到.finditer(行):
            出.append((号, m.group(1) + "." + m.group(2)))
    return 出


def main():
    详细 = "-v" in sys.argv or "--详细" in sys.argv
    已知 = set(帮助.全部())
    坏 = []
    总 = 0
    for 名 in 文档们:
        路 = os.path.join(根, "文档", 名)
        if not os.path.exists(路):
            continue
        处们 = 扫(路)
        总 += len(处们)
        for 号, 全名 in 处们:
            if 全名 not in 已知:
                坏.append("%s:%d → `%s`（%s 里没有这个成员）"
                          % (名, 号, 全名, 全名.split(".")[0]))

    去重 = []
    for 条 in 坏:
        if 条 not in 去重:
            去重.append(条)
    坏 = 去重

    print("扫了 %d 处 `模块.成员` 引用（%s）" % (总, "、".join(模块们)))
    if 坏:
        print("\n有 %d 处提到的 API 不存在：" % len(坏))
        for 条 in 坏:
            print("  · " + 条)
        return 1
    print("全部对得上。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
