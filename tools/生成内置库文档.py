# -*- coding: utf-8 -*-
"""从 zwyy/帮助.py 生成 文档/内置库.md —— 文档永远和 `帮助` 说同一套话。

跑法：`python3 tools/生成内置库文档.py`
"""
import io
import os
import sys

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

from zwyy import 帮助 as H  # noqa: E402

表 = H.全部()
分块 = [
    ("内置函数", "全局直接用，不写库名"),
    ("标准库", "写成 `库.名字`，先 `导入 库`"),
    ("容器方法", "写在值后面：`甲.追加(1)`"),
]

行 = ["# 幼雅内置库手册", "",
      "> 这份文件由 `tools/生成内置库文档.py` 从 `帮助` 系统自动生成，"
      "和你在 IDE 里敲 `帮助 名字` 看到的完全一致。", "",
      f"共 {len(表)} 个名字。想学哪个就查哪个：`帮助 名字`。", ""]

for 类别, 说明 in 分块:
    批 = [(名, 条) for 名, 条 in 表.items() if 条["类别"].startswith(类别)]
    if not 批:
        continue
    行.append(f"## {类别}")
    行.append("")
    行.append(说明)
    行.append("")
    for 名, 条 in 批:
        行.append(f"### `{名}`")
        行.append("")
        行.append(f"- **用法**：`{条['用法']}`")
        行.append(f"- **一句**：{条['一句']}")
        if 条["返回"]:
            行.append(f"- **返回**：`{条['返回']}`")
        if 条["等价"]:
            行.append(f"- **等价**：`{条['等价']}`")
        if 条["示例"]:
            行.append("")
            行.append("```zwyy")
            行.append(条["示例"])
            行.append("```")
            行.append("")
        if 条["提示"]:
            行.append(f"- **提示**：{条['提示']}")
        行.append("")

目标 = os.path.join(根, "文档", "内置库.md")
io.open(目标, "w", encoding="utf-8", newline="").write("\n".join(行))
print(f"写好 {目标}（{len(表)} 个名字，{len(行)} 行）")
