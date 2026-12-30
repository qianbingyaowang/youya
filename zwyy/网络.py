# -*- coding: utf-8 -*-
"""幼雅 · 网络（requests 的中文化等价物，零第三方依赖）

用法只有三个动词：获取 / 发送 / 下载。
返回一律是字典：`状态`（200 之类）、`文本`（内容）、`头`（响应头，键小写）。

和 requests 的取舍：
- 不做 `响应.json()`：幼雅里就是 `解析JSON(响应["文本"])`，一步能看清在干什么。
- 4xx / 5xx 不抛异常，照常把 状态 和 文本 给你——HTTP 错误也是正常响应，
  该不该当错误由你的代码决定（`如果 响应["状态"] >= 400: …`）。
- 连不上、域名解析失败、超时，才报运行错，并且中文说清楚是哪种。
"""

import os
import shutil
import socket
import urllib.error
import urllib.parse
import urllib.request

from .值 import 内置函数, 模块

默认超时 = 10.0
# `获取` / `发送` 是把响应体读进内存的，必须封顶；要下大文件请用 `下载`（边收边写）。
默认最多字节 = 64 * 1024 * 1024
默认头 = {
    "User-Agent": "ZhuYa/0.11.0 (+zwyy; zh-CN)",
    "Accept": "*/*",
}


def _错(I, 节点, 消息, 提示=""):
    I.运行错(消息, 节点, 提示)


# ---------------------------------------------------------------- 证书
# Windows 上偶尔会碰到「系统根证书 store 里没这条链」：
#   [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get local issuer certificate
# 大多数情况是这台 Python 自带的证书包太旧 / 被精简了。三条出路，按顺序试：
#   1. 装了 certifi 就叠上它的 cacert.pem（最省事，跨平台都对）
#   2. 环境变量 ZWYY_不验证书=1 —— 明确放弃验签（自签/内网站点用这个）
#   3. 都没有就老实报错，把原因写清楚，别只说「请求失败」
_上下文缓存 = {}


def _取上下文():
    """https 用的 SSLContext（按「验 / 不验」两种各缓存一份）。"""
    不验 = os.environ.get("ZWYY_不验证书", "").strip() not in ("", "0", "假", "false")
    键 = "不验" if 不验 else "验"
    if 键 in _上下文缓存:
        return _上下文缓存[键]
    import ssl
    if 不验:
        上下文 = ssl._create_unverified_context()
    else:
        上下文 = ssl.create_default_context()
        try:
            import certifi
            路径 = certifi.where()
            if 路径 and os.path.isfile(路径):
                上下文.load_verify_locations(cafile=路径)
        except Exception:
            pass
    _上下文缓存[键] = 上下文
    return 上下文


def _是证书错(文):
    return ("CERTIFICATE_VERIFY_FAILED" in 文
            or "certificate verify failed" in 文
            or "unable to get local issuer certificate" in 文)


def _头字典(对):
    """响应头是 email.message 那种，一对一对取，别用 .items()。"""
    出 = {}
    for 键, 值 in (对 or []):
        出[str(键).lower()] = str(值)
    return 出


def _请求(I, 节点, 网址, 头, 数据=None, 方法=None, 超时=默认超时,
          最多字节=默认最多字节):
    if not isinstance(网址, str) or not 网址.strip():
        _错(I, 节点, "网址要写成文本，比如 \"https://example.com\"",
            "先去浏览器里确认这个地址能打开")
    网址 = 网址.strip()
    if not (网址.startswith("http://") or 网址.startswith("https://")):
        _错(I, 节点, f"网址要带 http:// 或 https://，这里是「{网址}」",
            "写成 \"https://\" + 域名 的形式")
    合头 = dict(默认头)
    if 头 is not None:
        if not isinstance(头, dict):
            _错(I, 节点, "请求头要写成字典，比如 {\"User-Agent\": \"幼雅\"}",
                "不写就直接省掉这个参数")
        for 键, 值 in 头.items():
            合头[str(键)] = str(值)
    体 = None
    if 数据 is not None:
        体 = 数据.encode("utf-8") if isinstance(数据, str) else bytes(数据)
    if 方法 is not None:
        if not isinstance(方法, str):
            _错(I, 节点, "方法要写成文本，比如 \"POST\"")
        方法 = 方法.upper()
    elif 体 is None:
        方法 = "GET"
    else:
        方法 = "POST"
    请 = urllib.request.Request(网址, data=体, headers=合头, method=方法)
    try:
        上下文 = _取上下文() if 网址.lower().startswith("https://") else None
        with urllib.request.urlopen(请, timeout=超时, context=上下文) as 响:
            原 = 响.read(最多字节 + 1)
            if len(原) > 最多字节:
                _错(I, 节点,
                    f"响应太大（超过 {最多字节 // 1024 // 1024} MB）：{网址}",
                    "要下大文件请用 `网络.下载`，它会边收边写，不会把整份塞进内存")
            状态 = 响.status
            头对 = 响.headers
    except urllib.error.HTTPError as e:
        原 = e.read(最多字节 + 1)
        状态 = e.code
        头对 = e.headers
    except urllib.error.URLError as e:
        因 = getattr(e, "reason", e)
        文 = str(因)
        if "Name or service not known" in 文 or "getaddrinfo" in 文:
            _错(I, 节点, f"找不到这个域名：{网址}",
                "检查域名拼写，或本机是否连着网")
        elif "timed out" in 文 or "timeout" in 文.lower():
            _错(I, 节点, f"等太久没回应（超过 {超时} 秒）：{网址}",
                "换个网络，或者确认对方站点没挂")
        elif "Connection refused" in 文:
            _错(I, 节点, f"对方拒绝了连接：{网址}",
                "地址对不对？端口开没开？")
        elif _是证书错(文):
            _错(I, 节点, f"对方站点的证书验不过：{网址}",
                "这台机器的证书包不全（Windows 上常见）。三条路："
                "① pip install certifi 后重跑；"
                "② 设环境变量 ZWYY_不验证书=1 放弃验签（只对可信内网站点这么干）；"
                "③ 确认是不是对方证书过期了")
        else:
            _错(I, 节点, f"请求失败：{文}", f"网址：{网址}")
    except (TimeoutError, socket.timeout):    # 3.9 上 urllib 抛的是 socket.timeout
        _错(I, 节点, f"等太久没回应（超过 {超时} 秒）：{网址}")
    try:
        文本 = 原.decode("utf-8")
    except UnicodeDecodeError:
        try:
            文本 = 原.decode("gbk")
        except UnicodeDecodeError:
            文本 = 原.decode("utf-8", "replace")
    return {
        "状态": 状态,
        "文本": 文本,
        "头": _头字典(头对.items() if 头对 else []),
        "字节": len(原),
    }


