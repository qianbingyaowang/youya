# -*- coding: utf-8 -*-
"""0.12.48 新增：并发用起来会不会「无提示地挂死」。

两件真事（GPT 这轮指出，本地复现）：

1. `锁` 原来用 `threading.Lock()`，而 `加锁` 默认等多久 = -1（无限等）。
   同一条线程递归加锁就是把自己锁死：不报错、不超时，程序就那么停着。
   对一门给初学者用的语言，这是最难自己查出来的坑。改成 `RLock`。
2. `产出` 的交接顺序：先 `停住.set()` 再 `复活.clear()`，中间有个窗口——
   消费者醒来取走值、又喊了一声「叫醒」，紧接着的 `clear` 把这声擦掉，
   生产者 `wait()` 就永久阻塞。改成先 clear 再 set。

做法：不测「函数返回了什么」，而是真起 `幼雅 运行` 跑一小段，超时就判失败——
挂死正是这条测试要抓的东西。

作者：青瓷听雨（用户要求，2026-12-30）
"""
import os
import subprocess
import sys
import tempfile

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

from zwyy import 并发                       # noqa: E402
from zwyy.并发 import 锁对象                # noqa: E402

对 = 0
错 = 0


def 检查(名, 条件, 补充=""):
    global 对, 错
    if 条件:
        对 += 1
        print("✓ " + 名)
    else:
        错 += 1
        print("✗ " + 名 + ("\n  " + 补充 if 补充 else ""))


def 跑(源码, 秒=30):
    """真跑一段幼雅，返回 (输出, 超时了吗, 错流)。"""
    d = tempfile.mkdtemp(prefix="zy_cc_")
    p = os.path.join(d, "主.zwyy")
    with open(p, "w", encoding="utf-8") as f:
        f.write(源码 if 源码.endswith("\n") else 源码 + "\n")
    try:
        r = subprocess.run([sys.executable, "-X", "utf8", "-m", "zwyy", "运行", p],
                           cwd=根, capture_output=True, text=True, timeout=秒)
        return r.stdout, False, r.stderr
    except subprocess.TimeoutExpired:
        return "", True, ""


# ─────────────────────────── 锁：同一条线程重复加锁 ───────────────────────────

递归锁程序 = '''导入 并发

锁 = 并发.锁()

定义 数（n：整数）-> 整数：
    并发.加锁(锁)
    结果 = 0
    如果 n > 0：
        结果 = 数(n - 1) + 1
    并发.解锁(锁)
    返回 结果

显示 数(5)
'''


def 测锁():
    锁物 = 锁对象()
    检查("锁对象用的是可重入锁（RLock）", "RLock" in type(锁物.锁).__name__,
         type(锁物.锁).__name__)

    出, 超时, 错流 = 跑(递归锁程序, 秒=20)
    检查("递归函数里重复 `加锁` 不会把自己锁死", (not 超时) and 出.strip() == "5",
         ("超时了（就是挂死）" if 超时 else 出 + 错流[-300:]))

    # 旧行为对照：用普通 Lock 时，同一条线程第二次 acquire 会卡住。
    # 这里只验证「我们的锁不是普通 Lock」，不再真跑一遍挂死（那要 20 秒且不产生信息）。
    import threading
    普通 = threading.Lock()
    if 普通.acquire(timeout=1):
        try:
            第二次 = 普通.acquire(timeout=0.2)   # 同线程再拿一次：普通 Lock 拿不到
        finally:
            普通.release()
    检查("作为对照：普通 Lock 同线程不能重入（说明这个区别是真的）",
         第二次 is False)


# ─────────────────────────── 协程：产出 / 取 的交接 ───────────────────────────

产出程序 = '''导入 并发

定义 报数（n：整数）：
    i = 1
    循环 i <= n：
        产出 i
        i += 1

总 = 0
遍历 并发.协程（报数，[2000]） 中 值：
    总 += 1
显示 总
'''


def 测协程():
    出, 超时, 错流 = 跑(产出程序, 秒=60)
    检查("2000 次 `产出` 全交接完，没有卡在中间", (not 超时) and 出.strip() == "2000",
         ("超时了（就是交接窗口卡死）" if 超时 else (出 + 错流)[-300:]))


def main():
    测锁()
    测协程()
    print(f"\n并发安全：{对} 过 / {错} 挂")
    return 0 if 错 == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
