# -*- coding: utf-8 -*-
"""幼雅教学 AI · 评测器（M1）

题从幼雅自己的资产里出：《示例》整份文件 + 《完全教程》能真跑的块。
每道题 = 一句中文需求 + 一份参考代码；参考代码必须真跑过，才有资格当答案。

三种模式：
    python 教学AI\\评测器.py --参考            # 自检：参考代码当答案，必须 100% 过
    python 教学AI\\评测器.py --空              # 零基线：什么都不会，应当全挂
    python 教学AI\\评测器.py --模型 "命令 ..."  # 接模型：需求走 stdin，代码走 stdout

另加一项软指标自检（不需要模型）：
    python 教学AI\\评测器.py --软指标          # 拿「讲错」语料查讲解够不够像老师

判分只有一条：把代码丢进幼雅真跑，退出码 0 且对上期望输出（有的话）才算过。
"""
import argparse
import glob
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

Python = sys.executable
数据目录 = os.path.join(根, "教学AI", "数据")
结果目录 = os.path.join(根, "教学AI", "结果")
围栏 = re.compile(r"^```zwyy([^\n]*)$")
结束围栏 = re.compile(r"^```\s*$")
标题 = re.compile(r"^(#{2,6})\s+(.+)$")

提示头 = """你在教一个孩子用中文编程语言「幼雅」写代码。
请只输出一段可以直接运行的幼雅代码，不要解释，不要加 ``` 围栏。

记住幼雅的几条硬规矩：
- 语句用中文，条件/循环/函数后面必须有全角冒号「：」
- 比较只能用 > < >= <= == !=，不能写「大于」「小于」
- 字符串只能用英文双引号
- 没有「当」，循环写「循环 条件：」
- 输出用 显示(...)
"""


# ---------------------------------------------------------------- 出题

def 读教程块(路径=None):
    路径 = 路径 or os.path.join(根, "文档", "幼雅完全教程.md")
    行们 = io.open(路径, encoding="utf-8").read().splitlines()
    块们 = []
    最近标题 = ""
    i = 0
    while i < len(行们):
        m = 标题.match(行们[i])
        if m:
            最近标题 = m.group(2).strip()
            i += 1
            continue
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
        if "片段" in 标注 or "多文件" in 标注 or "错" in 标注 or "构建" in 标注:
            continue
        块们.append((起, 最近标题, 代码, "不比对" in 标注))
    return 块们


def 抓期望输出(代码):
    们 = []
    for 行 in 代码.splitlines():
        剥 = 行.strip()
        if 剥.startswith("# @") or 剥.startswith("#@"):
            continue
        if 剥.startswith("# "):
            们.append(剥[2:].rstrip())
    return 们


def 示例需求(代码, 文件名):
    """示例文件开头的注释块就是它的需求说明。"""
    行们 = []
    for 行 in 代码.splitlines():
        剥 = 行.strip()
        if 剥.startswith("#"):
            行们.append(剥.lstrip("#").strip())
        elif 剥:
            break
    return "；".join([x for x in 行们 if x]) or ("写一份能跑的幼雅程序：" + 文件名)


def 出题():
    题们 = []
    for 路径 in sorted(glob.glob(os.path.join(根, "示例", "*.zwyy"))):
        名 = os.path.basename(路径)
        代码 = io.open(路径, encoding="utf-8").read()
        if "声明\npy" in 代码 or "声明\r\npy" in 代码:
            continue
        题们.append({"编号": "示例/" + 名, "来源": "示例", "需求": 示例需求(代码, 名),
                     "参考": 代码, "期望": []})  # 示例文件头是说明，不是期望输出
    for 行号, 标题语, 代码, 不比对 in 读教程块():
        题们.append({"编号": "教程/第%d行" % 行号, "来源": "教程",
                     "需求": "照着这一节的要求写一段幼雅代码：" + (标题语 or "小练习"),
                     "参考": 代码, "期望": [] if 不比对 else 抓期望输出(代码)})
    return 题们


