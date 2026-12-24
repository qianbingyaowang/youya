# -*- coding: utf-8 -*-
"""幼雅教学 AI · 语料工厂（M1）

只用幼雅自己的资产造训练语料，不外接任何模型：

    补全.jsonl      —— 好代码切成「前文 / 后文」，教模型接着往下写
    修复.jsonl      —— 把好代码改坏一处（缺冒号 / 中文比较符 / 文本加数字），
                       再给出「坏 → 好」的修法对
    讲错.jsonl      —— 坏代码真跑一遍，把幼雅的报错渲染（幼儿档）当讲解样本

每条样本都被幼雅自己验过：坏代码必须真失败、好代码必须真通过。
加工不了的一律不进语料（宁缺毋滥）。

用法：
    python 教学AI\\语料工厂.py              # 全量生成到 教学AI\\数据\\
    python 教学AI\\语料工厂.py --上限 200    # 只造 200 组，先看效果
    python 教学AI\\语料工厂.py --只看        # 只打印统计，不写文件
"""
import argparse
import io
import json
import os
import random
import re
import subprocess
import sys
import tempfile

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

数据目录 = os.path.join(根, "教学AI", "数据")
Python = sys.executable
围栏 = re.compile(r"^```zwyy([^\n]*)$")
结束围栏 = re.compile(r"^```\s*$")

# 跳过这些标注的教程块：开窗口 / 连网 / 出声 / 要钥匙 / 多文件
跳过标注 = ("片段", "多文件")


# ---------------------------------------------------------------- 取原料

def 读教程块(路径=None):
    """从《幼雅完全教程》里取能真跑的代码块：[(来源, 代码)]。"""
    路径 = 路径 or os.path.join(根, "文档", "幼雅完全教程.md")
    行们 = io.open(路径, encoding="utf-8").read().splitlines()
    块们 = []
    i = 0
    while i < len(行们):
        m = 围栏.match(行们[i])
        if not m:
            i += 1
            continue
        标注 = m.group(1).strip()
        起 = i + 1
        代码行 = []
        i += 1
        while i < len(行们) and not 结束围栏.match(行们[i]):
            代码行.append(行们[i])
            i += 1
        代码 = "\n".join(代码行) + "\n"
        i += 1
        if any(词 in 标注 for 词 in 跳过标注):
            continue
        if "错" in 标注:
            continue  # 故意写错的块不进「好代码」池
        if "片段" in 标注:
            continue
        块们.append(("教程 第%d行" % 起, 代码))
    return 块们


def 读示例():
    """从 示例/ 目录取整份文件：[(来源, 代码)]。"""
    目录 = os.path.join(根, "示例")
    们 = []
    for 名 in sorted(os.listdir(目录)):
        if not 名.endswith(".zwyy"):
            continue
        路径 = os.path.join(目录, 名)
        代码 = io.open(路径, encoding="utf-8").read()
        if "声明\npy" in 代码 or "声明\r\npy" in 代码:
            continue  # py 段的示例要 Python 环境，语料里先不收
        们.append(("示例/" + 名, 代码))
    return 们


def 读帮助():
    """从帮助系统取「一句说明 + 示例」：[(来源, 说明, 示例代码)]。"""
    try:
        from zwyy import 帮助
    except Exception:
        return []
    们 = []
    表 = 帮助.全部() if callable(getattr(帮助, "全部", None)) else getattr(帮助, "内置", {})
    for 名, 条 in 表.items():
        if not isinstance(条, dict):
            continue
        示例 = (条.get("示例") or "").strip("\n")
        if not 示例.strip():
            continue
        if "py" in 示例 or "界面" in 示例 or "网络" in 示例 or "声音" in 示例:
            continue
        们.append(("帮助/" + str(名), 条.get("一句") or 条.get("用法") or "", 示例 + "\n"))
    return 们


# ---------------------------------------------------------------- 判卷

def 跑幼雅(代码, 档位=None):
    """在临时目录里真跑一遍：返回 (退出码, stdout, stderr, 临时目录)。"""
    目录 = tempfile.mkdtemp(prefix="yl_")
    路径 = os.path.join(目录, "样本.zwyy")
    源 = (("特殊声明 %s\n\n" % 档位) if 档位 else "") + 代码
    io.open(路径, "w", encoding="utf-8").write(源)
    try:
        r = subprocess.run([Python, "-X", "utf8", "-m", "zwyy", "运行", 路径],
                           cwd=根, capture_output=True, text=True, input="",
                           encoding="utf-8", errors="replace", timeout=30)
        码, 出, 错流 = r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired:
        码, 出, 错流 = 999, "", "超时"
    # 收尾清场
    try:
        os.remove(路径)
        os.rmdir(目录)
    except OSError:
        pass
    return 码, 出, 错流


def 洗路径(文本, 目录):
    """把临时目录里的绝对路径换成「样本.zwyy」，语料里不能留一次性路径。"""
    文本 = 文本.replace(目录, "")
    文本 = re.sub(r"[A-Za-z]:\\[^\s，。、）」]+样本\.zwyy", "样本.zwyy", 文本)
    return re.sub(r"/[^\s，。、）」]*样本\.zwyy", "样本.zwyy", 文本)


# ---------------------------------------------------------------- 造坏样本

