# -*- coding: utf-8 -*-
"""幼雅教学 AI · 讲解评测（M2）

不评代码，评「老师会不会讲」。拿一批模型没见过的错代码，让它现场讲，
再用规则看它讲得像不像话：

    讲到行号了吗？（「第 3 行」）
    给了能照抄的改法吗？（改 / 换成 / 删掉 / 补上 …）
    有没有跑题、说套话、开始乱码？
    字数在 40–600 之间吗？

    python 教学AI\\讲解评测.py --条 20
    python 教学AI\\讲解评测.py --条 20 --温度 0.7 --留出

"--留出" 表示只用校验那 5% 的样本（训练时没见过的），默认就是它。
"""
import argparse
import io
import json
import os
import re
import sys
import time

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(根, "教学AI", "训练"))
sys.path.insert(0, 根)

数据目录 = os.path.join(根, "教学AI", "数据")
结果目录 = os.path.join(根, "教学AI", "结果")

禁止 = ("Python", "python", "作为一个", "抱歉", "别急，你已经做得很好了")


def 判(文):
    """返回 (通过, 理由)。规矩定得死板一点，免得自己骗自己。"""
    if len(文) < 40:
        return False, "太短"
    if len(文) > 600:
        return False, "太长/跑飞"
    for 词 in 禁止:
        if 词 in 文:
            return False, "套话或跑题：%s" % 词
    if not re.search(r"第\s*\d+\s*行", 文) and not re.search(r":\d+:\d+", 文):
        return False, "没讲清第几行"
    if not any(w in 文 for w in ("改", "换", "删", "补", "加上", "写成", "变成")):
        return False, "没给改法"
    # 乱码检测：同一个汉字/字母连续出现 4 次（分隔线 ── 、空格、竖线不算）
    if re.search(r"([\u4e00-\u9fffA-Za-z])\1{3,}", 文):
        return False, "出现连续重复字（开始乱码）"
    怪 = len(re.findall(r"[^\u4e00-\u9fffA-Za-z0-9\s，。、：；！？（）「」“”\-+*/<>=.,:;\"'()\[\]{}_]", 文))
    if 怪 > len(文) * 0.1:
        return False, "怪符号太多"
    return True, ""


def 真错行(渲染):
    """从幼雅自己的报错渲染里抠出「真正出错的行号」。"""
    for 规 in (r"第\s*(\d+)\s*行", r":(\d+):\d+", r"^\s*(\d+)\s+│"):
        m = re.search(规, 渲染, re.M)
        if m:
            return int(m.group(1))
    return 0


def 讲的行(文):
    for 规 in (r"第\s*(\d+)\s*行", r":(\d+):\d+"):
        m = re.search(规, 文)
        if m:
            return int(m.group(1))
    return 0


def 事实(渲染文):
    出 = []
    for 行 in 渲染文.splitlines():
        剥 = 行.strip()
        if ("行" in 剥 and "第" in 剥) or 剥.startswith("·") or 剥.startswith("│"):
            出.append(剥)
    return "\n".join(出[:6])


def 模板讲(源码):
    """对照基线：直接用幼雅自己的幼儿档渲染，看规则模板能拿多少分。"""
    import subprocess
    import tempfile
    目录 = tempfile.mkdtemp(prefix="jp_")
    路 = os.path.join(目录, "样.zwyy")
    io.open(路, "w", encoding="utf-8", newline="\n").write("特殊声明 幼儿\n\n" + 源码)
    r = subprocess.run([sys.executable, "-X", "utf8", "-m", "zwyy", "运行", 路],
                       cwd=根, capture_output=True, text=True, input="",
                       encoding="utf-8", errors="replace", timeout=30)
    try:
        os.remove(路)
        os.rmdir(目录)
    except OSError:
        pass
    return r.stderr