# ---------------------------------------------------------------- 判卷

def 跑一遍(代码):
    目录 = tempfile.mkdtemp(prefix="yp_")
    路径 = os.path.join(目录, "答案.zwyy")
    io.open(路径, "w", encoding="utf-8", newline="\n").write(代码)
    开始 = time.time()
    try:
        r = subprocess.run([Python, "-X", "utf8", "-m", "zwyy", "运行", 路径],
                           cwd=根, capture_output=True, text=True, input="",
                           encoding="utf-8", errors="replace", timeout=15)
    except subprocess.TimeoutExpired:
        try:
            os.remove(路径)
            os.rmdir(目录)
        except OSError:
            pass
        return 999, "", "超时：这段代码要么在等输入，要么循环停不下来", time.time() - 开始
    耗时 = time.time() - 开始
    try:
        os.remove(路径)
        os.rmdir(目录)
    except OSError:
        pass
    return r.returncode, r.stdout, r.stderr, 耗时


def 判一题(题, 代码):
    码, 出, 错流, 耗时 = 跑一遍(代码)
    if 码 != 0:
        return False, "运行失败：" + (错流.strip().splitlines() or ["(无输出)"])[-1][:160], 耗时
    for 期望 in 题["期望"]:
        if 期望.strip() and 期望.strip() not in 出:
            return False, "输出里找不到期望的「%s」" % 期望.strip()[:60], 耗时
    return True, "", 耗时


# ---------------------------------------------------------------- 模型接口

def 取模型代码(命令, 题):
    """把需求交给外部命令，拿回它写的代码。这就是以后接自家模型的口子。"""
    输入 = 提示头 + "\n需求：" + 题["需求"] + "\n"
    r = subprocess.run(命令, shell=True, input=输入, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=120)
    出 = r.stdout or ""
    出 = re.sub(r"^```[a-zA-Z]*\n", "", 出.strip())
    出 = re.sub(r"\n```$", "", 出)
    return 出.strip() + "\n", r.stderr


# ---------------------------------------------------------------- 软指标

def 软指标():
    """拿「讲错」语料当老师作答，查三件事：指到行没有、一次只讲一个、有没有编关键字。"""
    路径 = os.path.join(数据目录, "讲错.jsonl")
    if not os.path.exists(路径):
        print("还没造语料：先跑 教学AI\\语料工厂.py")
        return 1
    from zwyy.词法 import 关键字集
    总数 = 指到行 = 一次一个 = 0
    编造 = []
    for 行 in io.open(路径, encoding="utf-8"):
        条 = json.loads(行)
        讲 = 条.get("讲解") or ""
        总数 += 1
        if "行" in 讲:
            指到行 += 1
        if 讲.count("位置：") + 讲.count("第 ") <= 2 and "还有" not in 讲:
            一次一个 += 1
        # 先把文件路径整段挖掉，不然 dev / tmp / zwyy 会被当成「编造的关键字」
        干净 = re.sub(r"[A-Za-z]:\\[^\s，。、）」]+", "", 讲)
        干净 = re.sub(r"[A-Za-z_/\\]*\.zwyy", "", 干净)
        for 词 in re.findall(r"\b[a-z_]{3,12}\b", 干净):
            if 词 in ("py", "end", "true", "false", "none"):
                continue
            if 词 not in 关键字集:
                编造.append(词)
    print("讲错样本 %d 条" % 总数)
    if 总数:
        print("提到位置行号：%d 条（%.0f%%）" % (指到行, 100.0 * 指到行 / 总数))
        print("只讲一处、不说一大堆：%d 条（%.0f%%）" % (一次一个, 100.0 * 一次一个 / 总数))
    if 编造:
        从 = {}
        for w in 编造:
            从[w] = 从.get(w, 0) + 1
        print("可能编造的关键字：", sorted(从.items(), key=lambda x: -x[1])[:10])
    else:
        print("没有编造关键字。")
    return 0


