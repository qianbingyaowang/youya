# -*- coding: utf-8 -*-
"""幼雅 · 服务（TCP 服务器 + HTTP 服务器）

两台机器的距离，用这些词拉近：

    # 一句话开个网页服务
    服务.HTTP(8080, 处理)

    # 想要自己的协议，就下到 TCP 这一层
    监听 = 服务.监听(9000)
    连接 = 服务.接受(监听)
    请求 = 服务.接收(连接)
    服务.发送(连接, "收到：" + 请求)
    服务.关闭(连接)

`处理` 是一个幼雅函数，收一个「请求字典」，返回文本（当网页正文）或
`【“状态”：200，“正文”：“…”，“类型”：“text/html; 字符集=utf-8”】`。
HTTP 服务是阻塞的：最后一行写服务.HTTP，程序就守在那儿。
想让它后台跑，用 `服务.后台HTTP(端口, 处理)`，返回的句柄交给 `服务.停(句柄)`。
"""

import socket
import threading

from .值 import 内置函数, 模块, 类型名
from .内置 import _错, _个


class 监听对象:
    def __init__(self, 套接字, 端口):
        self.套接字 = 套接字
        self.端口 = 端口

    def __repr__(self):
        return f"<监听 {self.端口}>"


class 连接对象:
    def __init__(self, 套接字, 地址):
        self.套接字 = 套接字
        self.地址 = 地址

    def __repr__(self):
        return f"<连接 {self.地址[0]}:{self.地址[1]}>"


class 服务对象:
    def __init__(self, 端口, 处理, 监听):
        self.端口 = 端口
        self.处理 = 处理
        self.监听 = 监听
        self.停标志 = threading.Event()
        self.线程 = None
        self.出错 = None

    def __repr__(self):
        return f"<服务 端口{self.端口}>"


def _要监听(I, 节点, 对象):
    if not isinstance(对象, 监听对象):
        _错(I, 节点,
            f"这里要一个监听（`服务.监听(端口)` 的返回值），这里是「{类型名(对象)}」",
            "先 监听 = 服务.监听(8080)")
    return 对象


def _要连接(I, 节点, 对象):
    if not isinstance(对象, 连接对象):
        _错(I, 节点,
            f"这里要一个连接（`服务.接受(监听)` 的返回值），这里是「{类型名(对象)}」",
            "先 连接 = 服务.接受(监听)")
    return 对象


def _造监听(端口, 地址):
    套 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    套.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    套.bind((地址, 端口))
    套.listen(16)
    套.settimeout(1.0)
    return 套


def _读请求(套):
    """把一个 HTTP 请求读全：请求行 + 头 + 正文。"""
    数据 = b""
    while b"\r\n\r\n" not in 数据 and b"\n\n" not in 数据:
        块 = 套.recv(4096)
        if not 块:
            return None
        数据 += 块
        if len(数据) > 1024 * 1024:
            break
    头段, _, 余下 = 数据.partition(b"\r\n\r\n")
    if not 余下 and b"\n\n" in 数据:
        头段, _, 余下 = 数据.partition(b"\n\n")
    行们 = 头段.decode("utf-8", "replace").replace("\r\n", "\n").split("\n")
    请求行 = 行们[0].split(" ") if 行们 else []
    方法 = 请求行[0] if 请求行 else "GET"
    路径 = 请求行[1] if len(请求行) > 1 else "/"
    头 = {}
    for 行 in 行们[1:]:
        if ":" in 行:
            k, _, v = 行.partition(":")
            头[k.strip().lower()] = v.strip()
    长度 = int(头.get("content-length", "0") or 0)
    正文 = 余下
    while len(正文) < 长度:
        块 = 套.recv(4096)
        if not 块:
            break
        正文 += 块
    路径纯, _, 查询 = 路径.partition("?")
    参数 = {}
    if 查询:
        for 对 in 查询.split("&"):
            if not 对:
                continue
            k, _, v = 对.partition("=")
            from urllib.parse import unquote
            参数[unquote(k)] = unquote(v)
    return {
        "方法": 方法,
        "路径": 路径纯,
        "原始路径": 路径,
        "参数": 参数,
        "头": 头,
        "正文": 正文[:长度].decode("utf-8", "replace") if 长度 else "",
        "地址": "",
    }


