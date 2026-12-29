# -*- coding: utf-8 -*-
"""幼雅 · 智能（0.12.0）

内置大模型调用，**默认 DeepSeek**。设计取向：

1. 一个动词起步：`智能.问("…")` 就有回答。键从环境变量或 `智能.设键` 来。
2. 厂商用中文名：深索（默认）/ 深索思考 / 欧朋 / 月暗 / 智谱 / 通义 / 本地。
   换一家只改一个参数：`智能.问("…", 厂商="月暗")`。
3. 别的厂商不用改这个文件——用**幼雅自己写的适配器**：
   `智能.用适配器("库/我的适配.zwyy", "某家")`，适配器里只要两个函数：
   `请求(系统, 提示, 模型, 温度) -> 字典(地址/头/体)`、`解析(回) -> 文本`。
4. 让 AI 写幼雅代码：`智能.写代码("…")` 会自动把《AI知识包》塞进系统提示，
   避免模型瞎编语法。知识包也能直接取：`智能.知识包()`。
"""

import io
import json
import os
import socket
import sys
import urllib.error
import urllib.request

from .值 import 内置函数, 模块, 类型名
from .内置 import _错, _个

根目录 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
知识包路径 = os.path.join(根目录, "文档", "AI知识包.md")
适配器示例 = os.path.join(根目录, "库", "智能适配器.zwyy")
配置文件路径 = os.path.join(os.path.expanduser("~"), ".zwyy", "智能.json")

默认厂商 = "深索"
默认超时 = 90.0

厂商表 = {
    "深索": {
        "地址": "https://api.deepseek.com/chat/completions",
        "模型": "deepseek-chat", "键名": "DEEPSEEK_API_KEY",
        "说明": "DeepSeek 官方（默认，便宜、中文好）",
    },
    "深索思考": {
        "地址": "https://api.deepseek.com/chat/completions",
        "模型": "deepseek-reasoner", "键名": "DEEPSEEK_API_KEY",
        "说明": "DeepSeek 推理模型（会先想一段再答，慢但稳）",
    },
    "欧朋": {
        "地址": "https://api.openai.com/v1/chat/completions",
        "模型": "gpt-4o-mini", "键名": "OPENAI_API_KEY",
        "说明": "OpenAI（国内要代理）",
    },
    "月暗": {
        "地址": "https://api.moonshot.cn/v1/chat/completions",
        "模型": "kimi-k2-0905-preview", "键名": "MOONSHOT_API_KEY",
        "说明": "月之暗面 Kimi",
    },
    "智谱": {
        "地址": "https://open.bigmodel.cn/api/paas/v4/chat/completions",
        "模型": "glm-4-plus", "键名": "ZHIPU_API_KEY",
        "说明": "智谱 GLM",
    },
    "通义": {
        "地址": "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
        "模型": "qwen-plus", "键名": "DASHSCOPE_API_KEY",
        "说明": "阿里通义千问",
    },
    "本地": {
        "地址": "http://localhost:11434/v1/chat/completions",
        "模型": "qwen2.5:7b", "键名": "",
        "说明": "本机 Ollama（不用键，先 ollama serve）",
    },
}

# 用户用幼雅写的适配器：名 -> (请求函数, 解析函数, 解释器, 路径, 修改时间)
适配器表 = {}

# 0.12.45：这一份原来把函数定义写成 `函数 名（…）返回 整数：`、还说「没有 0x」，
# 与《AI知识包》和词法实现都对不上——文档缺失时它就是模型看到的唯一说明书，
# 教错一次要影响一批代码。现在与 文档/AI知识包.md 对齐，并由 tests/知识包口径.py 守住。
最小知识包 = """你是幼雅（.zwyy）程序员。幼雅是中文静态类型语言，规则：
- 语句以换行结束，块用全角冒号「：」开头，缩进 4 空格；也允许 C 风花括号 { }；
- 函数定义用 定义：定义 平方（x：整数）-> 整数：；返回类型写 ->，不是 返回；
- 调用用全角括号（）；遍历 序列 中 变量：；条件：如果 条件： … 否则：；循环 i < n：；
- 字符串插值 "{名}"；列表 [1，2]（全角逗号）；字典 【"键"：值】；
- 数字字面量支持 0xFF、0b1010、1_000_000；没有八进制 0o17，没有科学计数法 1e5；
- 输出用 显示 值；标准库：时间 文件 数学 随机 系统 编码 正则 界面 网络 并发 数据库 服务 图像 声音 智能；
- 拿不准就先 帮助 名字 查一下。只输出幼雅代码，不要输出 Python。"""


