# -*- coding: utf-8 -*-
"""幼雅教学 AI · 蒸馏（M2 第一步 / 并发版）

别的模型只当「写稿工」：它写的文本必须过幼雅的验证器，过不了就丢。
进语料的每一条都记着是谁写的、什么时候写的——产品里不会出现它的权重。

老师（本机 ollama）：qwen3:8b / gemma3:12b / qwen2.5-coder:7b …

    python 教学AI\\蒸馏.py --条 40                  # 拿 40 条种子，每种任务各写一遍
    python 教学AI\\蒸馏.py --条 1500 --并发 6        # 多路同时问老师（默认 6 路）
    python 教学AI\\蒸馏.py --条 200 --温度 0.8
    python 教学AI\\蒸馏.py --只看                     # 看现有蒸馏语料统计

种子只有讲错 200 / 题库 190 条，--条 超过它们时会循环复用（每次重新采样，
温度不一样，写出来的东西也不一样）。

产出：
    教学AI\\数据\\蒸馏.jsonl        过了验证的样本
    教学AI\\数据\\蒸馏_拒绝.jsonl   被丢掉的，带原因（用来改提示词）
"""
import argparse
import json
import os
import random
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)
sys.path.insert(0, os.path.join(根, "教学AI"))

import 评测器  # 复用它的「真跑一遍」判卷

数据目录 = os.path.join(根, "教学AI", "数据")
接口 = "http://127.0.0.1:11434/api/generate"

规则 = """幼雅（zwyy）是一门中文编程语言，语法规则必须严格遵守：
- 语句是中文；如果/循环/定义/试错 后面必须有全角冒号「：」
- 比较只能用 > < >= <= == !=，不能写「大于」「小于」
- 字符串只能用英文双引号，不能用单引号
- 没有「当」，条件循环写「循环 条件：」
- 输出用 显示(...)；定义函数写「定义 名字(参数)：」
- 缩进用 4 个空格；不能写分号结尾
示例：
显示 "你好"
如果 1 > 0：
    显示 "正数"
循环 3 次：
    显示 "再来一次"
"""


# ---------------------------------------------------------------- 老师

