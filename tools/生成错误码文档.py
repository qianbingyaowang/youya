# -*- coding: utf-8 -*-
"""把 `zwyy/错误.py` 里的码表刷成 `文档/错误码.md`。

为什么要生成而不是手写：手写的文档一定会跟代码漂，漂了以后用户照着码查，
查到的是旧说明，比没有文档更坏。所以这张表只允许有一个来源。

    python3 -X utf8 tools/生成错误码文档.py          # 写文件
    python3 -X utf8 tools/生成错误码文档.py --查      # 只比对，不写（CI 用）
"""
import os
import sys

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

from zwyy.错误 import 码条目, 码段            # noqa: E402

段说明 = [
    ("ZY1xxx", "词法", "符号、引号、缩进这一层就没读通"),
    ("ZY2xxx", "语法", "读通了，但句子结构不是幼雅要的"),
    ("ZY3xxx", "类型", "结构对，类型对不上（含 ZY31xx 名称问题）"),
    ("ZY4xxx", "导入与包", "找不到模块、循环导入、版本冲突"),
    ("ZY5xxx", "运行", "跑到一半出事（越界、除零、断言）"),
    ("ZY6xxx", "还没做到", "幼雅或 C 后端还不支持，提示里一定有绕法"),
    ("ZY9xxx", "其它", "没归类到的兜底"),
]


def 生成():
    行们 = []
    行们.append("# 幼雅错误码表")
    行们.append("")
    行们.append("> 本文件由 `tools/生成错误码文档.py` 从 `zwyy/错误.py` 的 `码条目` 生成，**别手改**。")
    行们.append("> 报错第一行里的 `〔ZYxxxx〕` 就是这里的编号，`帮助 ZYxxxx` 也能查。")
    行们.append("")
    行们.append("## 分段")
    行们.append("")
    行们.append("| 段 | 管什么 | 一句话 |")
    行们.append("| --- | --- | --- |")
    for 段, 名, 说明 in 段说明:
        行们.append(f"| `{段}` | {名} | {说明} |")
    行们.append("")
    行们.append("## 全部编号")
    行们.append("")

    当前类 = None
    for 码, 类别, 词们, 说明 in 码条目:
        if 类别 != 当前类:
            行们.append(f"### {类别}")
            行们.append("")
            行们.append("| 编号 | 什么情况 | 怎么改 |")
            行们.append("| --- | --- | --- |")
            当前类 = 类别
        触发 = "、".join(f"`{w}`" for w in 词们) if 词们 else "（这一类只有一个情况）"
        行们.append(f"| `{码}` | {触发} | {说明} |")
        行们.append("")

    行们.append("## 统称码")
    行们.append("")
    行们.append("具体情况没命中任何一条时，退回这一类的统称码：")
    行们.append("")
    行们.append("| 编号 | 类别 |")
    行们.append("| --- | --- |")
    for 类别, 段 in 码段.items():
        行们.append(f"| `{段}` | {类别} |")
    行们.append("")
    行们.append(f"共 {len(码条目)} 条具体码 + {len(码段)} 条统称码。")
    行们.append("")
    return "\n".join(行们)


def main():
    新 = 生成()
    路 = os.path.join(根, "文档", "错误码.md")
    if "--查" in sys.argv:
        try:
            with open(路, encoding="utf-8") as f:
                旧 = f.read()
        except OSError:
            旧 = None
        if 旧 != 新:
            print("✗ 文档/错误码.md 与码表不一致，跑一次不带 --查 的生成")
            return 1
        print("✓ 错误码文档与码表一致")
        return 0
    with open(路, "w", encoding="utf-8") as f:
        f.write(新)
    print(f"✓ 已写 文档/错误码.md（{len(码条目)} 条具体码）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