def _模块网络(I):
    def 获取(I2, 参, 标, 节点):
        网址 = 参[0] if len(参) > 0 else ""
        头 = 参[1] if len(参) > 1 else None
        超时 = 标.get("超时", 默认超时)
        最多 = 标.get("最多字节", 默认最多字节)
        return _请求(I2, 节点, 网址, 头, None, "GET", 超时, 最多)

    def 发送(I2, 参, 标, 节点):
        网址 = 参[0] if len(参) > 0 else ""
        数据 = 参[1] if len(参) > 1 else ""
        方法 = 参[2] if len(参) > 2 else None
        头 = 参[3] if len(参) > 3 else None
        超时 = 标.get("超时", 默认超时)
        最多 = 标.get("最多字节", 默认最多字节)
        return _请求(I2, 节点, 网址, 头, 数据, 方法, 超时, 最多)

    def 下载(I2, 参, 标, 节点):
        网址 = 参[0] if len(参) > 0 else ""
        保存到 = 参[1] if len(参) > 1 else ""
        超时 = 标.get("超时", 默认超时)
        目录 = os.path.dirname(os.path.abspath(保存到)) if 保存到 else ""
        if 目录 and not os.path.isdir(目录):
            os.makedirs(目录, exist_ok=True)
        # 下载要原样字节，不收文本。证书上下文必须和 `获取` 走同一套，
        # 否则文档里那句「设 ZWYY_不验证书=1 就能过」对下载是空话。
        上下文 = _取上下文() if 网址.lower().startswith("https://") else None
        请 = urllib.request.Request(网址, headers=dict(默认头), method="GET")
        try:
            # 边收边写：4GB 的文件就是 4GB 的硬盘，而不是 4GB 的内存
            with urllib.request.urlopen(请, timeout=超时, context=上下文) as 响2, \
                    open(保存到, "wb") as f:
                shutil.copyfileobj(响2, f, length=1024 * 1024)
        except (TimeoutError, socket.timeout):
            _错(I2, 节点, f"等太久没回应（超过 {超时} 秒）：{网址}")
        except Exception as e:
            _错(I2, 节点, f"下载失败：{e}", f"网址：{网址}")
        return 保存到

    def 编码参数(I2, 参, 标, 节点):
        字典 = 参[0] if 参 else None
        if not isinstance(字典, dict):
            _错(I2, 节点, "`编码参数` 要一个字典，比如 {\"词\": \"青瓷\"}",
                "显示 网络.编码参数({\"页\": 2})")
        return urllib.parse.urlencode({str(k): v for k, v in 字典.items()})

    def 解码参数(I2, 参, 标, 节点):
        串 = 参[0] if 参 else ""
        if not isinstance(串, str):
            _错(I2, 节点, "`解码参数` 要文本，比如 \"页=2&词=青瓷\"")
        对 = urllib.parse.parse_qsl(串.lstrip("?"), keep_blank_values=True)
        出 = {}
        for 键, 值 in 对:
            出[键] = 值
        return 出

    def 获取JSON(I2, 参, 标, 节点):
        网址 = 参[0] if len(参) > 0 else ""
        头 = 参[1] if len(参) > 1 else None
        超时 = 标.get("超时", 默认超时)
        响 = _请求(I2, 节点, 网址, 头, None, "GET", 超时)
        import json as _json
        try:
            return _json.loads(响["文本"])
        except ValueError as e:
            _错(I2, 节点, f"这个地址回的不是 JSON：{e}",
                f"状态 {响['状态']}；前 200 字：{响['文本'][:200]}")

    return 模块("网络", {
        "获取JSON": 内置函数("获取JSON", 获取JSON),
        "获取": 内置函数("获取", 获取),
        "发送": 内置函数("发送", 发送),
        "下载": 内置函数("下载", 下载),
        "编码参数": 内置函数("编码参数", 编码参数),
        "解码参数": 内置函数("解码参数", 解码参数),
    })