def main():
    ap = argparse.ArgumentParser(description="幼雅教学 AI 讲解评测")
    ap.add_argument("--条", type=int, default=20)
    ap.add_argument("--温度", type=float, default=0.0)
    ap.add_argument("--最多", type=int, default=140)
    ap.add_argument("--模板", action="store_true", help="对照基线：用幼雅自己的报错模板打分")
    ap.add_argument("--模型", default="", help="换别的自有 npz")
    args = ap.parse_args()

    import 推理
    配置, 词表, 权 = 推理.载入(args.模型 or None)
    留出 = os.path.join(数据目录, "留出讲错.jsonl")
    样们 = []
    if os.path.exists(留出):
        for 行 in io.open(留出, encoding="utf-8"):
            if not 行.strip():
                continue
            文 = json.loads(行)["文本"]
            头 = "任务：讲讲这段为什么跑不动\n"
            if 头 in 文 and "\n老师：\n" in 文:
                中 = 文.split(头, 1)[1].split("\n老师：\n", 1)[0]
                if 中.startswith("代码：\n"):
                    中 = 中[len("代码：\n"):]
                if "\n出错行：" in 中:          # 新题面：代码 / 出错行 / 幼雅查到的原因
                    中 = 中.split("\n出错行：", 1)[0]
                样们.append({"源码": 中 + "\n", "来源": "留出"})
    if not 样们:  # 没有留出文件就退回讲错的前若干条（这时是训练集，只能当抽查）
        样们 = [{"源码": json.loads(l)["源码"], "来源": "训练集抽查"}
                for l in io.open(os.path.join(数据目录, "讲错.jsonl"), encoding="utf-8")]
    样们 = 样们[:args.条]

    过 = 0
    严过 = 0
    明细 = []
    起 = time.time()
    for i, 条 in enumerate(样们, 1):
        行对 = True
        渲 = 模板讲(条["源码"])
        真 = 真错行(渲)
        if args.模板:
            文 = 渲
        else:
            提示 = ("任务：讲讲这段为什么跑不动\n代码：\n%s\n出错行：%s\n幼雅查到的原因：\n%s\n老师：\n"
                    % (条["源码"], 真 or "?", 事实(渲) or "(没抓到细节)"))
            文 = 推理.生成(权, 配置, 词表, 提示, 最多=args.最多, 温度=args.温度, 随机种子=i)
        文 = 文.split("任务：")[0].strip()  # 吐出下一题就截掉
        好, 因 = 判(文)
        说 = 讲的行(文)
        if 真 and 说 and 真 != 说:
            行对 = False
        过 += 1 if 好 else 0
        严过 += 1 if (好 and 行对) else 0
        明细.append({"来源": 条["来源"], "过": 好, "理由": 因, "真行": 真, "说行": 说,
                     "行对": 行对, "回答": 文[:300]})
        print(("%d/%d " % (i, len(样们))) + ("过  " if 好 else "挂  " + 因 + "  ")
              + ("" if 行对 else "行号说错(%s≠%s) " % (说, 真))
              + 文[:60].replace("\n", " "))

    率 = 100.0 * 过 / max(1, len(样们))
    严率 = 100.0 * 严过 / max(1, len(样们))
    print("\n讲解通过率 %.1f%%（%d/%d）｜ 严格（行号也要对）%.1f%%（%d/%d）｜ %s ｜ %.1fs"
          % (率, 过, len(样们), 严率, 严过, len(样们),
             "幼雅模板（对照）" if args.模板 else "本地自有模型", time.time() - 起))
    os.makedirs(结果目录, exist_ok=True)
    路 = os.path.join(结果目录, time.strftime("讲解_%Y%m%d_%H%M%S")
                      + ("_模板" if args.模板 else "") + ".json")
    io.open(路, "w", encoding="utf-8", newline="\n").write(json.dumps(
        {"通过率": round(率, 1), "严格通过率": round(严率, 1), "条": len(样们),
         "过": 过, "严过": 严过, "温度": args.温度,
         "模式": "模板" if args.模板 else "模型",
         "配置": 配置, "明细": 明细}, ensure_ascii=False, indent=2))
    print("结果写出", 路)
    return 0


if __name__ == "__main__":
    sys.exit(main())
