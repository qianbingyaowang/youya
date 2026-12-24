# -*- coding: utf-8 -*-
"""幼雅教学 AI · 准备数据（M2）

把 教学AI\\数据\\*.jsonl 拼成「一条一条的样本」，做字级词表，切成训练用的 bin。

和 M1 的区别（重要）：
- 校验段按**整条样本**留出，不是从长文本尾巴上切。这样校验集里没有训练时见过的句子，
  校验损失才说明「会不会换个题」。
- 蒸馏语料（老师写稿 + 幼雅验证）也一起拼进来。

    python 教学AI\\训练\\准备数据.py
    python 教学AI\\训练\\准备数据.py --校验比例 0.1

产出（都在 教学AI\\训练\\）：词表.json · 训练.bin · 校验.bin · 数据卡.json
只用标准库。
"""
import argparse
import io
import json
import os
import random
import struct
import sys

根 = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, 根)

数据目录 = os.path.join(根, "教学AI", "数据")
本目录 = os.path.join(根, "教学AI", "训练")


def 渲染(源码, 缓存):
    """真跑一遍幼雅（幼儿档），拿到它自己的报错渲染 —— 这是「事实」，模型只负责换说法。"""
    if 源码 in 缓存:
        return 缓存[源码]
    import subprocess
    import tempfile
    目录 = tempfile.mkdtemp(prefix="ys_")
    路 = os.path.join(目录, "样.zwyy")
    io.open(路, "w", encoding="utf-8", newline="\n").write("特殊声明 幼儿\n\n" + 源码)
    try:
        r = subprocess.run([sys.executable, "-X", "utf8", "-m", "zwyy", "运行", 路],
                           cwd=根, capture_output=True, text=True, input="",
                           encoding="utf-8", errors="replace", timeout=30)
        出 = r.stderr or ""
    except Exception:
        出 = ""
    try:
        os.remove(路)
        os.rmdir(目录)
    except OSError:
        pass
    缓存[源码] = 出
    return 出


def 真行(渲染文):
    import re
    for 规 in (r"第\s*(\d+)\s*行", r":(\d+):\d+", r"^\s*(\d+)\s+│"):
        m = re.search(规, 渲染文, re.M)
        if m:
            return int(m.group(1))
    return 0


def 事实(渲染文):
    """只留位置和原因，别把幼雅的整段模板喂给模型。"""
    出 = []
    for 行 in 渲染文.splitlines():
        剥 = 行.strip()
        if ("行" in 剥 and "第" in 剥) or 剥.startswith("·") or 剥.startswith("│"):
            出.append(剥)
    return "\n".join(出[:6])


def 讲错题面(源码, 渲染文):
    """统一的题面：代码 + 出错行 + 幼雅查到的事实。模型不用自己诊断，只负责讲人话。"""
    行 = 真行(渲染文)
    return ("任务：讲讲这段为什么跑不动\n代码：\n%s\n出错行：%s\n幼雅查到的原因：\n%s\n老师：\n"
            % (源码, 行 or "?", 事实(渲染文) or "(没抓到细节)"))


def 取样本():
    """返回 [(种类, 文本)]，每条样本是完整的一段「任务 + 回答」。"""
    样们 = []
    缓存 = {}

    def 读(名):
        路 = os.path.join(数据目录, 名)
        if not os.path.exists(路):
            return []
        return [json.loads(l) for l in io.open(路, encoding="utf-8") if l.strip()]

    for t in 读("补全.jsonl"):
        样们.append(("补全", "任务：接着往下写\n" + t["前文"] + t["后文"]))
    for t in 读("修复.jsonl"):
        样们.append(("修复", "任务：这段代码有毛病（%s），改成能跑的\n%s\n改好以后：\n%s"
                    % (t["毛病"], t["坏代码"], t["好代码"])))
    for t in 读("讲错.jsonl"):
        样们.append(("讲错", 讲错题面(t["源码"], t["讲解"]) + t["讲解"]))
    for t in 读("蒸馏.jsonl"):
        if t["任务"] == "讲错":
            样们.append(("蒸馏讲解", 讲错题面(t["问题"], 渲染(t["问题"], 缓存)) + t["回答"]))
        else:
            样们.append(("蒸馏写题", "任务：%s\n答案：\n%s" % (t["问题"], t["回答"])))
    return 样们


def main():
    ap = argparse.ArgumentParser(description="幼雅教学 AI 准备数据")
    ap.add_argument("--校验比例", type=float, default=0.05)
    args = ap.parse_args()

    try:
        from zwyy.词法 import 关键字集
        关键字 = sorted(关键字集)
    except Exception:
        关键字 = []

    样们 = 取样本()
    if not 样们:
        print("没有语料：先跑 教学AI\\语料工厂.py")
        return 1

    random.seed(20261223)
    random.shuffle(样们)
    切 = max(1, int(len(样们) * args.校验比例))
    校验样 = 样们[:切]
    训练样 = 样们[切:]

    训练文 = "\n\n".join(t for _, t in 训练样) + "\n"
    校验文 = "\n\n".join(t for _, t in 校验样) + "\n"

    字表 = sorted(set(训练文 + 校验文) | set("".join(关键字)))
    编号 = {c: i for i, c in enumerate(字表)}
    训练 = [编号[c] for c in 训练文]
    校验 = [编号[c] for c in 校验文]

    os.makedirs(本目录, exist_ok=True)
    io.open(os.path.join(本目录, "词表.json"), "w", encoding="utf-8", newline="\n").write(
        json.dumps({"字表": 字表, "字数": len(字表), "关键字": 关键字},
                   ensure_ascii=False, indent=1))
    for 名, 码 in (("训练.bin", 训练), ("校验.bin", 校验)):
        with open(os.path.join(本目录, 名), "wb") as f:
            f.write(struct.pack("<%dH" % len(码), *码))

    计 = {}
    for 种, _ in 样们:
        计[种] = 计.get(种, 0) + 1
    卡 = {"样本总数": len(样们), "训练样本": len(训练样), "校验样本": len(校验样),
          "按种类": 计, "训练字": len(训练), "校验字": len(校验), "词表": len(字表)}
    io.open(os.path.join(本目录, "数据卡.json"), "w", encoding="utf-8", newline="\n").write(
        json.dumps(卡, ensure_ascii=False, indent=2))

    # 留出样本单独留一份：讲错类的原文 + 幼雅渲染，给「讲解评测」用（模型训练时没见过）
    留出 = [{"种类": 种, "文本": t} for 种, t in 校验样 if 种 in ("讲错", "蒸馏讲解")]
    io.open(os.path.join(数据目录, "留出讲错.jsonl"), "w", encoding="utf-8", newline="\n").write(
        "\n".join(json.dumps(x, ensure_ascii=False) for x in 留出) + ("\n" if 留出 else ""))

    print("样本 %d 条（训练 %d / 校验 %d）｜ 按种类 %s"
          % (len(样们), len(训练样), len(校验样), 计))
    print("字：训练 %d · 校验 %d ｜ 词表 %d" % (len(训练), len(校验), len(字表)))
    print("20M 模型一轮约 %d 步（批 8 × 窗 512）" % max(1, len(训练) // (8 * 512)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