_原因 = {200: "OK", 201: "Created", 204: "No Content", 301: "Moved Permanently",
         302: "Found", 304: "Not Modified", 400: "Bad Request", 401: "Unauthorized",
         403: "Forbidden", 404: "Not Found", 405: "Method Not Allowed",
         500: "Internal Server Error", 502: "Bad Gateway", 503: "Service Unavailable"}


def _打包响应(状态, 正文, 类型="text/plain; charset=utf-8"):
    体 = 正文.encode("utf-8") if isinstance(正文, str) else str(正文).encode("utf-8")
    头 = [f"HTTP/1.1 {状态} {_原因.get(状态, 'OK')}",
           f"Content-Type: {类型}",
           f"Content-Length: {len(体)}",
           "Connection: close", "", ""]
    return "\r\n".join(头).encode("utf-8") + 体


def _模块服务(I):
    def 监听(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 2, "监听")
        端口 = 参[0]
        地址 = 参[1] if len(参) > 1 else "0.0.0.0"
        if not isinstance(端口, int) or isinstance(端口, bool):
            _错(I2, 节点, f"`监听` 要端口号（整数），这里是「{类型名(端口)}」",
                "比如 服务.监听(8080)")
        try:
            套 = _造监听(端口, 地址)
        except OSError as e:
            _错(I2, 节点, f"端口 {端口} 用不了：{e}",
                "换个端口（比如 8000、8080、9000），或者检查是不是已经有程序占了它")
        return 监听对象(套, 端口)

    def 接受(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "接受")
        列 = _要监听(I2, 节点, 参[0])
        while True:
            try:
                套, 址 = 列.套接字.accept()
                套.settimeout(None)
                return 连接对象(套, 址)
            except socket.timeout:
                continue
            except OSError as e:
                _错(I2, 节点, f"接受连接失败：{e}", "监听是不是已经 `服务.关闭` 了")

    def 接收(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 2, "接收")
        连 = _要连接(I2, 节点, 参[0])
        最多 = 参[1] if len(参) > 1 else 4096
        if not isinstance(最多, int) or isinstance(最多, bool):
            _错(I2, 节点, "`接收` 的第二个参数是最多读多少字节（整数）")
        try:
            块 = 连.套接字.recv(最多)
        except OSError as e:
            _错(I2, 节点, f"接收失败：{e}", "对方可能已经断开了")
        return 块.decode("utf-8", "replace")

    def 接收字节(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 2, "接收字节")
        连 = _要连接(I2, 节点, 参[0])
        最多 = 参[1] if len(参) > 1 else 4096
        try:
            return list(连.套接字.recv(最多))
        except OSError as e:
            _错(I2, 节点, f"接收失败：{e}")

    def 发送(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 2, "发送")
        连 = _要连接(I2, 节点, 参[0])
        文本 = 参[1]
        if not isinstance(文本, str):
            _错(I2, 节点, "`发送` 的第二个参数要文本")
        try:
            连.套接字.sendall(文本.encode("utf-8"))
        except OSError as e:
            _错(I2, 节点, f"发送失败：{e}", "对方可能已经关掉了连接")
        return None

    def 关闭(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "关闭")
        对象 = 参[0]
        try:
            if isinstance(对象, 连接对象):
                对象.套接字.close()
            elif isinstance(对象, 监听对象):
                对象.套接字.close()
            elif isinstance(对象, 服务对象):
                _停服务(对象)
            else:
                _错(I2, 节点,
                    f"`关闭` 关不了「{类型名(对象)}」，它只知道连接、监听、服务",
                    "比如 服务.关闭(连接)")
        except OSError:
            pass
        return None

    def _应答复用函数(I2, 节点, 连, 返回):
        if isinstance(返回, str):
            状态, 正文, 类型 = 200, 返回, "text/plain; charset=utf-8"
        elif isinstance(返回, dict):
            状态 = 返回.get("状态", 200)
            正文 = 返回.get("正文", "")
            类型 = 返回.get("类型", "text/plain; charset=utf-8")
        elif 返回 is None:
            状态, 正文, 类型 = 200, "", "text/plain; charset=utf-8"
        else:
            状态, 正文, 类型 = 200, str(返回), "text/plain; charset=utf-8"
        try:
            连.套接字.sendall(_打包响应(int(状态), str(正文), str(类型)))
        except OSError:
            pass

    def _单次处理(I2, 节点, 套, 址, 处理):
        连 = 连接对象(套, 址)
        try:
            请求 = _读请求(套)
            if 请求 is None:
                return
            请求["地址"] = f"{址[0]}:{址[1]}"
            try:
                返回 = I2.调用值(处理, [请求], {}, 节点)
            except BaseException as e:
                if type(e).__name__ in ("用户抛出", "幼雅错误"):
                    描 = getattr(e, "对象", None)
                    文本 = getattr(描, "描述", None) or str(e)
                    _应答复用函数(I2, 节点, 连,
                              {"状态": 500, "正文": f"服务里出错了：{文本}"})
                    return
                raise
            _应答复用函数(I2, 节点, 连, 返回)
        finally:
            try:
                套.close()
            except OSError:
                pass

    def _循环(服务, 处理, I2, 节点):
        while not 服务.停标志.is_set():
            try:
                套, 址 = 服务.监听.套接字.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                _单次处理(I2, 节点, 套, 址, 处理)
            except Exception as e:      # 一次请求崩了，不能拖垮整个服务
                服务.出错 = e

    def _停服务(服务):
        服务.停标志.set()
        try:
            服务.监听.套接字.close()
        except OSError:
            pass
        if 服务.线程 is not None and 服务.线程 is not threading.current_thread():
            服务.线程.join(timeout=3)

    def HTTP(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 3, "HTTP")
        端口 = 参[0]
        处理 = 参[1]
        地址 = 参[2] if len(参) > 2 else "0.0.0.0"
        if not isinstance(端口, int) or isinstance(端口, bool):
            _错(I2, 节点, f"`HTTP` 要端口号（整数），这里是「{类型名(端口)}」")
        try:
            套 = _造监听(端口, 地址)
        except OSError as e:
            _错(I2, 节点, f"端口 {端口} 用不了：{e}",
                "换个端口，或者关掉占着它的程序")
        服务 = 服务对象(端口, 处理, 监听对象(套, 端口))
        I2.输出(f"网页服务已开：http://127.0.0.1:{端口}  （Ctrl+C 停）")
        循环线程 = threading.Thread(target=_循环,
                                args=(服务, 处理, _子解释器(I2), 节点), daemon=True)
        循环线程.start()
        服务.线程 = 循环线程
        try:
            循环线程.join()
        except KeyboardInterrupt:
            _停服务(服务)
            I2.输出("网页服务已停")
        return None

    def 后台HTTP(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 3, "后台HTTP")
        端口 = 参[0]
        处理 = 参[1]
        地址 = 参[2] if len(参) > 2 else "0.0.0.0"
        if not isinstance(端口, int) or isinstance(端口, bool):
            _错(I2, 节点, "`后台HTTP` 要端口号（整数）")
        try:
            套 = _造监听(端口, 地址)
        except OSError as e:
            _错(I2, 节点, f"端口 {端口} 用不了：{e}", "换个端口试试")
        服务 = 服务对象(端口, 处理, 监听对象(套, 端口))
        服务.线程 = threading.Thread(target=_循环,
                                 args=(服务, 处理, _子解释器(I2), 节点), daemon=True)
        服务.线程.start()
        return 服务

    def 停(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "停")
        服务 = 参[0]
        if not isinstance(服务, 服务对象):
            _错(I2, 节点, "`停` 要 `服务.后台HTTP` 的返回值")
        _停服务(服务)
        return None

    def 本机地址(I2, 参, 标, 节点):
        try:
            探 = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            探.connect(("223.5.5.5", 80))
            址 = 探.getsockname()[0]
            探.close()
            return 址
        except OSError:
            return "127.0.0.1"

    return 模块("服务", {
        "监听": 内置函数("监听", 监听),
        "接受": 内置函数("接受", 接受),
        "接收": 内置函数("接收", 接收),
        "接收字节": 内置函数("接收字节", 接收字节),
        "发送": 内置函数("发送", 发送),
        "关闭": 内置函数("关闭", 关闭),
        "HTTP": 内置函数("HTTP", HTTP),
        "后台HTTP": 内置函数("后台HTTP", 后台HTTP),
        "停": 内置函数("停", 停),
        "本机地址": 内置函数("本机地址", 本机地址),
    })


def _子解释器(I):
    """服务线程自己用一个解释器实例，调用栈不和主线程抢。"""
    from .运行时 import 解释器
    子 = 解释器(文件=I.文件, 输出流=I.输出流, 错误流=I.错误流,
                程序参数=list(I.程序参数 or []))
    子.全局 = I.全局
    子.行列表 = I.行列表
    子.提示 = I.提示
    return 子
