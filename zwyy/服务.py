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

import os
import socket
import sys
import threading

from .值 import 内置函数, 模块, 类型名
from .内置 import _错, _个

# 一个连接最多占多久（秒）：连上却不发数据的客户端不能把整个服务占死。
# 原来 accept 出来的新 socket 没有超时，`nc 127.0.0.1 8080` 就能让服务永久卡死。
单请求超时 = 30.0

# 请求体上限：请求头有 1MB 上限，正文原来一个上限都没有，慢慢地滴就能把内存吃干。
请求体上限 = 16 * 1024 * 1024


class 监听对象:
    def __init__(self, 套接字, 端口):
        self.套接字 = 套接字
        self.端口 = 端口

    def 关闭(self):
        """`使用 听 = 服务.监听(9000)：` 出块时自动调。"""
        try:
            self.套接字.close()
        except OSError:
            pass
        return None

    def __repr__(self):
        return f"<监听 {self.端口}>"


class 连接对象:
    def __init__(self, 套接字, 地址):
        self.套接字 = 套接字
        self.地址 = 地址

    def 关闭(self):
        """`使用 连 = 服务.接受(听)：` 出块时自动调。"""
        try:
            self.套接字.close()
        except OSError:
            pass
        return None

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

    def 关闭(self):
        """`使用 服 = 服务.后台HTTP(8080, 处理)：` 出块时自动调，
        等价于 `服务.停(服)`：置停标志、关监听、等后台线程收尾。"""
        停 = getattr(self, "停标志", None)
        if 停 is not None:
            停.set()
        监 = getattr(self, "监听", None)
        if 监 is not None:
            监.关闭()
        线 = getattr(self, "线程", None)
        if 线 is not None and 线 is not threading.current_thread() and 线.is_alive():
            线.join(timeout=3)
        return None

    def __repr__(self):
        return f"<服务 端口{self.端口}>"