def 改坏一(代码):
    """把好代码改坏一处，返回 [(毛病, 坏代码)]。只做三类最常见的新手坑。"""
    行们 = 代码.splitlines()
    产出 = []

    # 1) 删掉第一个块头的冒号（如果/循环/定义/试错 …）
    头 = re.compile(r"^(\s*)(如果|循环|定义|试错|使用|遍历|情形)\b.*：\s*$")
    for i, 行 in enumerate(行们):
        m = 头.match(行)
        if m:
            坏 = list(行们)
            坏[i] = 行.rstrip()[:-1]  # 去掉全角冒号
            产出.append(("缺冒号", "\n".join(坏) + "\n"))
            break

    # 2) 把半角比较符写成中文
    for i, 行 in enumerate(行们):
        if " > " in 行 or " < " in 行:
            坏 = list(行们)
            坏[i] = 行.replace(" > ", " 大于 ").replace(" < ", " 小于 ")
            产出.append(("中文比较符", "\n".join(坏) + "\n"))
            break

    # 3) 在末尾来一句「文本 + 数字」
    if 行们:
        产出.append(("文本加数字", "\n".join(行们) + '\n错 = "文本" + 1\n'))

    return 产出


# ---------------------------------------------------------------- 三路产出

def 造补全(好块们, 上限):
    """好代码切前/后文：前文 1~3 行，后文到结尾（最多 12 行）。"""
    们 = []
    for 来源, 代码 in 好块们:
        行们 = [行 for 行 in 代码.splitlines() if 行.strip()]
        if len(行们) < 3:
            continue
        切点 = random.randint(1, min(3, len(行们) - 1))
        前文 = "\n".join(行们[:切点]) + "\n"
        后文 = "\n".join(行们[切点:切点 + 12]) + "\n"
        们.append({"任务": "补全", "来源": 来源, "前文": 前文, "后文": 后文})
        if len(们) >= 上限:
            break
    return 们


def 造修复与讲错(好块们, 上限, 档位="幼儿"):
    """坏代码必须真失败，好代码必须真通过；不合格的整组丢弃。"""
    修复们, 讲错们 = [], []
    试过 = 0
    for 来源, 代码 in 好块们:
        if len(修复们) >= 上限:
            break
        码, 出, 错流 = 跑幼雅(代码)
        if 码 != 0:
            continue  # 好代码自己都跑不过（要环境/文件），不当语料
        for 毛病, 坏代码 in 改坏一(代码):
            试过 += 1
            坏码, 坏出, 坏错流 = 跑幼雅(坏代码)
            if 坏码 == 0:
                continue  # 没真坏，不算样本
            修复们.append({"任务": "修复", "来源": 来源, "毛病": 毛病,
                          "坏代码": 坏代码, "好代码": 代码})
            _, _, 讲解流 = 跑幼雅(坏代码, 档位=档位)
            讲错们.append({"任务": "讲错", "来源": 来源, "毛病": 毛病, "档位": 档位,
                          "源码": 坏代码, "讲解": 洗路径(讲解流.strip(), "")})
    return 修复们, 讲错们, 试过


# ---------------------------------------------------------------- 入口

def main():
    ap = argparse.ArgumentParser(description="幼雅教学 AI 语料工厂")
    ap.add_argument("--上限", type=int, default=400, help="每类最多造多少条")
    ap.add_argument("--只看", action="store_true", help="只统计，不写文件")
    args = ap.parse_args()

    random.seed(20261223)
    教程块 = 读教程块()
    示例块 = 读示例()
    帮助条 = 读帮助()
    好块们 = 教程块 + 示例块 + [(来源, 代码) for 来源, _说, 代码 in 帮助条]
    print("原料：教程 %d 块 · 示例 %d 份 · 帮助 %d 条"
          % (len(教程块), len(示例块), len(帮助条)))

    补全 = 造补全(好块们, args.上限)
    修复, 讲错, 试过 = 造修复与讲错(好块们, args.上限)
    print("产出：补全 %d · 修复 %d · 讲错 %d（改坏尝试 %d 次）"
          % (len(补全), len(修复), len(讲错), 试过))

    统计 = {"原料": {"教程块": len(教程块), "示例": len(示例块), "帮助": len(帮助条)},
            "产出": {"补全": len(补全), "修复": len(修复), "讲错": len(讲错)},
            "改坏尝试": 试过}
    if 修复:
        毛病计数 = {}
        for 条 in 修复:
            毛病计数[条["毛病"]] = 毛病计数.get(条["毛病"], 0) + 1
        统计["按毛病"] = 毛病计数
        print("按毛病：", 毛病计数)

    if args.只看:
        return 0

    os.makedirs(数据目录, exist_ok=True)
    for 名, 条们 in (("补全", 补全), ("修复", 修复), ("讲错", 讲错)):
        路径 = os.path.join(数据目录, 名 + ".jsonl")
        with io.open(路径, "w", encoding="utf-8", newline="\n") as f:
            for 条 in 条们:
                f.write(json.dumps(条, ensure_ascii=False) + "\n")
        print("写出", 路径, len(条们), "条")
    io.open(os.path.join(数据目录, "统计.json"), "w", encoding="utf-8", newline="\n").write(
        json.dumps(统计, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
