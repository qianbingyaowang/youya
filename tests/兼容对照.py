# -*- coding: utf-8 -*-
"""兼容对照：同一份 `.zwyy` 分别用解释器和 C 后端跑，输出必须一模一样。

为什么要它
    0.12.19 给 `构建工程` 加了一堆"自动换快的写法"。那些变换不该改变结果，
    但"不该"要靠跑出来证明。这个脚本就是那句话的执行体：样本里全是正常写法，
    一个都不为提速而特殊化——它们跑得对，语言才算没跑偏。

跑法
    python3 -X utf8 tests/兼容对照.py             # 跑全部
    python3 -X utf8 tests/兼容对照.py 07 类       # 只跑文件名含这些字样的

标记
    文件第一行是 `# 仅解释器` 的样本只跑解释器（比如用到 tkinter / py 块），
    这类样本会记成「跳过」，不算失败。
"""

import os
import subprocess
import sys
import tempfile

这里 = os.path.dirname(os.path.abspath(__file__))
根 = os.path.dirname(这里)
样本目录 = os.path.join(这里, "兼容样本")
启动器 = os.path.join(根, "zwyy", "__main__.py")


def 跑(命令, 超时=120):
    p = subprocess.run(命令, cwd=根, capture_output=True, text=True,
                       encoding="utf-8", timeout=超时)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def 解释器跑(路径):
    return 跑([sys.executable, "-X", "utf8", "-m", "zwyy", "运行", 路径])


def 构建跑(路径, 临时):
    可执行 = os.path.join(临时, os.path.splitext(os.path.basename(路径))[0]
                          + (".exe" if os.name == "nt" else ""))
    码, 出 = 跑([sys.executable, "-X", "utf8", "-m", "zwyy", "构建",
                 路径, "--输出", 可执行])
    if 码 != 0 or not os.path.exists(可执行):
        末 = [行 for 行 in 出.splitlines() if 行.strip()][-6:]
        return 码, "构建失败：\n" + "\n".join(末)
    try:
        码2, 出2 = 跑([可执行], 超时=60)
    except subprocess.TimeoutExpired:
        return 1, "运行超时"
    return 码2, 出2


def 归一(文本, 路径):
    """把路径、耗时、内存地址这类天然会变的字样抹掉，只比"算出来的东西"。"""
    出 = []
    for 行 in 文本.splitlines():
        行 = 行.replace(路径, "<文件>")
        行 = 行.replace(根 + "/", "")
        if "用时" in 行 or "耗时" in 行:
            行 = 行.split("用时")[0]
        出.append(行.rstrip())
    while 出 and not 出[-1].strip():
        出.pop()
    return "\n".join(出)


def 主():
    只要 = sys.argv[1:]
    文件们 = sorted(f for f in os.listdir(样本目录)
                    if f.endswith(".zwyy") and
                    (not 只要 or any(k in f for k in 只要)))
    通过 = 失败 = 跳过 = 0
    问题 = []
    with tempfile.TemporaryDirectory(prefix="zwyy_兼容_") as 临时:
        for 名 in 文件们:
            路径 = os.path.join(样本目录, 名)
            with open(路径, encoding="utf-8") as f:
                头 = f.read(200)
            if 头.lstrip().startswith("# 仅解释器"):
                print(f"跳过  {名}（标注了仅解释器）")
                跳过 += 1
                continue
            码1, 出1 = 解释器跑(路径)
            if 码1 != 0:
                失败 += 1
                问题.append((名, "解释器就跑了错", 归一(出1, 路径), ""))
                print(f"✗     {名}  解释器跑失败")
                continue
            码2, 出2 = 构建跑(路径, 临时)
            甲, 乙 = 归一(出1, 路径), 归一(出2, 路径)
            if 码2 == 0 and 甲 == 乙:
                通过 += 1
                print(f"✓     {名}")
                continue
            失败 += 1
            问题.append((名, "两路不一致" if 码2 == 0 else "构建跑不了", 甲, 乙))
            print(f"✗     {名}  {'输出不一致' if 码2 == 0 else '构建失败'}")

    print(f"\n通过 {通过} 个，失败 {失败} 个，跳过 {跳过} 个")
    for 名, 因, 甲, 乙 in 问题[:12]:
        print("\n" + "=" * 60)
        print(f"{名} · {因}")
        print("--- 解释器 ---")
        print(甲[:1200])
        print("--- C 后端 ---")
        print(乙[:1200])
    return 0 if 失败 == 0 else 1


if __name__ == "__main__":
    sys.exit(主())