class 请求对象:
    """一次 HTTP 请求（0.12.22）。

    和 C 原生版同名同语义，两边可以写成一份代码：
        请 = 服务.等请求(服)
        显示 请.路径()
        请.回文本("你好")
    方法都挂成 `内置函数`，这样 `请.路径()` 在解释器里也能直接调。
    """

    def __init__(self, 套接字, 地址, 读=True):
        self.套接字 = 套接字
        self.地址 = 地址
        self.法 = ""
        self.路 = "/"
        self.查 = ""
        self.头文 = ""
        self.体 = ""
        self.已回 = False
        if 读:
            self._读()
        self.路径 = 内置函数("路径", lambda I, 参, 标, n: self.路)
        self.方法 = 内置函数("方法", lambda I, 参, 标, n: self.法)
        self.正文 = 内置函数("正文", lambda I, 参, 标, n: self.体)
        self.体长 = 内置函数("体长", lambda I, 参, 标, n: len(self.体))
        self.查询 = 内置函数("查询", self._取查询)
        self.头 = 内置函数("头", self._取头)
        self.回 = 内置函数("回", self._回)
        self.回文本 = 内置函数("回文本", self._回文)
        self.回页面 = 内置函数("回页面", self._回页)
        self.回JSON = 内置函数("回JSON", self._回JSON)
        self.回文件 = 内置函数("回文件", self._回文件)
        self.回静态文件 = 内置函数("回静态文件", self._回静态文件)
        self.关闭 = 内置函数("关闭", self._关闭)

    def __repr__(self):
        return f"<请求 {self.法} {self.路}>"

    def _读(self):
        套 = self.套接字
        块 = b""
        while b"\r\n\r\n" not in 块:
            收 = 套.recv(8192)
            if not 收:
                break
            块 += 收
            if len(块) > (1 << 20):
                break
        头尾 = 块.find(b"\r\n\r\n")
        if 头尾 < 0:
            self.头文 = 块.decode("utf-8", "replace")
            余 = b""
        else:
            self.头文 = 块[:头尾].decode("utf-8", "replace")
            余 = 块[头尾 + 4:]
        行们 = self.头文.split("\r\n")
        if 行们 and 行们[0]:
            段 = 行们[0].split(" ")
            if len(段) >= 2:
                self.法 = 段[0]
                目 = 段[1]
                if "?" in 目:
                    目, self.查 = 目.split("?", 1)
                from urllib.parse import unquote
                self.路 = unquote(目) or "/"
        要 = 0
        for 行 in 行们[1:]:
            if ":" in 行:
                键, 值 = 行.split(":", 1)
                if 键.strip().lower() == "content-length":
                    try:
                        要 = int(值.strip() or 0)
                    except ValueError:
                        要 = 0
        体 = 余
        while len(体) < 要:
            收 = 套.recv(min(65536, 要 - len(体)))
            if not 收:
                break
            体 += 收
        self.体 = 体[:要].decode("utf-8", "replace") if 要 else ""

    def _取查询(self, I, 参, 标, n):
        from urllib.parse import unquote_plus
        名 = str(参[0]) if 参 else ""
        for 段 in self.查.split("&"):
            if "=" not in 段:
                continue
            键, 值 = 段.split("=", 1)
            # 键也要解码后比：浏览器把中文键转成 %E5%90%8D 这种
            if unquote_plus(键) == 名:
                return unquote_plus(值)
        return ""

    def _取头(self, I, 参, 标, n):
        名 = str(参[0]).lower() if 参 else ""
        for 行 in self.头文.split("\r\n")[1:]:
            if ":" in 行:
                键, 值 = 行.split(":", 1)
                if 键.strip().lower() == 名:
                    return 值.strip()
        return ""

    def _发(self, 状态, 正文, 类型):
        if self.已回:
            return
        self.已回 = True
        try:
            self.套接字.sendall(
                _打包响应(int(状态), 正文, str(类型)))
        except OSError:
            pass
        try:
            self.套接字.close()
        except OSError:
            pass

    def _回(self, I, 参, 标, n):
        if len(参) < 2:
            _错(I, n, "`回` 要写 `请.回(状态, 类型, 正文)` 三个参数")
        状态 = int(参[0]) if 参 else 200
        类型 = str(参[1]) if len(参) > 1 else "text/plain; charset=utf-8"
        正文 = str(参[2]) if len(参) > 2 else ""
        self._发(状态, 正文, 类型)
        return None

    def _回文(self, I, 参, 标, n):
        self._发(200, str(参[0]) if 参 else "", "text/plain; charset=utf-8")
        return None

    def _回页(self, I, 参, 标, n):
        self._发(200, str(参[0]) if 参 else "", "text/html; charset=utf-8")
        return None

    def _回JSON(self, I, 参, 标, n):
        import json
        文 = json.dumps(参[0] if 参 else None, ensure_ascii=False)
        self._发(200, 文, "application/json; charset=utf-8")
        return None

    def _回文件(self, I, 参, 标, n):
        路 = str(参[0]) if 参 else ""
        后缀 = 路.rsplit(".", 1)[-1].lower() if "." in 路 else ""
        类型 = {"html": "text/html; charset=utf-8",
                "htm": "text/html; charset=utf-8",
                "css": "text/css; charset=utf-8",
                "js": "application/javascript; charset=utf-8",
                "json": "application/json; charset=utf-8",
                "png": "image/png", "jpg": "image/jpeg",
                "jpeg": "image/jpeg", "svg": "image/svg+xml",
                "txt": "text/plain; charset=utf-8"}.get(
                    后缀, "application/octet-stream")
        try:
            with open(路, "rb") as f:
                正文 = f.read()
        except (OSError, ValueError):      # ValueError：路径里有 NUL 之类
            self._发(404, "404 没有这个文件", "text/plain; charset=utf-8")
            return None
        self._发(200, 正文, 类型)
        return None

    def _回静态文件(self, I, 参, 标, n):
        """`请.回静态文件(相对路径, 根目录)`：越界一律 403，安全是默认，不靠调用方自觉。"""
        相对 = str(参[0]) if 参 else ""
        根 = str(参[1]) if len(参) > 1 else "."
        实, 越界 = _安全路径(根, 相对)
        if 越界:
            self._发(403, "403 越界了（路径跑出了根目录）", "text/plain; charset=utf-8")
            return None
        return self._回文件(I, [实], 标, n)

    def _关闭(self, I, 参, 标, n):
        try:
            self.套接字.close()
        except OSError:
            pass
        return None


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


def _安全路径(根, 相对):
    """把「根目录 + 相对路径」归一化，返回 (真实路径, 是否越界)。

    越界判据用 realpath + 前缀带分隔符，`..`、绝对路径、软链跳出都拦得住。
    """
    根实 = os.path.realpath(str(根))
    相对 = str(相对 or "").replace("\\", "/").lstrip("/")
    实 = os.path.realpath(os.path.join(根实, 相对))
    if 实 == 根实 or 实.startswith(根实 + os.sep):
        return 实, False
    return 实, True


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
    try:
        长度 = int(头.get("content-length", "0") or 0)
    except ValueError:
        长度 = 0                     # 非数字：当没有正文，别让一个坏头崩掉整个请求
    if 长度 < 0:
        长度 = 0
    超限 = 长度 > 请求体上限
    if 超限:
        长度 = 0                     # 不读正文，交给上面回 413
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
        "超限": 超限,
        "地址": "",
    }


