# -*- coding: utf-8 -*-
"""0.12.47 新增：服务与包安全的回归——「一句话就能用」的能力，配一条「用错了会怎样」。

为什么有这条：0.12.46 及以前，`服务.HTTP` 是全项目最诱人的一句话能力，
但没人会去想「连上不发数据会怎样」「回一张 PNG 会怎样」。四个真问题都是这么漏的：

1. accept 出来的新 socket 没有超时 → `nc 127.0.0.1 8080` 什么都不发，服务永久卡死；
2. `回文件` 用 UTF-8 文本模式读文件 → PNG/JPEG 必崩，抛的还不是 OSError，客户端只收到空响应；
3. `回文件` 不检查路径 → `请.回文件("静态" + 请.路径())` 一个 `../` 就读到根目录之外；
4. `Content-Length: abc` 直接 ValueError，`Content-Length: 999999999` 能把内存吃干。

包管理补两样：清单里的 sha256 校验和（装之前核对）、直链下载的大小上限。
数据库补一样：语句缓存原来没有上限。

作者：青瓷听雨（用户要求，2026-12-29）
"""
import os
import socket
import sys
import tempfile
import threading
import time

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

from zwyy import 服务                      # noqa: E402
from zwyy import 包管理                     # noqa: E402
from zwyy import 数据库                     # noqa: E402
from zwyy.数据库 import 库对象              # noqa: E402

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


# ─────────────────────────── 服务：响应打包 ───────────────────────────

def 测打包响应():
    图 = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
    原 = 服务._打包响应(200, 图, "image/png")
    体 = 原.split(b"\r\n\r\n", 1)[1]
    检查("bytes 正文原样发出去，没被 str() 变成 b'…' 字面量", 体 == 图,
         f"实际 {体[:24]!r}")
    检查("Content-Length 按字节算", f"Content-Length: {len(图)}".encode() in 原)
    检查("图片类型头没被改掉", b"Content-Type: image/png" in 原, 原[:120])
    文本 = 服务._打包响应(200, "你好", "text/plain; charset=utf-8")
    检查("str 正文照旧按 UTF-8 编码", 文本.endswith("你好".encode("utf-8")))


# ─────────────────────────── 服务：静态路径越界 ───────────────────────────

def 测安全路径():
    d = tempfile.mkdtemp(prefix="zy_static_")
    站 = os.path.join(d, "网站")
    os.makedirs(站, exist_ok=True)
    with open(os.path.join(站, "a.txt"), "w", encoding="utf-8") as f:
        f.write("hi")
    with open(os.path.join(d, "秘密.txt"), "w", encoding="utf-8") as f:
        f.write("不该被读到")

    实, 越界 = 服务._安全路径(站, "a.txt")
    检查("正常路径不越界", (not 越界) and 实.endswith("a.txt"), f"{实} 越界={越界}")

    _, 越界 = 服务._安全路径(站, "../秘密.txt")
    检查("`../` 越界", 越界)

    _, 越界 = 服务._安全路径(站, "../../../../etc/passwd")
    检查("多级 `../../..` 越界", 越界)

    _, 越界 = 服务._安全路径(站, os.path.join(d, "秘密.txt"))
    检查("绝对路径被当相对路径处理，跑不出根", not 越界)

    实, 越界 = 服务._安全路径(站, "子/../a.txt")
    检查("`子/..` 回到根内不算越界", (not 越界) and 实.endswith("a.txt"), f"{实} {越界}")

    # 真的发一次：越界必须是 403，不是 404、更不是把内容发出去
    左, 右 = socket.socketpair()
    try:
        连 = 服务.请求对象(右, ("127.0.0.1", 0), 读=False)
        连._回静态文件(None, ["../秘密.txt", 站], None, None)
        回 = 左.recv(65536)
        检查("越界请求回 403", 回.startswith(b"HTTP/1.1 403"), 回[:40])
        检查("越界请求没把内容发出去", "不该被读到".encode() not in 回)
    finally:
        左.close()
        右.close()


# ─────────────────────────── 服务：请求解析 ───────────────────────────

def 一对套接字():
    左, 右 = socket.socketpair()
    左.settimeout(0.5)
    右.settimeout(0.5)
    return 左, 右


def 测读请求的坏头():
    左, 右 = 一对套接字()
    try:
        左.sendall(b"POST /x HTTP/1.1\r\nHost: a\r\nContent-Length: abc\r\n\r\n")
        请求 = 服务._读请求(右)
        检查("Content-Length 非数字不抛异常", isinstance(请求, dict), repr(请求))
        检查("非数字按「没有正文」处理", 请求 and 请求.get("正文") == "",
             repr(请求 and 请求.get("正文")))
        检查("非数字不标超限", 请求 and not 请求.get("超限"))
    finally:
        左.close()
        右.close()

    左, 右 = 一对套接字()
    try:
        左.sendall(b"POST /x HTTP/1.1\r\nContent-Length: 999999999\r\n\r\n")
        起 = time.time()
        请求 = 服务._读请求(右)
        耗时 = time.time() - 起
        检查("超大 Content-Length 标成 超限", 请求 and 请求.get("超限") is True,
             repr(请求 and 请求.get("超限")))
        检查("超限时不等正文（0.5s 内返回）", 耗时 < 0.5, f"{耗时:.2f}s")
    finally:
        左.close()
        右.close()


# ─────────────────────────── 服务：空连接不能打死服务 ───────────────────────────

class _假服务:
    def __init__(self, 监听套):
        self.监听 = type("监听", (), {"套接字": 监听套})()
        self.停标志 = threading.Event()
        self.出错 = None


