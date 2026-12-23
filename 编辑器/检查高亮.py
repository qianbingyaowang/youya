# 语法高亮自检：用 Python 正则近似模拟 TextMate 的「最左优先、同级按顺序」扫描，
# 检查一条语句会被着成什么色。它不是 VS Code 本身，但能抓出规则顺序错、串被吃掉这类问题。
# 用法：python 编辑器\检查高亮.py
import json
import os
import re

根 = os.path.dirname(os.path.abspath(__file__))
语法 = json.load(open(os.path.join(根, "幼雅高亮", "syntaxes", "zwyy.tmLanguage.json"), encoding="utf-8"))
仓库 = 语法["repository"]


def 展开(名):
    """把 #include 展开成真正的规则列表。"""
    项 = 仓库[名]
    # 带 match / begin 的规则本身就是一条完整规则（内嵌 Python 段也走这里）
    if "patterns" not in 项 or "match" in 项 or "begin" in 项:
        return [项]
    出 = []
    for p in 项["patterns"]:
        if "include" in p and p["include"].startswith("#"):
            出.extend(展开(p["include"][1:]))
        else:
            出.append(p)
    return 出


规则表 = []
for p in 语法["patterns"]:
    规则表.extend(展开(p["include"][1:]))


def 着色(行):
    出 = []
    pos = 0
    while pos < len(行):
        最佳 = None
        for r in 规则表:
            模式 = r.get("match") or r.get("begin")
            if not 模式:
                continue
            try:
                m = re.compile(模式).search(行, pos)
            except re.error:
                continue
            if m and (最佳 is None or m.start() < 最佳[0].start()):
                最佳 = (m, r)
        if not 最佳:
            出.append((行[pos:], "plain"))
            break
        m, r = 最佳
        if m.start() > pos:
            出.append((行[pos:m.start()], "plain"))
        if "match" in r:
            出.append((m.group(0), r.get("name", "?")))
            pos = m.end()
        else:
            结束 = re.compile(r["end"]).search(行, m.end())
            尾 = 结束.start() if 结束 else len(行)
            出.append((行[m.start():尾] + (结束.group(0) if 结束 else ""), r.get("name", "?")))
            pos = 尾 + (len(结束.group(0)) if 结束 else 0)
    return [x for x in 出 if x[0].strip()]


样例 = [
    "# 这是注释",
    "显示 “生命：{生命}”",
    '显示 “# 井号在串里不是注释”',
    "枚举 形状：",
    "定义 最大值（参数1，参数2）：",
    "循环 a < 5：",
    "遍历 名单 中 名字：",
    "如果 参数1 ＞ 参数2：",
    "自身.半径 = 半径",
    "匹配 形状.圆(2.0)：",
    "声明",
    "py print(\"hi\") end",
    "导入幼雅 room, room_2",
    "导出幼雅 全局",
    'c printf("hi") end',
    "c int main(void) { return 0; } end",
    "    导入幼雅 生命",
    "    导出幼雅 平方（数：整数）-> 整数",
]

for 行 in 样例:
    print("源：", 行)
    for 片段, 作用域 in 着色(行):
        短 = 作用域.split(".")[-1] if 作用域 != "plain" else "—"
        print(f"   {片段!r:28} {短}")
    print()

# c 段里的桥指令（0.9.3）：cBlock 内部第一条规则必须命中整行
内 = 仓库["cBlock"]["patterns"][0]
for 行 in ("    导入幼雅 生命", "  导出幼雅 平方（数：整数）-> 整数", "  int x = 1;"):
    m = re.compile(内["match"]).search(行)
    结果 = 内.get("name") if m else "普通 C（没命中，正确）"
    print("c 段内 " + repr(行.strip()) + " → " + str(结果))
