# -*- coding: utf-8 -*-
"""幼雅 / 幼雅原生 / Python / C 四路同题竞速。

四个题（N 从命令行给，防止编译器把循环折叠掉）：
    循环  紧循环累加          N = 2000000
    递归  fib(N)              N = 27
    列表  列表追加 + 求和      N = 300000
    文本  文本构建器拼 N 行    N = 200000

口径：
  · 每个程序自己用语言内的时钟从「第一行活」计到最后一行，只量计算本体；
    进程启动（Windows 上能差 26~140 ms）单独量，不混进计算时间。
  · 每种跑 3 次取最快。四路算出来的结果必须一模一样，不一样直接报错——
    比较速度的前提是算的是同一件事。

跑法：python3 基准/跑基准.py      （Windows 用 D:/dev/python311/python.exe）
"""
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time

这里 = os.path.dirname(os.path.abspath(__file__))
根 = os.path.dirname(这里)
启动器 = os.path.join(根, "幼雅.py")

案例 = [
    ("循环", "2000000", "紧循环累加 200 万次"),
    ("递归", "27", "递归 fib(27)（约 40 万次调用）"),
    ("列表", "300000", "列表追加 30 万次 + 求和"),
    ("文本", "200000", "文本构建器拼 20 万行"),
]

次数 = 3


def 有gcc():
    return shutil.which("gcc") is not None


def 跑一次(命令, 工作目录=None):
    r = subprocess.run(命令, cwd=工作目录, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise SystemExit(f"跑失败（退出码 {r.returncode}）：{' '.join(命令)}\n"
                         f"{(r.stdout + r.stderr)[-800:]}")
    行 = [x.strip() for x in (r.stdout or "").strip().splitlines() if x.strip()]
    结果 = None
    用时 = None
    for x in 行:
        if x.startswith("用时"):
            用时 = float(x.split()[-1])
        else:
            结果 = x
    if 用时 is None:
        raise SystemExit(f"没找到「用时」那一行：{' '.join(命令)}\n{r.stdout}")
    return 结果, 用时


def 量(命令, 工作目录=None):
    """跑 次数 遍，取最快，并核对四路结果一致。"""
    最快 = None
    结果 = None
    for _ in range(次数):
        此结果, 此时 = 跑一次(命令, 工作目录)
        结果 = 此结果
        最快 = 此时 if 最快 is None else min(最快, 此时)
    return 结果, 最快


def 时间(秒):
    if 秒 is None:
        return "—"
    if 秒 >= 1:
        return f"{秒:.2f} s"
    if 秒 >= 0.001:
        return f"{秒 * 1000:.1f} ms"
    return f"{秒 * 1000:.2f} ms"


def 主():
    if not 有gcc():
        print("没找到 gcc，C 这一列会空着")
    临时 = tempfile.mkdtemp(prefix="zwyy_bench_")
    表 = []
    for 序号, (名, N, 说明) in enumerate(案例):
        源码 = os.path.join(这里, 名 + ".zwyy")
        py文件 = os.path.join(这里, 名 + ".py")
        c文件 = os.path.join(这里, 名 + ".c")

        解释结果, 解释花 = 量([sys.executable, 启动器, "运行", 源码, N])

        原生结果 = 原生花 = None
        if 有gcc():
            可执行 = os.path.join(临时, 名 + (".exe" if os.name == "nt" else ""))
            subprocess.run([sys.executable, 启动器, "构建", 源码, "--输出", 可执行],
                           cwd=这里, check=True, stdout=subprocess.DEVNULL,
                           stderr=subprocess.STDOUT, text=True)
            原生结果, 原生花 = 量([可执行, N])

        py结果, py花 = 量([sys.executable, py文件, N])

        c结果 = c花 = None
        if 有gcc():
            cbin = os.path.join(临时, f"c{序号}" + (".exe" if os.name == "nt" else ""))
            subprocess.run(["gcc", "-O2", "-o", cbin, c文件], check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
            c结果, c花 = 量([cbin, N])

        所有 = {"幼雅解释器": 解释结果, "幼雅原生": 原生结果,
                "Python": py结果, "C": c结果}
        有值 = {k: v for k, v in 所有.items() if v is not None}
        if len(set(有值.values())) != 1:
            raise SystemExit(f"「{名}」四路结果不一致：{有值}")

        表.append((名, 说明, 解释花, 原生花, py花, c花))
        print(f"· {名} 已量完（结果 {解释结果}）")

    print()
    print(f"平台：{platform.system()} {platform.release()} / Python {platform.python_version()}"
          f" / gcc {'-O2' if 有gcc() else '无'}｜每个跑 {次数} 次取最快，只算计算本体（不含启动）")
    print()
    print("| 题目 | 幼雅 解释器 | 幼雅 原生(exe) | Python 3 | C (-O2) | 原生 = C × ? | 解释器 = Python × ? |")
    print("| --- | --- | --- | --- | --- | --- | --- |")
    for 名, 说明, 解释花, 原生花, py花, c花 in 表:
        原生比 = f"{原生花 / c花:.2f}" if (原生花 and c花) else "—"
        解释比 = f"{解释花 / py花:.0f}" if py花 else "—"
        print(f"| {说明} | {时间(解释花)} | {时间(原生花)} | {时间(py花)} | "
              f"{时间(c花)} | {原生比} | {解释比} |")
    print()
    print("（「原生 = C × ?」＝幼雅原生的倍数，1 就是跟 C 一样快；"
          "「解释器 = Python × ?」＝幼雅解释器比 Python 慢几倍。）")
    shutil.rmtree(临时, ignore_errors=True)


if __name__ == "__main__":
    主()