def 测空连接不阻塞():
    旧 = 服务.单请求超时
    服务.单请求超时 = 1.0
    监听套 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    监听套.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    监听套.bind(("127.0.0.1", 0))
    监听套.listen(8)
    监听套.settimeout(0.2)
    端口 = 监听套.getsockname()[1]
    假 = _假服务(监听套)
    收到的 = []

    def 单次处理(I2, 节点, 套, 址, 处理):
        try:
            套.recv(4096)                       # 学真实现：先读；不发数据就在这里等超时
            套.sendall(服务._打包响应(200, "ok", "text/plain; charset=utf-8"))
            收到的.append(址)
        finally:
            套.close()

    线 = threading.Thread(target=服务._循环体,
                        args=(假, None, None, None, 单次处理), daemon=True)
    线.start()
    沉默 = 正常 = None
    try:
        time.sleep(0.3)                          # 让 accept 先跑起来
        沉默 = socket.create_connection(("127.0.0.1", 端口), timeout=2)
        time.sleep(1.4)                          # 比 单请求超时(1.0) 更久
        正常 = socket.create_connection(("127.0.0.1", 端口), timeout=3)
        正常.sendall(b"GET / HTTP/1.1\r\nHost: a\r\n\r\n")
        回 = 正常.recv(4096)
        检查("一个连接连上不发数据，之后第二个人照样能拿到响应", b"200" in 回, repr(回[:60]))
        检查("沉默连接只让这一个请求报错，服务本身没错", 假.出错 is not None,
             repr(假.出错))
    finally:
        假.停标志.set()
        for s in (沉默, 正常):
            try:
                s.close()
            except Exception:
                pass
        监听套.close()
        服务.单请求超时 = 旧


# ─────────────────────────── 包管理：校验和 ───────────────────────────

def 测包校验():
    d = tempfile.mkdtemp(prefix="zy_pkg_")
    with open(os.path.join(d, "单位.zwyy"), "w", encoding="utf-8") as f:
        f.write("定义 加（a：整数，b：整数）-> 整数：\n    返回 a + b\n")
    一 = 包管理.目录指纹(d)
    二 = 包管理.目录指纹(d)
    检查("同一个目录两次指纹一致", 一 == 二, f"{一} vs {二}")
    检查("指纹带 sha256: 前缀且长度对", 一.startswith("sha256:") and len(一) == 71, 一)

    通过, 期望, _ = 包管理.核对校验(d, {"校验": 一})
    检查("校验和对得上就通过", 通过 and 期望 == 一)

    with open(os.path.join(d, "单位.zwyy"), "a", encoding="utf-8") as f:
        f.write("\n# 偷偷改了一行\n")
    通过, 期望, 实际 = 包管理.核对校验(d, {"校验": 一})
    检查("内容被改过就拒绝", (not 通过) and 实际 != 期望, f"{期望[:16]} / {实际[:16]}")

    通过, _, _ = 包管理.核对校验(d, {"校验": ""})
    检查("老包没有校验字段时照装（不误伤）", 通过)

    d2 = tempfile.mkdtemp(prefix="zy_manifest_")
    with open(os.path.join(d2, "单位.zwyy"), "w", encoding="utf-8") as f:
        f.write("常量 A = 1\n")
    值 = 包管理.算校验(d2)
    包管理.写清单(d2, "单位", "0.1.0", "测试包", "单位.zwyy", None, 值)
    读回 = 包管理.读清单(d2)
    检查("清单里的 校验 能写能读",
         (读回 or {}).get("校验") == 值.lstrip("sha256:"), repr((读回 or {}).get("校验")))
    检查("清单文件自己不参与指纹，写完校验和仍然对得上",
         包管理.核对校验(d2, 读回)[0])

    检查("直链下载有大小上限（200MB）", 包管理.包大小上限 == 200 * 1024 * 1024,
         包管理.包大小上限)


# ─────────────────────────── 数据库：缓存上限 ───────────────────────────

def 测数据库缓存():
    import sqlite3
    连 = sqlite3.connect(":memory:")
    库 = 库对象(连)
    for i in range(900):
        库.游标(f"select {i}")
    检查("900 条不同 SQL 之后缓存不超过 512", len(库.缓存) <= 数据库.缓存上限,
         str(len(库.缓存)))
    检查("淘汰后缓存里留的是最近的", "select 899" in 库.缓存)
    旧未中 = 库.未中
    库.游标("select 0")
    检查("被淘汰的语句重来会重新编译（未中 +1）", 库.未中 == 旧未中 + 1)
    库.游标("select 899")
    检查("缓存里的语句仍然命中", 库.命中 > 0)
    连.close()


# ─────────────────────────── 帮助表不能整片消失 ───────────────────────────


def 测帮助表():
    """`帮助_扩展` 一写错就会被 `帮助.全部()` 的 `except: pass` 整片吞掉（0.12.47 真发生过）。"""
    from zwyy import 帮助
    表 = 帮助.全部()
    检查("帮助表规模正常（不是被吞掉后的 164 条）", len(表) >= 300, f"{len(表)} 条")
    检查("请求.回文件 在帮助里", "请求.回文件" in 表)
    检查("请求.回静态文件 在帮助里", "请求.回静态文件" in 表)


def main():
    测打包响应()
    测帮助表()
    测安全路径()
    测读请求的坏头()
    测空连接不阻塞()
    测包校验()
    测数据库缓存()
    print(f"\n服务与包安全：{对} 过 / {错} 挂")
    return 0 if 错 == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
