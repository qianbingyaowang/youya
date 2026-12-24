# -*- coding: utf-8 -*-
"""幼雅 输出即时性自测（0.12.5）

背景：0.12.4 之前，`py` 块里的 print 与 `显示` 在管道 / IDE 捕获下会被缓冲，
「输出 → 睡眠」会攒到最后一次性倒出来，看着像卡死。

这个测试必须开真子进程、走真管道，才能覆盖到缓冲行为：

    1. `py` 块里 print 一行就 sleep  → 第一行要在 1 秒内到
    2. `显示` + `时间.延时`          → 第一行要在 1 秒内到
    3. `py` 块里 print(flush=True)   → 第一行要在 1 秒内到

运行：python tests\输出即时.py
"""

import os
import subprocess
import sys
import tempfile
import time

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

通过 = 0
失败 = 0

py块 = """声明
py
import time
print("第一行")
time.sleep(2)
print("第二行")
end
"""

延时 = """导入 时间

显示 "第一行"
时间.延时(2)
显示 "第二行"
"""

刷新 = """声明
py
import sys
import time
sys.stdout.write("第一行\\n")
sys.stdout.flush()
time.sleep(2)
print("第二行")
end
"""


def 跑一个(名, 源码):
    """返回（第一行到达秒数, 全部耗时秒数）。"""
    global 通过, 失败
    路径 = os.path.join(tempfile.gettempdir(), f"幼雅输出即时_{os.getpid()}.zwyy")
    with open(路径, "w", encoding="utf-8", newline="\n") as f:
        f.write(源码)
    try:
        起 = time.time()
        p = subprocess.Popen(
            [sys.executable, "-u", "-m", "zwyy", "运行", 路径],
            cwd=根, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace",
            env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        首行 = None
        for 行 in p.stdout:
            if 首行 is None:
                首行 = time.time() - 起
        p.wait()
        总 = time.time() - 起
    finally:
        try:
            os.remove(路径)
        except OSError:
            pass

    if 首行 is not None and 首行 < 1.0 and 总 >= 1.8:
        通过 += 1
        print(f"✓ {名}（首行 {首行:.2f}s，总 {总:.2f}s）")
    else:
        失败 += 1
        print(f"✗ {名}\n  首行 {首行 if 首行 is None else round(首行, 2)}s"
              f"（要求 < 1.0s），总 {总:.2f}s（要求 >= 1.8s）")


跑一个("py 块 print 逐条出", py块)
跑一个("显示 + 时间.延时 逐条出", 延时)
跑一个("py 块 print(flush=True) 逐条出", 刷新)

print()
print(f"通过 {通过} 个，失败 {失败} 个")
sys.exit(0 if 失败 == 0 else 1)