# ---------------------------------------------------------------- 配置

# 0.12.45：一次 `智能.问` 里 `_允许外发()`、`_取键()` 各读一遍配置，
# 至少 2~3 次磁盘 IO；而配置写坏时静默当成「没有配置」，用户只看到「没有键」。
# 现在按 mtime 缓存，坏 JSON 只在第一次出声提醒（stderr，不进程序输出）。
_配置缓存 = None
_配置指纹 = None
_配置坏过 = False


def _读配置():
    global _配置缓存, _配置指纹, _配置坏过
    try:
        指纹 = os.stat(配置文件路径).st_mtime_ns
    except OSError:
        return {}
    if _配置缓存 is not None and 指纹 == _配置指纹:
        return _配置缓存
    try:
        with io.open(配置文件路径, encoding="utf-8") as f:
            表 = json.load(f)
    except ValueError:
        if not _配置坏过:
            _配置坏过 = True
            print(
                "注意：" + 配置文件路径 + " 不是合法的 JSON，本次按「没有配置」处理；"
                "改好它，或删掉它重新设键。",
                file=sys.stderr,
            )
        return {}
    except OSError:
        return {}
    if not isinstance(表, dict):
        return {}
    _配置坏过 = False
    _配置缓存, _配置指纹 = 表, 指纹
    return 表


def _写配置(表):
    global _配置缓存, _配置指纹
    try:
        os.makedirs(os.path.dirname(配置文件路径), exist_ok=True)
        with io.open(配置文件路径, "w", encoding="utf-8") as f:
            json.dump(表, f, ensure_ascii=False, indent=2)
        # 0.12.44：文件里是 API Key 明文，POSIX 上收到只有自己能读。
        # Windows 没有这个权限位（os.chmod 只认只读位），跳过即可。
        if os.name != "nt":
            try:
                os.chmod(配置文件路径, 0o600)
            except OSError:
                pass
        # 写完让缓存失效：下一次 _读配置 按新的 mtime 重新读一遍。
        _配置缓存, _配置指纹 = None, None
        return True
    except OSError:
        return False


def _可发通用键(地址):
    r"""通用键（`键表["*"]` / ZWYY_AI_KEY）能不能发给这个地址。

    0.12.44 起只认 https，或者本机回环上的 http（Ollama 那类）。
    以前是不管什么地址都带着 `Authorization: Bearer`，配错一次域名
    就等于把一把通用钥匙明文发出去。
    """
    文 = (地址 or "").strip().lower()
    if 文.startswith("https://"):
        return True
    if 文.startswith("http://"):
        剩 = 文[len("http://"):]
        主机 = 剩.split("/")[0].split(":")[0]
        return 主机 in ("localhost", "127.0.0.1", "::1", "[::1]")
    return False


def _允许外发():
    r"""报错文本能不能直接发给外部模型。默认**不许**，要用户自己开。"""
    return bool((_读配置().get("隐私") or {}).get("外发报错"))


def _取键(名, 地址=""):
    配 = _读配置()
    键表 = 配.get("键") or {}
    if 名 in 键表 and 键表[名]:
        return 键表[名]
    信 = 厂商表.get(名) or {}
    环境 = 信.get("键名") or ""
    if 环境 and os.environ.get(环境):
        return os.environ[环境]
    # 全局兜底：显式设过的「通用键」——但只发给 https（或本机回环）
    通用 = 键表.get("*") or os.environ.get("ZWYY_AI_KEY") or ""
    if 通用 and _可发通用键(地址 or 信.get("地址") or ""):
        return 通用
    return ""


def _厂商(名):
    return 厂商表.get(名)


def _要厂商(I, 节点, 名):
    信 = 厂商表.get(名)
    if not 信:
        _错(I, 节点, f"没有这家厂商：`{名}`",
            "可用的是：" + "、".join(厂商表) + "；别家自己写 智能.用适配器")
    return 信