def 问(模型, 提示, 温度=0.7, 最多=400, 超时=600):
    体 = {"model": 模型, "prompt": 提示, "stream": False, "think": False,
          "keep_alive": "30m",
          "options": {"temperature": 温度, "num_predict": 最多, "top_p": 0.9}}
    请求 = urllib.request.Request(接口, data=json.dumps(体).encode("utf-8"),
                                headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(请求, timeout=超时) as r:
        回 = json.loads(r.read().decode("utf-8"))
    文 = (回.get("response") or "").strip()
    return 文, (回.get("eval_count") or 0)


# ---------------------------------------------------------------- 验证

def 验讲解(文):
    if len(文) < 50:
        return "太短，没讲清楚"
    if len(文) > 800:
        return "太长，像论文"
    if "```" in 文:
        return "带围栏，不是纯讲解"
    for 坏 in ("Python", "python", "抱歉", "作为AI", "作为一个"):
        if 坏 in 文:
            return "跑题到别的语言/客套话：%s" % 坏
    if "行" not in 文:
        return "没指出是哪一行"
    if not any(w in 文 for w in ("改", "换", "加上", "删掉", "补", "写成")):
        return "没给可照抄的改法"
    return ""


def 验代码(代码):
    码, 出, 错流, _ = 评测器.跑一遍(代码)
    if 码 == 999:
        return "超时（等输入或死循环）"
    if 码 != 0:
        末 = (错流.strip().splitlines() or ["(无输出)"])[-1]
        return "跑不动：" + 末[:80]
    if "声明\npy" in 代码:
        return "混进了 py 段"
    if len(代码.strip().splitlines()) < 2:
        return "太短，算不上一个程序"
    return ""


# ---------------------------------------------------------------- 两种任务

def 摘事实(讲解):
    """从幼雅的报错渲染里只取「事实」，不取它的措辞，防止老师照着抄模板。"""
    事实 = []
    for 行 in 讲解.splitlines():
        剥 = 行.strip()
        if ("行" in 剥 and "第" in 剥) or 剥.startswith("·") or 剥.startswith("─"):
            事实.append(剥)
    return "\n".join(事实[:6]) or 讲解.splitlines()[0][:120]


def 造讲解(老师, 条, 温度, 最多=200):
    """让老师看着代码和事实，用自己的话讲，不许照抄幼雅的模板。"""
    提示 = ("你是教 10 岁孩子写代码的老师。一个孩子写了下面这段幼雅代码，跑不动。\n\n"
            "代码：\n%s\n\n幼雅查出来的事实（位置和原因，不是让你抄的）：\n%s\n\n"
            "请用你自己的话讲给这个孩子听，3 到 5 句：\n"
            "1) 第一句先说「第几行」出了问题；\n"
            "2) 用生活里的比方说清为什么错，别堆术语；\n"
            "3) 给一句可以直接照抄的改法；\n"
            "4) 最后一句鼓励，不超过 15 字；\n"
            "5) 不许用 Markdown、不许写代码块、不许提 Python、不许说「别急，你已经做得很好了」这种套话。\n"
            "只输出这几句话。")
    文, _ = 问(老师, 提示 % (条["源码"], 摘事实(条["讲解"])), 温度, 最多=最多)
    return 文


def 造题目(老师, 条, 温度, 最多=280):
    """照着同一知识点，出一道新题（新场景），并给出能跑的答案。"""
    提示 = (规则 + "\n下面是一道已有的幼雅练习：\n需求：%s\n答案：\n%s\n\n"
            "请换一个生活场景，出一道考同一个知识点的新题。严格按这个格式输出：\n"
            "需求：<一句话，孩子能懂，10 到 30 字>\n"
            "答案：\n<完整的幼雅代码，能直接跑，不要 ``` 围栏>")
    文, _ = 问(老师, 提示 % (条["需求"], 条["参考"]), 温度, 最多=最多)
    if "答案：" not in 文:
        return "", "没按格式（缺「答案：」）"
    需求, 代码 = 文.split("答案：", 1)
    需求 = 需求.replace("需求：", "").strip().splitlines()
    需求 = 需求[0].strip() if 需求 else ""
    代码 = 代码.strip()
    代码 = "\n".join(行 for 行 in 代码.splitlines() if not 行.strip().startswith("```"))
    if len(需求) < 5:
        return "", "需求太短"
    return json.dumps({"需求": 需求, "代码": 代码}, ensure_ascii=False), ""


# ---------------------------------------------------------------- 一件活

def 干一件(老师, 任务, 条, 温度, 最多讲解, 最多题目):
    """跑一条种子 → (任务, 种子, 问题, 回答, 拒绝原因)。多线程里跑。"""
    try:
        if 任务 == "讲错":
            文 = 造讲解(老师, 条, 温度, 最多=最多讲解)
            因 = "老师掉线" if not 文 else 验讲解(文)
            return 任务, 条["来源"], 条["源码"], 文, 因
        代码文, 因 = 造题目(老师, 条, 温度, 最多=最多题目)
        if 因:
            return 任务, 条.get("编号", ""), "", 代码文, 因
        包 = json.loads(代码文)
        因 = 验代码(包["代码"])
        return 任务, 条.get("编号", ""), 包["需求"], 包["代码"], 因
    except Exception as e:
        return 任务, "", "", "", "老师掉线：%s" % e


# ---------------------------------------------------------------- 入口

def 只看():
    路 = os.path.join(数据目录, "蒸馏.jsonl")
    if not os.path.exists(路):
        print("还没有蒸馏语料。")
        return 0
    计 = {}
    字 = 0
    for 行 in open(路, encoding="utf-8"):
        条 = json.loads(行)
        计[条["任务"]] = 计.get(条["任务"], 0) + 1
        字 += len(条["回答"])
    print("蒸馏语料 %d 条 ｜ %d 字 ｜ %s" % (sum(计.values()), 字, 计))
    return 0


def main():
    ap = argparse.ArgumentParser(description="幼雅教学 AI 蒸馏（老师只写稿）")
    ap.add_argument("--老师", default="qwen3:8b")
    ap.add_argument("--条", type=int, default=40, help="每种任务要写多少条")
    ap.add_argument("--温度", type=float, default=0.7)
    ap.add_argument("--并发", type=int, default=6, help="同时问老师几路")
    ap.add_argument("--最多讲解", type=int, default=200)
    ap.add_argument("--最多题目", type=int, default=280)
    ap.add_argument("--只看", action="store_true")
    args = ap.parse_args()

    if args.只看:
        return 只看()

    种子讲解 = [json.loads(l) for l in open(os.path.join(数据目录, "讲错.jsonl"), encoding="utf-8")]
    种子题目 = json.load(open(os.path.join(数据目录, "题库.json"), encoding="utf-8"))
    random.seed(int(time.time()))
    random.shuffle(种子讲解)
    random.shuffle(种子题目)

    def 排(种子, 要):
        """循环复用种子，凑够要的条数。"""
        出 = []
        while len(出) < 要:
            池 = 种子[:]
            random.shuffle(池)
            出.extend(池)
        return 出[:要]

    活 = [("讲错", s) for s in 排(种子讲解, args.条)] + [("写题", s) for s in 排(种子题目, args.条)]
    random.shuffle(活)
    总 = len(活)

    os.makedirs(数据目录, exist_ok=True)
    收 = open(os.path.join(数据目录, "蒸馏.jsonl"), "a", encoding="utf-8", newline="\n")
    丢 = open(os.path.join(数据目录, "蒸馏_拒绝.jsonl"), "a", encoding="utf-8", newline="\n")

    过 = 拒 = 重 = 0
    已见 = set()
    起 = time.time()
    写锁 = threading.Lock()

    def 落(任务, 来源, 问题, 回答, 因):
        nonlocal 过, 拒, 重
        with 写锁:
            if 因:
                拒 += 1
                丢.write(json.dumps({"任务": 任务, "来源": 来源, "原因": 因, "回答": (回答 or "")[:300]},
                                    ensure_ascii=False) + "\n")
                return
            键 = (任务, 问题, 回答)
            if 键 in 已见:
                重 += 1
                return
            已见.add(键)
            过 += 1
            收.write(json.dumps({"任务": 任务, "来源": 来源, "老师": args.老师,
                                "问题": 问题, "回答": 回答,
                                "时间": time.strftime("%Y-%m-%d %H:%M")},
                               ensure_ascii=False) + "\n")

    print("老师 %s ｜ 并发 %d ｜ 讲解 %d 条 + 写题 %d 条（讲解上限 %d 字 / 题目上限 %d 字）"
          % (args.老师, args.并发, args.条, args.条, args.最多讲解, args.最多题目))

    with ThreadPoolExecutor(max_workers=max(1, args.并发)) as 池:
        任务们 = [池.submit(干一件, args.老师, 任务, 条, args.温度, args.最多讲解, args.最多题目)
                  for 任务, 条 in 活]
        完成 = 0
        for f in as_completed(任务们):
            任务, 来源, 问题, 回答, 因 = f.result()
            落(任务, 来源, 问题, 回答, 因)
            完成 += 1
            if 完成 % 20 == 0 or 完成 == 总:
                用 = time.time() - 起
                print("%d/%d ｜ 过 %d 拒 %d 重复 %d ｜ %.1f 分 ｜ 剩约 %.1f 分"
                      % (完成, 总, 过, 拒, 重, 用 / 60, (总 - 完成) * 用 / 完成 / 60), flush=True)

    收.close()
    丢.close()
    if 重:
        print("（重复 %d 条已跳过，没写进语料）" % 重)
    print("\n蒸馏完：过 %d 条 · 拒 %d 条 · 用时 %.1f 分钟" % (过, 拒, (time.time() - 起) / 60))
    print("下一步：python 教学AI\\训练\\准备数据.py 重新拼语料")
    return 0


if __name__ == "__main__":
    sys.exit(main())
