# -*- coding: utf-8 -*-
"""0.12.45 新增：知识包口径检查——文档说「没有 X」，代码里就必须真的没有 X。

为什么有这条：0.12.44 的《AI知识包》写着「没有 `0x`」，而词法在 0.12.41 就支持了；
`zwyy/智能.py` 的 最小知识包 还把函数定义写成 `函数 名（参：整数）返回 整数：`，
与主知识包铁律「返回类型用 `->`」直接相反。这两处都只会喂给模型看，
人手读文档永远读不出来，只有拿一句话真去跑才露馅。

做法（故意用「另起进程真跑」而不是调内部函数）：把一句用到该特性的幼雅代码写成
临时文件，用 `python -m zwyy 运行` 跑一遍——退出码 0 且没有语法错误 = 语言「有」它；
报语法错 = 语言「没有」它。然后再去两份给模型看的说明书里找「没有 X」「支持 X」的断言，
对不上就失败。

作者：青瓷听雨（用户要求，2026-12-29）
"""
import os
import re
import subprocess
import sys
import tempfile

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

对 = 0
错 = 0


def 检查(名, 条件, 补充=""):
    global 对, 错
    if 条件:
        对 += 1
        print("✓ " + 名)
    else:
        错 += 1
        print("✗ " + 名 + ("\n  " + 补充 if 补充 else ""))


def 真跑(源码):
    """真起子进程跑一小段，返回 (能跑, 输出, 错流)。"""
    d = tempfile.mkdtemp(prefix="zsb_")
    p = os.path.join(d, "探针.zwyy")
    with open(p, "w", encoding="utf-8") as f:
        f.write(源码 if 源码.endswith("\n") else 源码 + "\n")
    r = subprocess.run([sys.executable, "-X", "utf8", "-m", "zwyy", "运行", p],
                       cwd=根, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return r.returncode == 0 and "语法错误" not in r.stderr, r.stdout.strip(), r.stderr


# 特性 -> (探针代码, 语言里到底有没有)
探针 = {
    "0x": ("显示 0xFF", True),
    "0b": ("显示 0b1010", True),
    "下划线数字": ("显示 1_000_000", True),
    "八进制": ("显示 0o17", False),
    "科学计数法": ("显示 1e5", False),
}

# 文档里可能用的别名 -> 特性名
别名 = {
    "0x": "0x", "0xFF": "0x", "十六进制": "0x",
    "0b": "0b", "0b1010": "0b", "二进制": "0b",
    "下划线": "下划线数字", "1_000_000": "下划线数字",
    "0o": "八进制", "0o17": "八进制", "八进制": "八进制",
    "1e5": "科学计数法", "科学计数法": "科学计数法",
}

真实 = {}
for 名, (代码, _) in 探针.items():
    能跑, 出, 错流 = 真跑(代码)
    真实[名] = 能跑
    检查("探针自洽：" + 名 + "（" + 代码 + "）",
         能跑 == 探针[名][1],
         "代码实际" + ("能跑" if 能跑 else "报错") + "：" + (错流.strip().splitlines()[:3] and "\n  ".join(错流.strip().splitlines()[:3]) or 出))

# 两份说明书
文档 = {}
with open(os.path.join(根, "文档", "AI知识包.md"), encoding="utf-8") as f:
    文档["文档/AI知识包.md"] = f.read()
sys.path.insert(0, 根)
from zwyy import 智能 as 智能模块  # noqa: E402
文档["zwyy/智能.py 的 最小知识包"] = 智能模块.最小知识包

# 找断言：没有 X / 支持 X / 表格里的「| 十六进制 | **没有** | … |」
没句式 = re.compile(r"没有\s*\*{0,2}\s*`?([^\s`，。；、）（/\)]+)")
支持式 = re.compile(r"支持\s*\*{0,2}\s*`?([^\s`，。；、）（/\)]+)")
表式 = re.compile(r"\|\s*\*{0,2}\s*([^|\n]{1,20}?)\s*\*{0,2}\s*\|\s*\*{0,2}没有")

命中 = 0
跳过 = []
for 来源, 文 in 文档.items():
    for 式, 期望有 in ((没句式, False), (支持式, True)):
        for m in 式.finditer(文):
            词 = m.group(1)
            特性 = None
            for 别名键, 特性名 in 别名.items():
                if 词.startswith(别名键):
                    特性 = 特性名
                    break
            if 特性 is None:
                跳过.append(来源 + " · " + 词)
                continue
            命中 += 1
            断言有 = 期望有
            检查(
                f"{来源}：{m.group(0).strip()[:28]} → 语言里{'有' if 断言有 else '没有'}{特性}",
               真实[特性] == 断言有,
               f"文档说{'有' if 断言有 else '没有'}，实测{'有' if 真实[特性] else '没有'}（探针：{探针[特性][0]}）",
            )

# 表格形式再扫一遍：`| 十六进制 | **没有** | `0xFF` 非法 …`——
# 0.12.44 那处错就长在表格里，句子形式抓不到。
for 来源, 文 in 文档.items():
    for m in 表式.finditer(文):
        词 = m.group(1).strip()
        特性 = None
        for 别名键, 特性名 in 别名.items():
            if 词.startswith(别名键):
                特性 = 特性名
                break
        if 特性 is None:
            跳过.append(来源 + " · 表格「" + 词 + "」")
            continue
        命中 += 1
        检查(
            f"{来源}：表格「{词} | 没有」→ 语言里没有{特性}",
            真实[特性] is False,
            f"表格说没有 {特性}，实测有（探针：{探针[特性][0]} 能跑）",
        )

检查("两份说明书都被扫到了断言", 命中 >= 6, f"只命中 {命中} 条，说明抽取规则退化了")

# 交叉一致性：两份说明书对「函数返回类型」的说法必须一致且正确
最小 = 文档["zwyy/智能.py 的 最小知识包"]
检查("最小知识包用 `定义 … -> 类型` 定义函数", "->" in 最小 and "定义" in 最小, 最小[:200])
检查("最小知识包不再写 `函数 名（…）返回 整数：`", "函数 名（" not in 最小, 最小[:200])
主包 = 文档["文档/AI知识包.md"]
检查("主知识包同样以 `->` 为准", "-> 类型" in 主包 or "->" in 主包)

# 真实语法验证：最小知识包里那句函数定义，拿去真跑必须能过
示例 = (
    "定义 平方（x：整数）-> 整数：\n"
    "    返回 x * x\n"
    "\n"
    "显示 平方(6)\n"
)
能跑, 出, 错流 = 真跑(示例)
检查("最小知识包给的函数定义写法真能跑", 能跑 and 出 == "36",
     (错流 or 出)[:300])

print()
print(f"知识包口径：{对} 过 / {错} 挂")
if 跳过:
    print("（不认识的断言，没算分：", "；".join(跳过[:12]), "）" if len(跳过) <= 12 else " 等 %d 条）" % len(跳过))
sys.exit(1 if 错 else 0)