def _知识包():
    try:
        with io.open(知识包路径, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return 最小知识包


# ---------------------------------------------------------------- HTTP

def _发(地址, 头, 体文本, 超时):
    数据 = 体文本.encode("utf-8")
    合头 = {"Content-Type": "application/json", "Accept": "application/json"}
    合头.update({str(k): str(v) for k, v in (头 or {}).items()})
    请 = urllib.request.Request(地址, data=数据, headers=合头, method="POST")
    try:
        with urllib.request.urlopen(请, timeout=超时) as 响:
            return 响.status, 响.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except urllib.error.URLError as e:
        return 0, f"连不上：{getattr(e, 'reason', e)}"
    except (TimeoutError, socket.timeout):
        # 0.12.45：socket.timeout 直到 Python 3.10 才和内置 TimeoutError 合并，
        # pyproject 写的是 3.9+，只抓 TimeoutError 会让 3.9 用户超时时直接吃 traceback。
        return 0, f"等太久没回应（超过 {超时} 秒）"


def _取回复(回文本, 名):
    """从 OpenAI 形状的 JSON 里挖出正文。DeepSeek / 智谱 / 通义 / 月暗 / Ollama 都是这个形状。"""
    try:
        包 = json.loads(回文本)
    except ValueError:
        return ""
    if isinstance(包, dict):
        选 = 包.get("choices") or []
        if 选 and isinstance(选[0], dict):
            消 = 选[0].get("message") or {}
            文 = 消.get("content")
            if isinstance(文, str):
                return 文
            if isinstance(文, list):     # 有的厂商给分段
                return "".join(str(x.get("text", "")) for x in 文 if isinstance(x, dict))
    return ""


def _把错误说清(状态, 回文本, 名, 有键):
    if 状态 == 0:
        return 回文本, "检查网络；本地模型要 ollama serve；公司网络可能要代理"
    if 状态 in (401, 403):
        return (f"`{名}` 说你没给对钥匙（HTTP {状态}）",
                f"智能.设键(\"sk-…\", \"{名}\")，或设环境变量 "
                f"{(厂商表.get(名) or {}).get('键名', 'ZWYY_AI_KEY')}")
    if 状态 == 402 or "balance" in 回文本.lower() or "quota" in 回文本.lower():
        return f"`{名}` 账户余额/额度不够了（HTTP {状态}）", "去官网充值，或换一家：智能.问(…, 厂商=\"月暗\")"
    if 状态 == 404:
        return f"`{名}` 的接口地址或模型名不对（HTTP 404）", "检查 智能.厂商() 里的 地址/模型"
    if 状态 == 429:
        return f"`{名}` 让你慢点（限流 429）", "等几秒再问，或并发.睡(2)"
    if 状态 >= 500:
        return f"`{名}` 自己出错了（HTTP {状态}）", "过会儿再试；一直这样就是对方故障"
    摘 = (回文本 or "").strip().replace("\n", " ")[:200]
    return f"`{名}` 回了 HTTP {状态}：{摘}", ("先 智能.设键 检查钥匙" if not 有键 else "换个模型试试")


# ---------------------------------------------------------------- 核心

def _一次对话(I, 节点, 厂商名, 系统, 消息们, 模型, 温度, 最大字, 超时):
    信 = _要厂商(I, 节点, 厂商名)
    键 = _取键(厂商名, 信.get("地址", ""))
    if not 键 and 信.get("键名"):
        _错(I, 节点,
            f"还没给 `{厂商名}` 配钥匙（API Key）",
            "两种都行：智能.设键(\"sk-…\")，或设环境变量 "
            + str(信.get("键名")) + "。没有就去 platform.deepseek.com 申请（手机号就能注册）")
    全消息 = []
    if 系统:
        全消息.append({"role": "system", "content": 系统})
    全消息.extend(消息们)
    体 = {
        "model": 模型 or 信["模型"],
        "messages": 全消息,
        "temperature": float(温度),
        "stream": False,
    }
    if 最大字:
        体["max_tokens"] = int(最大字)
    状态, 回文 = _发(信["地址"], {"Authorization": f"Bearer {键}"} if 键 else {},
                      json.dumps(体, ensure_ascii=False), 超时)
    if 状态 != 200:
        说, 提示 = _把错误说清(状态, 回文, 厂商名, bool(键))
        _错(I, 节点, 说, 提示)
    文 = _取回复(回文, 厂商名)
    if not 文:
        _错(I, 节点, f"`{厂商名}` 回了一段看不懂的东西（没有 choices 正文）",
            "可能是模型名不对，或对方改了接口形状：" + (回文 or "")[:200])
    return 文


class 会话对象:
    """多轮对话。`会 = 智能.对话()`，之后 `智能.追问(会, "…")`。"""

    def __init__(self, 厂商名, 模型, 系统, 温度):
        self.厂商 = 厂商名
        self.模型 = 模型
        self.系统 = 系统
        self.温度 = 温度
        self.消息 = []

    def __repr__(self):
        return f"<会话 {len(self.消息)} 条>"


# ---------------------------------------------------------------- 幼雅写的适配器

def _装适配器(I, 节点, 路径, 名):
    from .运行时 import 解释器

    路径 = os.path.abspath(路径)
    if not os.path.isfile(路径):
        _错(I, 节点, f"找不到适配器文件：{路径}",
            f"示例在 {适配器示例}，复制一份改成你要的那家")
    时间戳 = os.path.getmtime(路径)
    旧的 = 适配器表.get(名)
    if 旧的 and 旧的[4] == 时间戳:
        return 旧的

    from .语法 import 解析

    with io.open(路径, encoding="utf-8") as f:
        源 = f.read()
    树, _提示 = 解析(源, 路径)
    子 = 解释器(文件=路径)
    子.执行程序(树)
    请求 = 子.全局.找("请求")
    解析 = 子.全局.找("解析")
    if 请求 is None or 解析 is None:
        _错(I, 节点, f"适配器 {os.path.basename(路径)} 里要同时有 `函数 请求` 和 `函数 解析`",
            "照 库/智能适配器.zwyy 的结构抄")
    适配器表[名] = (请求, 解析, 子, 路径, 时间戳)
    return 适配器表[名]


def _模块智能(I):
    # ------------------------------------------------------------ 配置类
    def 设键(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 2, "设键")
        键 = 参[0]
        if not isinstance(键, str) or not 键.strip():
            _错(I2, 节点, "键要写成文本，比如 智能.设键(\"sk-xxxxxxxx\")")
        名 = 参[1] if len(参) > 1 else 默认厂商
        配 = _读配置()
        键表 = 配.setdefault("键", {})
        键表[str(名)] = 键.strip()
        if not _写配置(配):
            _错(I2, 节点, f"写不进配置文件：{配置文件路径}", "换个有权限的用户目录，或用环境变量")
        return 空()

    def 读键(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 0, 1, "读键")
        名 = 参[0] if 参 else 默认厂商
        键 = _取键(str(名))
        if not 键:
            return ""
        return 键[:6] + "…" + 键[-4:] if len(键) > 12 else "已设置"

    def 厂商(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 0, 1, "厂商")
        if not 参:
            出 = []
            for 名, 信 in 厂商表.items():
                出.append({
                    "名": 名, "地址": 信["地址"], "模型": 信["模型"],
                    "有键": bool(_取键(名, 信.get("地址", ""))), "说明": 信.get("说明", "")[:40],
                })
            return 出
        名 = str(参[0])
        信 = _要厂商(I2, 节点, 名)
        return {"名": 名, "地址": 信["地址"], "模型": 信["模型"],
                "有键": bool(_取键(名)), "说明": 信.get("说明", "")}

    def 注册厂商(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 3, 5, "注册厂商")
        名, 地址 = str(参[0]), str(参[1])
        模型 = str(参[2])
        # 0.12.44：地址必须是 https（本机回环例外）。http 明文下水，
        # 请求头里的 Bearer 钥匙等于公开。
        if not _可发通用键(地址):
            _错(I2, 节点,
                f"`{名}` 的地址得是 https：`{地址}`",
                "http 是明文，钥匙会被中间人看走；本机服务（localhost / 127.0.0.1）"
                "除外。自建服务请上 TLS，或用反向代理套 https")
        键环境 = str(参[3]) if len(参) > 3 else ""
        说明 = str(参[4]) if len(参) > 4 else "自定义"
        厂商表[名] = {"地址": 地址, "模型": 模型, "键名": 键环境, "说明": 说明}
        return 空()

    # ------------------------------------------------------------ 问答
    def 问(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 6, "问")
        提示 = 参[0]
        if not isinstance(提示, str):
            _错(I2, 节点, f"`问` 的第一参数要文本（要问的话），这里是「{类型名(提示)}」",
                "先拼成一段：\"…\" + 文本(值)")
        厂商名 = str(标.get("厂商", 参[1] if len(参) > 1 else 默认厂商))
        系统 = str(标.get("系统", 参[2] if len(参) > 2 else ""))
        模型 = str(标.get("模型", ""))
        温度 = 标.get("温度", 0.6)
        最大字 = 标.get("最大字", 2048)
        超时 = 标.get("超时", 默认超时)
        if not isinstance(温度, (int, float)) or isinstance(温度, bool):
            _错(I2, 节点, "`温度` 要 0～2 的小数，0 最稳、1 最发散")
        消息 = [{"role": "user", "content": 提示}]
        return _一次对话(I2, 节点, 厂商名, 系统, 消息, 模型, float(温度),
                          int(最大字), float(超时))

    def 写代码(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 3, "写代码")
        要求 = 参[0]
        if not isinstance(要求, str) or not 要求.strip():
            _错(I2, 节点, "`写代码` 要一句话说清要什么，比如 智能.写代码(\"算阶乘\")")
        附加 = str(标.get("要求", 参[1] if len(参) > 1 else ""))
        系统 = _知识包()
        if 附加:
            系统 += "\n\n另外：" + 附加
        系统 += "\n\n只输出幼雅代码（可以带 # 注释），不要解释、不要 Python、不要 Markdown 围栏。"
        厂商名 = str(标.get("厂商", 默认厂商))
        模型 = str(标.get("模型", ""))
        温度 = 标.get("温度", 0.2)
        消息 = [{"role": "user", "content": 要求}]
        文 = _一次对话(I2, 节点, 厂商名, 系统, 消息, 模型, float(温度), 2048, 120.0)
        # 模型偶尔还是会套 ```zwyy 围栏，替它剥掉
        行们 = []
        围栏 = False
        for 行 in 文.split("\n"):
            条 = 行.strip()
            if 条.startswith("```"):
                围栏 = not 围栏
                continue
            行们.append(行)
        return "\n".join(行们).strip("\n")

    def 解释错误(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 2, "解释错误")
        错文 = 参[0]
        if not isinstance(错文, str):
            错文 = str(错文)
        本地提示 = _本地诊断(错文)
        if 本地提示:
            return 本地提示
        if not _允许外发():
            return ("这条例错本地诊断表里没有。为免把源码路径、变量值这类东西"
                    "悄悄发到外部模型，默认不外发——要联网问就把这段报错交给 "
                    "`智能.问`（只粘你想给出去的部分），或者先 `智能.允许外发(真)`。")
        问句 = ("下面这段是幼雅（.zwyy）程序的报错。请用中文说：错在哪一行、"
                "为什么会这样、改成什么样。只给结论，别绕。\n\n" + 错文[:4000])
        系统 = "你是幼雅语言的老手，回答一律中文，先给改法再解释。\n\n" + _知识包()
        return _一次对话(I2, 节点, 默认厂商, 系统,
                          [{"role": "user", "content": 问句}], "", 0.2, 800, 90.0)

    def 对话(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 0, 3, "对话")
        会 = 会话对象(str(标.get("厂商", 参[0] if 参 else 默认厂商)),
                     str(标.get("模型", "")),
                     str(标.get("系统", "")), float(标.get("温度", 0.7)))
        return 会

    def 追问(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 2, "追问")
        会 = 参[0]
        if not isinstance(会, 会话对象):
            _错(I2, 节点, "`追问` 的第一参数要 智能.对话() 造出来的会话",
                "会 = 智能.对话()\n智能.追问(会, \"…\")")
        话 = 参[1]
        if not isinstance(话, str):
            _错(I2, 节点, "要问的话得是文本")
        会.消息.append({"role": "user", "content": 话})
        答 = _一次对话(I2, 节点, 会.厂商, 会.系统, 会.消息, 会.模型,
                      会.温度, 2048, 默认超时)
        会.消息.append({"role": "assistant", "content": 答})
        return 答

    def 历史(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "历史")
        会 = 参[0]
        if not isinstance(会, 会话对象):
            _错(I2, 节点, "`历史` 要一个会话对象")
        出 = []
        for 项 in 会.消息:
            角色 = "我" if 项.get("role") == "user" else "AI"
            出.append(角色 + "：" + str(项.get("content", "")))
        return "\n".join(出)

    def 清空(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "清空")
        会 = 参[0]
        if not isinstance(会, 会话对象):
            _错(I2, 节点, "`清空` 要一个会话对象")
        会.消息 = []
        return 空()

    def 知识包(I2, 参, 标, 节点):
        return _知识包()

    def 用适配器(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 2, "用适配器")
        路径 = 参[0]
        if not isinstance(路径, str):
            _错(I2, 节点, "`用适配器` 的第一个参数要适配器文件的路径（文本）",
                f"示例：{适配器示例}")
        名 = str(参[1]) if len(参) > 1 else os.path.splitext(os.path.basename(路径))[0]
        _装适配器(I2, 节点, 路径, 名)
        厂商表.setdefault(名, {"地址": "（幼雅适配器）", "模型": "（适配器自己定）",
                               "键名": "", "说明": f"幼雅写的适配器：{os.path.basename(路径)}"})
        return 名

    def 问适配器(I2, 参, 标, 节点):
        """用幼雅写的适配器发一次请求。"""
        _个(I2, 节点, 参, 1, 6, "问适配器")
        提示 = 参[0]
        名 = str(标.get("厂商", 参[1] if len(参) > 1 else ""))
        if not 名:
            _错(I2, 节点, "`问适配器` 要指定是哪个适配器",
                "智能.问适配器(\"…\", 厂商=\"深索\")")
        项 = 适配器表.get(名)
        if not 项:
            _错(I2, 节点, f"适配器 `{名}` 还没装",
                "先 智能.用适配器(\"库/智能适配器.zwyy\", \"深索\")")
        请求, 解析, 子, _路, _时 = 项
        系统 = str(标.get("系统", ""))
        模型 = str(标.get("模型", ""))
        温度 = float(标.get("温度", 0.6))
        包 = I2.调用值(请求, [系统, 提示, 模型, 温度], {}, 节点)
        if not isinstance(包, dict):
            _错(I2, 节点, "适配器的 `请求` 要返回字典（地址 / 头 / 体）")
        地址 = str(包.get("地址", ""))
        头 = 包.get("头") or {}
        体 = 包.get("体") or {}
        键 = _取键(名, 地址)
        if 键:
            头 = dict(头)
            头.setdefault("Authorization", f"Bearer {键}")
        状态, 回文 = _发(地址, 头, json.dumps(体, ensure_ascii=False), float(标.get("超时", 默认超时)))
        回 = {"状态": 状态, "文本": 回文, "头": {}}
        if 状态 != 200:
            说, 提示2 = _把错误说清(状态, 回文, 名, bool(键))
            _错(I2, 节点, 说, 提示2)
        答 = I2.调用值(解析, [回], {}, 节点)
        if not isinstance(答, str):
            _错(I2, 节点, "适配器的 `解析` 要返回文本")
        return 答

    def 适配器路径(I2, 参, 标, 节点):
        return 适配器示例

    def 允许外发(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "允许外发")
        开 = bool(参[0])
        配 = _读配置()
        配.setdefault("隐私", {})["外发报错"] = 开
        if not _写配置(配):
            _错(I2, 节点, f"写不进配置文件：{配置文件路径}", "检查目录权限，或用环境变量")
        return 空()

    def 配置路径(I2, 参, 标, 节点):
        return 配置文件路径

    return 模块("智能", {
        "问": 内置函数("问", 问),
        "写代码": 内置函数("写代码", 写代码),
        "解释错误": 内置函数("解释错误", 解释错误),
        "对话": 内置函数("对话", 对话),
        "追问": 内置函数("追问", 追问),
        "历史": 内置函数("历史", 历史),
        "清空": 内置函数("清空", 清空),
        "设键": 内置函数("设键", 设键),
        "读键": 内置函数("读键", 读键),
        "厂商": 内置函数("厂商", 厂商),
        "注册厂商": 内置函数("注册厂商", 注册厂商),
        "知识包": 内置函数("知识包", 知识包),
        "用适配器": 内置函数("用适配器", 用适配器),
        "问适配器": 内置函数("问适配器", 问适配器),
        "适配器路径": 内置函数("适配器路径", 适配器路径),
        "允许外发": 内置函数("允许外发", 允许外发),
        "配置路径": 内置函数("配置路径", 配置路径),
    })


def _本地诊断(文):
    """常见错不用联网就能说清；说不清才交给模型。"""
    规则 = [
        ("块要用全角冒号", "块头后面的冒号要是全角的「：」，不是半角「:」。"),
        ("全角", "幼雅里括号、逗号、冒号优先用全角：（）［］，：；字符串里的除外。"),
        ("期望表达式", "这一行少了个值：等号右边、括号里是不是空的？"),
        ("缩进", "缩进要用 4 个空格，且比上一行多一层；别混用 Tab。"),
        ("未定义的名字", "名字没定义或拼错了，也可能是忘了 `导入`。"),
        ("类型不匹配", "左右两边类型不一致，用 `整数(…)` / `文本(…)` 明确转一下。"),
        ("只能", "这句话在这个位置不合法，看报错指出的关键字。"),
    ]
    for 关键词, 说法 in 规则:
        if 关键词 in 文:
            return 说法
    return ""


def 空():
    return None