_原因 = {200: "OK", 201: "Created", 204: "No Content", 301: "Moved Permanently",
         302: "Found", 304: "Not Modified", 400: "Bad Request", 401: "Unauthorized",
         403: "Forbidden", 404: "Not Found", 405: "Method Not Allowed",
         408: "Request Timeout", 413: "Payload Too Large",
         500: "Internal Server Error", 502: "Bad Gateway", 503: "Service Unavailable"}


def _打包响应(状态, 正文, 类型="text/plain; charset=utf-8"):
    if isinstance(正文, bytes):
        体 = 正文
    elif isinstance(正文, str):
        体 = 正文.encode("utf-8")
    else:
        体 = str(正文).encode("utf-8")
    头 = [f"HTTP/1.1 {状态} {_原因.get(状态, 'OK')}",
           f"Content-Type: {类型}",
           f"Content-Length: {len(体)}",
           "Connection: close", "", ""]
    return "\r\n".join(头).encode("utf-8") + 体


_钩子 = {}          # _模块服务 初始化时把 _单次处理 注册进来，测试也能替换


def _循环体(服务, 处理, I2, 节点, 单次处理=None):
    """accept → 处理 → 回到 accept。抽成模块级函数，测试才好直接拉起来跑。

    单次处理 为 None 时用 _模块服务 里注册的那个（正常路径）；测试可以塞自己的。
    """
    if 单次处理 is None:
        单次处理 = _钩子.get("单次处理")
        if 单次处理 is None:
            raise RuntimeError("服务还没有初始化，_单次处理 没注册上")
    while not 服务.停标志.is_set():
        try:
            套, 址 = 服务.监听.套接字.accept()
        except socket.timeout:
            continue
        except OSError:
            break
        套.settimeout(单请求超时)        # 监听 socket 的超时不会继承给 accept 出来的新 socket
        try:
            单次处理(I2, 节点, 套, 址, 处理)
        except Exception as e:          # 一次请求崩了，不能拖垮整个服务
            服务.出错 = e
            print(f"处理请求出错：{type(e).__name__}: {e}", file=sys.stderr)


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

    def 开服务(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 2, "开服务")
        端口 = 参[0]
        if not isinstance(端口, int) or isinstance(端口, bool):
            _错(I2, 节点, f"`开服务` 要端口号（整数），这里是「{类型名(端口)}」")
        地址 = 参[1] if len(参) > 1 else "0.0.0.0"
        try:
            套 = _造监听(端口, 地址)
        except OSError as e:
            _错(I2, 节点, f"端口 {端口} 用不了：{e}",
                "换个端口（比如 8000、8080、9000）")
        return 监听对象(套, 端口)

    def 等请求(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "等请求")
        列 = _要监听(I2, 节点, 参[0])
        while True:
            try:
                套, 址 = 列.套接字.accept()
                套.settimeout(30)
                return 请求对象(套, 址)
            except socket.timeout:
                continue
            except OSError as e:
                _错(I2, 节点, f"等请求失败：{e}", "监听是不是已经被关掉了")

    def 解码(I2, 参, 标, 节点):
        from urllib.parse import unquote_plus
        return unquote_plus(str(参[0]) if 参 else "")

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
            连.套接字.sendall(_打包响应(int(状态), 正文, str(类型)))
        except OSError:
            pass

    def _单次处理(I2, 节点, 套, 址, 处理):
        连 = 连接对象(套, 址)      # 请求由下面 _读请求 读，连只负责回写
        try:
            try:
                请求 = _读请求(套)
            except socket.timeout:
                _应答复用函数(I2, 节点, 连,
                          {"状态": 408, "正文": "408 等太久没收到完整请求"})
                return
            if 请求 is None:
                return
            请求["地址"] = f"{址[0]}:{址[1]}"
            if 请求.get("超限"):
                _应答复用函数(I2, 节点, 连,
                          {"状态": 413, "正文": "413 请求体太大（上限 16MB）"})
                return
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

    _钩子["单次处理"] = _单次处理
    _钩子["应答复用"] = _应答复用函数

    def _循环(服务, 处理, I2, 节点):
        _循环体(服务, 处理, I2, 节点, _单次处理)

    def _停服务(服务):
        # 和句柄上的 `关闭（）` 是同一段逻辑，别写两份
        服务.关闭()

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
        "开服务": 内置函数("开服务", 开服务),
        "开服务器": 内置函数("开服务", 开服务),
        "等请求": 内置函数("等请求", 等请求),
        "解码": 内置函数("解码", 解码),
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