# ---------------------------------------------------------------- 入口

def main():
    ap = argparse.ArgumentParser(description="幼雅教学 AI 评测器")
    ap.add_argument("--建库", action="store_true", help="重建题库：参考代码跑不过的题直接剔掉")
    ap.add_argument("--参考", action="store_true", help="用参考代码当答案，自检题库")
    ap.add_argument("--空", action="store_true", help="零基线：什么都不写")
    ap.add_argument("--模型", default="", help="外部命令：需求走 stdin，代码走 stdout")
    ap.add_argument("--限", type=int, default=0, help="只跑前 N 题")
    ap.add_argument("--软指标", action="store_true", help="只查讲解软指标")
    ap.add_argument("-v", "--啰嗦", action="store_true")
    args = ap.parse_args()

    if args.软指标:
        return 软指标()

    题库 = os.path.join(数据目录, "题库.json")
    if args.建库 or not os.path.exists(题库):
        全 = 出题()
        收, 剔 = [], {}
        for 题 in 全:
            好, 为什么, _ = 判一题(题, 题["参考"])
            if 好:
                收.append(题)
            else:
                记 = 为什么.split("：")[0][:20] or "跑不过"
                剔[记] = 剔.get(记, 0) + 1
        if not args.建库 and not 收:
            print("抖出来的题全军覆没，先别评了。")
            return 1
        os.makedirs(数据目录, exist_ok=True)
        io.open(题库, "w", encoding="utf-8", newline="\n").write(
            json.dumps(收, ensure_ascii=False, indent=1))
        print("题库：收录 %d 题，剔掉 %d 题（%s）"
              % (len(收), sum(剔.values()), "；".join("%s %d" % kv for kv in 剔.items())))
        if args.建库:
            return 0
        题们 = 收
    else:
        题们 = json.load(io.open(题库, encoding="utf-8"))

    if args.限:
        题们 = 题们[:args.限]
    模式 = "参考" if args.参考 else ("模型" if args.模型 else "空")
    过 = 挂 = 0
    明细 = []
    开始 = time.time()
    for 题 in 题们:
        if 模式 == "参考":
            代码, 备注 = 题["参考"], ""
        elif 模式 == "模型":
            代码, 备注 = 取模型代码(args.模型, 题)
        else:
            代码, 备注 = "", ""
        好, 为什么, 耗时 = 判一题(题, 代码) if 代码.strip() else (False, 备注 or "没写出代码", 0.0)
        过 += 1 if 好 else 0
        挂 += 0 if 好 else 1
        明细.append({"编号": 题["编号"], "过": 好, "为什么": 为什么})
        if args.啰嗦 or (not 好 and 模式 == "参考"):
            print(("过  " if 好 else "挂  ") + 题["编号"] + ("  " + 为什么 if 为什么 else ""))
    用时 = time.time() - 开始
    总 = len(题们)
    pass1 = (100.0 * 过 / 总) if 总 else 0.0
    print("\n模式：%s ｜ 题数 %d ｜ 过 %d ｜ 挂 %d ｜ pass@1 %.1f%% ｜ 用时 %.1fs"
          % (模式, 总, 过, 挂, pass1, 用时))
    if 模式 == "参考" and 挂:
        print("！题库有问题：参考代码自己都过不了，先把这些题修掉或剔掉。")

    os.makedirs(结果目录, exist_ok=True)
    名 = time.strftime("评测_%Y%m%d_%H%M%S") + "_" + 模式 + ".json"
    路径 = os.path.join(结果目录, 名)
    io.open(路径, "w", encoding="utf-8", newline="\n").write(json.dumps(
        {"模式": 模式, "题数": 总, "过": 过, "挂": 挂, "pass@1": round(pass1, 1),
         "用时秒": round(用时, 1), "明细": 明细}, ensure_ascii=False, indent=2))
    print("结果写出", 路径)
    return 0 if 挂 == 0 or 模式 != "参考" else 1


if __name__ == "__main__":
    sys.exit(main())
