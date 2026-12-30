# -*- coding: utf-8 -*-
"""0.12.48 新增：同一类问题只修一处，别处还留着——用会失败的检查代替「更仔细」。

这一轮的实证：`except TimeoutError` 在 智能.py 修过（0.12.44），网络.py 里原样留着；
`urlopen` 的三个调用点里，只有两个吃了证书上下文，下载 那个没吃。
人眼在 200 行里找同一个模式并不可靠，让脚本来找。

另外顺手钉住几个「改过一次就必须一直成立」的点：
服务 accept 之后有超时、错误插入符按显示宽度、锁是可重入的。

作者：青瓷听雨（用户要求，2026-12-30）
"""
import io
import os
import re
import sys

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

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


def 所有源文件():
    目录 = os.path.join(根, "zwyy")
    for 名 in sorted(os.listdir(目录)):
        if 名.endswith(".py"):
            yield 名, io.open(os.path.join(目录, 名), encoding="utf-8").read()


# 已知可以只写 `except TimeoutError` 的地方（目前没有，留着这个白名单是为了将来好加）
# 这些文件用 urlopen 但不自己抓超时，理由写在下面：
超时白名单 = {
    # 模型不可用不该让「助写」崩：异常由调用方 `except Exception` 兜住，
    # 备注里会带类型名（「模型也没帮上（TimeoutError）」）。这里不另外加捕获。
    "助写.py",
}


def 测超时捕获():
    裸抓 = []
    缺套接字 = []
    for 名, 文 in 所有源文件():
        for 匹配 in re.finditer(r"except\s+TimeoutError\s*:", 文):
            if 名 not in 超时白名单:
                裸抓.append(名)
                break
        if ("urlopen(" in 文 and "socket.timeout" not in 文
                and 名 not in 超时白名单):
            缺套接字.append(名)
    检查("没有只抓 TimeoutError 的地方（3.9 上抓不到，要带 socket.timeout）",
         not 裸抓, "这些文件还在裸抓：" + "、".join(裸抓))
    检查("每个用 urlopen 的文件都处理了 socket.timeout",
         not 缺套接字, "这些文件缺：" + "、".join(缺套接字))


def 测网络两处一致():
    文 = io.open(os.path.join(根, "zwyy", "网络.py"), encoding="utf-8").read()
    下载段 = 文[文.index("def 下载"):]
    检查("下载 也吃 ZWYY_不验证书 / certifi 那套上下文",
         "_取上下文()" in 下载段, "下载 里没看到 _取上下文()")
    检查("下载 是边收边写，不是整份读进内存",
         "copyfileobj" in 下载段 and ".read()" not in 下载段,
         "下载 里还在 read() 整份")
    检查("获取 / 发送 的响应体有上限",
         "最多字节" in 文 and "read(最多字节 + 1)" in 文)


def 测服务与错误的关键点():
    服 = io.open(os.path.join(根, "zwyy", "服务.py"), encoding="utf-8").read()
    检查("服务 accept 之后给新 socket 设了超时",
         "套.settimeout(单请求超时)" in 服)
    检查("回文件 读的是二进制", 'open(路, "rb")' in 服)
    检查("有带根目录的 回静态文件", "_回静态文件" in 服 and "_安全路径" in 服)

    错 = io.open(os.path.join(根, "zwyy", "错误.py"), encoding="utf-8").read()
    检查("错误插入符按显示宽度算", "_显示宽(" in 错 and "前导 = \" \" * _显示宽(" in 错)
    检查("跨类抢码是白名单，不是全类别扫", "跨类可抢" in 错)

    并 = io.open(os.path.join(根, "zwyy", "并发.py"), encoding="utf-8").read()
    检查("锁是可重入的（RLock）", "threading.RLock()" in 并)
    检查("协程交接先清叫醒再喊完成",
         并.index("对.复活.clear()", 并.index("对.产出们.append(值)")) <
         并.index("对.停住.set()", 并.index("对.产出们.append(值)")))


def main():
    测超时捕获()
    测网络两处一致()
    测服务与错误的关键点()
    print(f"\n同类问题：{对} 过 / {错} 挂")
    return 0 if 错 == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
