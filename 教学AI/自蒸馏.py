# -*- coding: utf-8 -*-
"""幼雅教学 AI · 自蒸馏（不需要任何外部模型）

用户的原话：「允许蒸馏 AI，我把我的电脑关了，你就自己蒸馏自己吧。」

`蒸馏.py` 要连本机 ollama 找「老师」写稿；电脑一关就没老师了。这一份不让别人写——
**老师就是幼雅自己**：报错渲染、朗读、py 段解析、库建议都是引擎算出来的，
把它们拼成一条教学样本，再回头用引擎验一遍。所以：

  · 不联网、不问模型、不需要显卡；
  · 每条样本的「指哪一行」都是真跑出来的行号，不是编的；
  · 三档各出一条，专门用来教模型「同一个错，对不同年龄怎么说」。

产出：教学AI/数据/自蒸馏.jsonl

用法：
    python 教学AI/自蒸馏.py --上限 20     # 先做 20 条源码 × 3 档
    python 教学AI/自蒸馏.py               # 全量
    python 教学AI/自蒸馏.py --只看         # 只统计，不写
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import subprocess
import sys
import tempfile

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

数据 = os.path.join(根, "教学AI", "数据")
种子 = os.path.join(数据, "讲错.jsonl")
产出 = os.path.join(数据, "自蒸馏.jsonl")

档们 = ("幼儿", "少年", "青年")


def 读种子(上限=None):
    out = []
    try:
        with io.open(种子, encoding="utf-8") as f:
            for 行 in f:
                行 = 行.strip()
                if not 行:
                    continue
                try:
                    条 = json.loads(行)
                except ValueError:
                    continue
                if 条.get("源码"):
                    out.append(条)
                if 上限 and len(out) >= 上限:
                    break
    except OSError:
        pass
    return out


def 跑一遍(源码, 档, 临时目录):
    """真跑一次，把 stderr（教学渲染）和退出码拿回来。"""
    路 = os.path.join(临时目录, "样本.zwyy")
    with io.open(路, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"特殊声明 {档}\n" + 源码)
    p = subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "zwyy", "运行", 路, "--不助写"],
        cwd=根, capture_output=True, text=True, timeout=60,
        encoding="utf-8", errors="replace",
    )
    return p.returncode, p.stdout, p.stderr, 路


def 抽行号(渲染文):
    """从渲染里抽「指到第几行」。幼儿/少年写「第 N 行」，青年写 `文件:N:C`。"""
    找 = re.findall(r"第 (\d+) 行", 渲染文)
    if 找:
        return int(找[0])
    找 = re.findall(r":(\d+):(\d+)\b", 渲染文)
    return int(找[0][0]) if 找 else 0


def 造一条(源码, 档, 临时目录, 旧讲解=""):
    from zwyy import 教学
    码, 出, 错, 路 = 跑一遍(源码, 档, 临时目录)
    行数 = len(("特殊声明 " + 档 + "\n" + 源码).splitlines())
    行号 = 抽行号(错)
    读 = 教学.朗读("特殊声明 " + 档 + "\n" + 源码, 上限=12)
    库名 = 教学.找库(源码)
    段 = []
    if 错.strip():
        # 临时目录名不进语料：模型学的是「怎么说」，不是这台机器的路径
        错 = 错.replace(临时目录, "<运行目录>").replace("样本.zwyy", "样本.zwyy")
        段.append(错.strip())
    else:
        段.append("（这段没有报错：它跑通了，正好当「对的写法」的样本。）")
    if 行号:
        段.append(f"指到的那一行（第 {行号} 行）在做什么：" +
                  next((x for x in 读 if x.startswith(f"第 {行号} 行")), "（没读到）"))
    if "下一步：" not in 错:          # 渲染里已经有了就不重复说一遍
        段.append("下一步：" + 教学.下一步("运行" if 码 else "语法", 档))
    if 库名:
        段.append(f"这一页想做的事，现成的库是「{库名}」：" + 教学.库说明(库名))
    段.append("整页在做什么：\n" + "\n".join(读))

    样本 = {
        "任务": "讲错·自蒸馏",
        "来源": "自蒸馏·规则骨架（引擎自己写、自己验）",
        "档位": 档,
        "源码": 源码,
        "毛病": ("跑通" if 码 == 0 else "运行/语法错误"),
        "讲解": "\n\n".join(段),
        "校验": {
            "退出码": 码,
            "行号": 行号,
            "行号在源码范围内": bool(行号) and 1 <= 行号 <= 行数,
            "用到了库建议": bool(库名),
            "旧讲解字数": len(旧讲解 or ""),
        },
    }
    return 样本


def main(argv=None):
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--上限", type=int, default=0)
    ap.add_argument("--只看", action="store_true")
    ap.add_argument("--出", default=产出, help="写到哪个 jsonl（默认 教学AI/数据/自蒸馏.jsonl）")
    a = ap.parse_args(argv)

    出 = a.出
    if a.只看:
        n = 0
        if os.path.exists(出):
            with io.open(出, encoding="utf-8") as f:
                for 行 in f:
                    if 行.strip():
                        n += 1
        print(f"自蒸馏语料：{n} 条（{出}）")
        return 0

    种们 = 读种子(a.上限 or None)
    if not 种们:
        print("没有种子：先跑 `python 教学AI/语料工厂.py` 生成 讲错.jsonl", file=sys.stderr)
        return 2

    os.makedirs(os.path.dirname(os.path.abspath(出)), exist_ok=True)
    临时 = tempfile.mkdtemp(prefix="youya-自蒸馏-")
    好 = 0
    坏 = 0
    try:
        with io.open(出, "w", encoding="utf-8", newline="\n") as f:
            for i, 条 in enumerate(种们, 1):
                for 档 in 档们:
                    try:
                        样本 = 造一条(条["源码"], 档, 临时, 条.get("讲解", ""))
                    except Exception as e:       # noqa: BLE001  单条失败不许拖垮整批
                        坏 += 1
                        print(f"  跳过 {i}/{len(种们)} {档}：{type(e).__name__}: {e}",
                              file=sys.stderr)
                        continue
                    f.write(json.dumps(样本, ensure_ascii=False) + "\n")
                    好 += 1
                if i % 20 == 0:
                    print(f"  {i}/{len(种们)} 条源码，{好} 条样本", file=sys.stderr)
    finally:
        import shutil
        shutil.rmtree(临时, ignore_errors=True)

    print(f"自蒸馏完成：{len(种们)} 条源码 × {len(档们)} 档 = {好} 条样本（丢 {坏} 条）")
    print(f"写到：{出}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
