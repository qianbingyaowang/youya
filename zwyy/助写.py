"""幼雅 · AI 助写（"闻声转义"）

孩子在**涂鸦页**上照着说话写：

    我要在屏幕显示你好

助写引擎把它转成**助写页**上的正经代码：

    显示 "你好"

两页并排给孩子看：左边是他写的，右边是能跑的。转换记下来，跑完再教一遍。
规则先上（快、离线、可解释）；规则转不动的，才问本机的自家/本地模型，
问回来还要真解析一遍才算数 —— 不许把跑不动的东西交给孩子。

产品里不带任何第三方权重：这里只是「规则 + 可选本地模型」的调用口，
模型要自己训（见 教学AI/），没有模型时纯规则也能转。
"""

import json
import os
import re
import urllib.request

from .词法 import 关键字集
from .宽容 import _缩进, _洗条件, _比较词

# 说话时常见的开场白，先摘掉
_开场 = re.compile(r"^(?:麻烦你|麻烦|请|帮我|给我|我想要在|我想要把|我想要|"
                   r"我(?:要|想|来|在|把|给|帮|希望|就)|现在|然后|接着)\s*")

# 「显示」这一族：屏幕、打印、说、喊、念……
_显示头 = re.compile(
    r"^(?:(?:让|叫|命令)(?:我|他|她)?|(?:给|帮|替|为)(?:我|他|她)?)?"
    r"(?:电脑|计算机|机器)?(?:在)?(?:电脑|计算机)?(?:的)?"
    r"(?:屏幕|显示器)?(?:上|里|中)?(?:去|来)?"
    r"(?:显示|输出|打印出来|打印|打出来|打出|打|看出|看见|看到|看看|看|"
    r"告诉我|告诉你|讲给我|说给我|告诉|讲给|说给|讲|说出|说出来|说|喊出|喊|念出|念出来|念|写出来|写出|写)"
    r"(?:出来|一下|一遍)?(?:到|在)?(?:屏幕|显示器)?(?:上)?"
    r"[:：]?\s*"
)

_条件头 = re.compile(r"^(要是|若是|如果|假如|假设|若|万一|一旦)\s*")
_分界 = re.compile(r"(的话|的时候|时|就|那么|那就|则)\s*")
_赋值 = re.compile(r"^(?:让|把|叫)\s*([^\s，,=]{1,32}?)\s*"
                   r"(?:等于|设为|设成|设置成|变成|改成|改为|换成|就是|是)\s*(.+)$")
_赋了值 = re.compile(r"^\s*([A-Za-z_\u4e00-\u9fff][\w\u4e00-\u9fff]*)\s*=", re.M)

_像表达式 = re.compile(r'^[（(\["\'-]|^-?\d')
_算术字 = [("除以", "/"), ("乘以", "*"), ("减去", "-"), ("减", "-"), ("加", "+"),
           ("乘", "*"), ("除", "/")]
_引号块 = re.compile(r'("(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\')')
_比较词们 = re.compile(r"等于|大于|小于|不等于|超过|不小于|不大于")


def _是算式(尾):
    """`4 加 5`、`3*4` 这种：有数字、有运算符，就是算的，不是话。"""
    return bool(re.search(r"\d", 尾) and re.search(r"[+*/]|加|减|乘|除", 尾))


def _定义了(源码):
    """这份涂鸦里自己起过名字的那些词（正经写法的 `x =` 和 `让 x 等于` 都算）。"""
    名 = {m.group(1) for m in _赋了值.finditer(源码)}
    for 行 in 源码.splitlines():
        文 = _开场.sub("", 行.strip())
        m = _赋值.match(文)
        if m:
            名.add(m.group(1))
            continue
        m = _是赋.match(文)
        if (m and m.group(1) not in 关键字集
                and (len(m.group(1)) >= 2 or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", m.group(1)))):
            名.add(m.group(1))
    return 名


def _类型表(涂鸦):
    """猜一下每个名字是文本还是数字 —— `名字 = 小明` 是文本，`岁数 = 9` 是数字。

    只在拼句子的时候用：`"我今年" 加 岁数` 得知道该不该把 岁数 转成文本。
    """
    表 = {}
    for 行 in 涂鸦.splitlines():
        m = re.match(r"^\s*(?:让|把|叫|设)?\s*([A-Za-z_\u4e00-\u9fff][\w\u4e00-\u9fff]*)\s*"
                     r"(?:等于|设为|设成|设置成|变成|就是|为|是|=)\s*(.+?)\s*$", 行.strip())
        if not m:
            continue
        名, 值 = m.group(1), m.group(2).strip()
        if 值[:1] in "\"'":
            表[名] = "文本"
        elif 值 in ("真", "假"):
            表[名] = "布尔"
        elif re.match(r"^-?\d", 值):
            表[名] = "数字"
        elif re.fullmatch(r"[\u4e00-\u9fff]+", 值):
            表[名] = "文本"
    return 表


def _外面改(串, 改一个):
    """只在引号外面动：`"加油"` 里的「加」不能当加法。"""
    块 = _引号块.split(串)
    return "".join(块[i] if i % 2 else 改一个(块[i]) for i in range(len(块)))


def _算符化(串):
    """孩子的算术词换符号：`3 乘 4` → `3 * 4`。

    只在「两边是空格、数字或开头结尾」时才换 —— `一共有 3 个苹果` 里的「加」
    是词里的字，不是加法。
    """
    def 改(s):
        s = re.sub(r"\s+(?:和|跟|与|以及)\s+", " + ", s)
        for 词, 号 in _算术字:
            s = re.sub(r"(?:(?<=\d)|(?<=\s)|^)" + 词 + r"(?=\d|\s|$)",
                       f" {号} ", s)
        s = (s.replace("（", "(").replace("）", ")")
             .replace("「", '"').replace("」", '"')
             .replace("『", '"').replace("』", '"')
             .replace("“", '"').replace("”", '"')
             .replace("，", ", ").replace("、", ", "))
        return s
    return re.sub(r"[ \t]+", " ", _外面改(串, 改)).strip()


def _值类(项, 已知=(), 类型=None):
    """这块东西是文本、数字，还是说不准。"""
    项 = 项.strip()
    if not 项:
        return "其他"
    if re.search(r"[*/]", 项) or re.search(r"\s-\s", 项):
        叶 = [x.strip() for x in re.split(r"[*/]|\s-\s", 项) if x.strip()]
        if 叶 and all(_值类(x, 已知, 类型) == "数字" for x in 叶):
            return "数字"
    if 项[0] in "\"'":
        return "文本"
    if 类型 and 项 in 类型:
        return 类型[项]
    if 项 in ("真", "假"):
        return "布尔"
    if _像表达式.match(项):
        return "数字"
    if re.fullmatch(r"[\u4e00-\u9fff]+", 项):
        return "文本"
    return "其他"


def _包值(项, 已知=(), 类型=None):
    """一个位置上的「值」：认识的当名字，不认识的裸中文当文本。"""
    项 = 项.strip()
    if not 项:
        return 项
    if 项[0] in "\"'[（({":
        return 项
    if "(" in 项 or "（" in 项 or "[" in 项:
        return 项
    if 项 in 已知 or (类型 and 项 in 类型):
        return 项
    if re.search(r"[\u4e00-\u9fff]", 项):
        return '"' + 项.replace('"', '\\"') + '"'   # `我今年7岁了` 是话
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", 项):
        return '"' + 项 + '"'          # `显示 hello`：hello 是话，不是变量
    return 项


# 老名字留着：外面有代码、测试按这个叫
_包成文本 = _包值

_拼词 = r"(?:加上|加|＋|和|跟|与|连接|接上|连上|拼上)"


def _拼文本(尾, 已知=(), 类型=None):
    """`"你好，" 加 名字` → `"你好，" + 名字`；文本和数字混着拼，数字自动转文本。"""
    if _比较词们.search(尾):
        return None
    块 = [x.strip() for x in re.split(r"\s*\+\s*", 尾) if x.strip()]
    if len(块) < 2:
        return None
    类们 = [_值类(x, 已知, 类型) for x in 块]
    if all(c == "其他" for c in 类们):
        return None
    有文本 = any(c == "文本" for c in 类们)
    出 = []
    for 块一, 类 in zip(块, 类们):
        包 = _包值(块一, 已知, 类型) if 类 == "文本" else 块一
        if 有文本 and 类 in ("数字", "布尔"):
            包 = f"文本({包})"
        出.append(包)
    if len(出) < 2:
        return None
    return " + ".join(出)


def _改名(行, 改名):
    """孩子起的名字撞上关键字（比如把变量叫「每个」），替它加个字，别让他撞墙。"""
    if not 改名:
        return 行
    段 = _引号块.split(行)
    for i in range(0, len(段), 2):
        for 旧 in sorted(改名, key=len, reverse=True):
            段[i] = re.sub(re.escape(旧) + r"(?!值)", 改名[旧], 段[i])
    return "".join(段)


def _包叶(串, 已知=(), 类型=None):
    """算式里每个叶子都看一下：裸中文当文本，认识的当名字。"""
    段 = re.split(r"(\s*[*/+-]\s*)", 串)
    for i in range(0, len(段), 2):
        段[i] = _包值(段[i], 已知, 类型)
    return "".join(段)


def _条件(串, 已知=(), 类型=None):
    """`天气 等于 晴` → `天气 == "晴"`；`1 加 2 等于 3` → `1 + 2 == 3`。"""
    from .宽容 import _洗条件 as _洗
    出 = _洗(_算符化(串))
    段 = re.split(r"(\s*(?:==|!=|>=|<=|>|<)\s*)", 出)
    for i in range(0, len(段), 2):
        if not 段[i].strip():
            continue
        if i == 0:                       # 左边：当名字，不当文本
            段[i] = 段[i].strip()
        else:                            # 右边：不认识的裸中文就是文本
            段[i] = _包值(段[i], 已知, 类型)
    return "".join(段)


def _列表(串, 已知=(), 类型=None):
    """`[苹果，梨]`、`【苹果，梨】` → `["苹果", "梨"]`：一串东西里的裸中文都是文本。

    `【键：值】` 还是字典，别动它 —— 有没有冒号就是分界。
    """
    if "[" not in 串 and "【" not in 串:
        return 串

    def 改(m):
        原 = m.group(0)
        盖 = 原[0]
        内 = 原[1:-1]
        if "：" in 内 or ":" in 内:
            return 原
        项们 = [x.strip() for x in re.split(r"[，,、]", 内) if x.strip()]
        return "[" + ", ".join(_包值(x, 已知, 类型) for x in 项们) + "]"

    return re.sub(r"\[[^\[\]]*\]|【[^【】]*】", 改, 串)


_结果尾 = re.compile(r"\s*(?:的)?(?:结果|答案|得数|值)?\s*(?:是|为)?\s*$")


def _去尾(尾):
    """`1 加 2 的结果` / `6 乘 6 是多少` 的尾巴摘掉，剩下的才是要算的东西。"""
    尾 = re.sub(r"\s*(?:是)?多少(?:呢|啊|呀)?\s*$", "", 尾.strip())
    尾 = re.sub(r"\s*的?(?:结果|答案|得数|值)\s*$", "", 尾)
    return 尾.strip()


def _下一行更缩进(行们, i, 缩进):
    """`如果 …` 换行写、下一行缩进更多 —— 那就是它的块。"""
    for 后 in 行们[i + 1:]:
        缩, 正 = _缩进(后)
        if not 正.strip():
            continue
        return len(缩) > len(缩进)
    return False


_不然头 = re.compile(r"^(?:不然|否则|要不然|要不|不然的话)\s*(?:的话)?\s*[:：]?\s*")
_追加式 = re.compile(r"^(?:把)?\s*(.+?)\s*追加(?:到|进|去|给)\s*([^\s，,]+)\s*$")
_追加式2 = re.compile(r"^追加\s*(.+?)\s*(?:到|进|去|给)\s*([^\s，,]+)\s*$")
_设式 = re.compile(r"^设\s*([^\s，,=]{1,32}?)\s*(?:为|成|是|等于|=)\s*(.+)$")
_私自赋 = re.compile(r"^([A-Za-z_\u4e00-\u9fff][\w\u4e00-\u9fff]{0,31})\s*"
                     r"(?:等于|设为|设成|变成|=)\s*(.+)$")
# `我的年龄是19`：名字后面跟「是」，也算起名字（名字至少两个字，免得「要是」被拆）
_是赋 = re.compile(r"^([A-Za-z_\u4e00-\u9fff][\w\u4e00-\u9fff]{0,31}?)\s*是\s*(\S.*)$")
_算头 = re.compile(r"^(?:我)?(?:要|想|来)?(?:帮我|给我|麻烦你|麻烦)?\s*"
                   r"(?:算一?下?|计算一下|计算|求|算)\s*")
_抽头 = re.compile(r"^(?:给我|帮我|请|我要|我想|现在)?\s*(?:随机|随便|瞎)?\s*"
                   r"(?:抽|选|挑|拿|来)\s*(?:一?个|一?张|一?支|一?份|一?下)?\s*"
                   r"([\u4e00-\u9fff]{0,6})\s*[：:]?$")
_结构头 = ("如果", "要是", "若是", "假如", "假设", "若", "万一", "一旦", "循环", "遍历",
          "当", "否则", "不然", "要不然", "要不", "定义", "返回", "导入", "声明",
          "特殊声明", "预声明", "结束", "跳出", "继续", "尝试", "捕获",
          "显示", "打印", "输出", "说", "念", "写")
_选项禁 = _结构头 + ("设", "让", "把", "叫", "追加", "长度", "文本", "整数", "小数", "真", "假")


def _当选项(光):
    """抽签下面那一行，是不是一个「签」——短短的、纯中文、不是一句话的开头。"""
    if not re.fullmatch(r"[\u4e00-\u9fff0-9A-Za-z ]{1,12}", 光):
        return False
    return not 光.startswith(_选项禁)


def _短话(光):
    """短短一句纯中文（`中签`、`上上签`）：就算以关键字打头，也是他要说的话。"""
    净 = re.sub(r"\s+", "", 光)
    return (2 <= len(净) <= 8 and bool(re.fullmatch(r"[\u4e00-\u9fff]+", 净))
            and not 光.startswith(_结构头) and 净 not in 关键字集)


_数到头 = re.compile(r"^(?:我)?(?:要|想|来)?\s*(?:从\s*(\d+)\s*)?数到\s*(\d+)\s*[。！!]?$")
_累加头 = re.compile(r"^(?:我)?(?:要|想)?\s*(?:算一下|算一算|计算一下|算|计算|求|把)?\s*(\d+)\s*(?:加到|到)\s*(\d+)\s*"
                   r"(?:都)?\s*(?:加起来|相加|求和|加|的和|总和)?\s*"
                   r"(?:是多少|等于多少|等于几|是几|多少|几|呢)?\s*[。！!？?]?$")
_次数循环 = re.compile(r"^(?:我要|我想|请|帮我)?\s*(?:循环|重复|再来|跑)\s*(\S+?)\s*次\s*[，,：:]?\s*(.*)$")
_循环头 = re.compile(r"^(循环|遍历|当)\s*(.+?)\s*([{：:])\s*$")
_代码符 = re.compile(r"[=()\[\]{}<>\"':；]")   # 全角 ，、 算说话，不算代码


def _都认得(行, 已知=(), 类型=None):
    """这一行里的中文词我全认得（都是他起过的名字或关键字）—— 那就是正经写法，别动。"""
    净 = _引号块.sub("", 行)
    for 词 in re.findall(r"[\u4e00-\u9fff][\u4e00-\u9fff0-9A-Za-z]*", 净):
        if 词 in 已知 or (类型 and 词 in 类型) or 词 in 关键字集:
            continue
        return False
    return True


def _像人话(行):
    """一整行都是人话（没有等号括号、没有 ASCII 字母），又没被任何规则认出来。"""
    光 = re.sub(r"\s+", "", 行)
    if len(re.findall(r"[\u4e00-\u9fff]", 光)) < 2:
        return False
    return not _代码符.search(光) and not re.search(r"[A-Za-z]", 光)


def _赋值右(值, 已知=(), 类型=None):
    """等号右边：可能是列表、算式、拼接，也可能就是一句话。"""
    值 = _列表(_算符化(值), 已知, 类型)
    if _比较词们.search(值):
        return _条件(值, 已知, 类型)
    拼 = _拼文本(值, 已知, 类型)
    if 拼:
        return 拼
    if re.search(r"[*/]|\s-\s|\s\+\s", 值):
        return _包叶(值, 已知, 类型)
    return _包值(值, 已知, 类型)


def _输入数名(涂鸦):
    """`让 年龄 等于 输入()` 而且后面拿去和数字比大小 —— 那是要数字的输入。"""
    名们 = set()
    for 行 in 涂鸦.splitlines():
        m = re.match(r"^\s*(?:让|把|叫|设)?\s*([^\s，,=]{1,32})\s*"
                     r"(?:等于|设为|是|=)\s*输入\s*\(", 行)
        if m:
            名们.add(m.group(1))
    出 = set()
    for 行 in 涂鸦.splitlines():
        for 名 in 名们:
            if re.search(re.escape(名) + r"\s*(?:大于|小于|不小于|不大于|等于|超过|至少|最多)", 行):
                出.add(名)
    return 出


def _最后兜底(代码, 涂鸦, 对照, 已译):
    """转完还是过不了语法 —— 那几行我们真没学会，就原样念出来，别让孩子撞报错。

    只动**规则没碰过**的行（`已译` 之外）：规则自己转出来的还错，那是我们的 bug，
    得让测试抓住，不能藏。
    """
    from .语法 import 解析
    原行们 = 涂鸦.splitlines()
    行们 = 代码.splitlines()
    兜过 = set()
    for _ in range(40):
        try:
            解析("\n".join(行们) + "\n")
            break
        except Exception as e:                     # noqa: BLE001
            行号 = getattr(e, "行", None)
            if not 行号 or not (1 <= 行号 <= len(行们)):
                break
            if 行号 in 已译:                        # 我们自己的锅，露出来
                break
            idx = 行号 - 1
            原文 = 原行们[idx].strip() if idx < len(原行们) else 行们[idx].strip()
            缩, 正 = _缩进(行们[idx])
            if idx in 兜过:
                行们[idx] = 正.strip()              # 它本来是个块头：拆了，别带缩进
                continue
            兜过.add(idx)
            行们[idx] = 缩 + f'显示 "{原文}"'
            对照.append({"行": 行号, "涂鸦": 原文,
                         "代码": f'显示 "{原文}"（这句我还没学会，先原样念出来）'})
    return "\n".join(行们) + ("\n" if 代码.endswith("\n") else ""), 对照


def 转义规则(涂鸦, 档="幼儿", 片段=False, 已知=None, 类型=None):
    """纯规则转义。返回 (代码, 对照, 问题)。"""
    行们 = 涂鸦.splitlines()
    出 = []
    对照 = []
    if 已知 is None:
        已知 = _定义了(涂鸦)
    if 类型 is None:
        类型 = _类型表(涂鸦)
    改名 = {名: 名 + "值" for 名 in 已知 if 名 in 关键字集}
    如果行 = None
    在块里 = None
    待计 = None
    首行 = True
    跳过 = set()
    for i, 行 in enumerate(行们):
        if i in 跳过:
            continue
        缩进, 正 = _缩进(行)
        if 待计 and 正.strip() and len(缩进) <= 待计[1]:
            出.append(" " * (待计[1] + 4) + 待计[2])
            待计 = None
        光 = 正.strip()
        if 首行 and not 片段:
            出.append(行)                 # `特殊声明 …` 原样留着
            首行 = False
            if re.match(r"^(?:声明\s+)?(py|c)\b", 光):
                在块里 = 光.split()[0]
            continue
        if 在块里:
            出.append(行)
            if 光 == "end" or re.search(r"(^|\s)end$", 光):
                在块里 = None
            continue
        if not 光 or 光.startswith("#"):
            出.append(行)
            continue
        if re.match(r"^(?:声明\s+)?(py|c)\b", 光):
            在块里 = 光.split()[0]
            出.append(行)
            continue

        文 = _开场.sub("", 光)
        新 = None

        # 1) 显示一族
        if _显示头.match(文):
            尾 = _显示头.sub("", 文).strip()
            尾 = re.sub(r"^(?:出来|出|下|一遍)(?=\s|$)\s*", "", 尾)
            尾 = _去尾(尾)
            if not 尾:
                m3 = re.search(r"(?:出来|一下|一遍)$", 文)
                if m3:
                    尾 = m3.group(0)     # `显示一遍`：一遍 就是要说的话
            if 尾:
                if _比较词们.search(尾):
                    新 = f"显示 {_条件(尾, 已知, 类型)}"
                else:
                    尾 = _列表(_算符化(尾), 已知, 类型)
                    拼 = _拼文本(尾, 已知, 类型)
                    if 拼:
                        尾 = 拼
                    elif re.search(r"[*/]|\s-\s|\s\+\s", 尾):
                        尾 = _包叶(尾, 已知, 类型)
                    else:
                        尾 = _包值(尾, 已知, 类型)
                    新 = f"显示 {尾}"
            else:
                新 = "显示"

        # 2) 「算一算」一族：我要算 5 加 5 / 6 乘 6 是多少
        if 新 is None and _算头.match(文) and "加到" not in 文 and "加起来" not in 文:
            尾 = _去尾(_算头.sub("", 文).strip())
            if 尾:
                尾 = _列表(_算符化(尾), 已知, 类型)
                if _比较词们.search(尾):
                    尾 = _条件(尾, 已知, 类型)
                elif re.search(r"[*/]|\s-\s|\s\+\s", 尾):
                    尾 = _包叶(尾, 已知, 类型)
                else:
                    尾 = _包值(尾, 已知, 类型)
                新 = f"显示 {尾}"

        # 3) 条件一族：`如果 …，…` / `如果 … 的话 …` / `如果 …：` / `如果 …` + 缩进块
        if 新 is None:
            m = _条件头.match(文)
            if m:
                剩 = 文[m.end():].strip()
                条件源, 体 = None, ""
                分 = _分界.search(剩)
                逗 = re.search(r"[，,]", 剩)
                if 分 and (逗 is None or 分.start() < 逗.start()):
                    条件源, 体 = 剩[:分.start()], 剩[分.end():]
                else:
                    m2 = re.match(r"^(.+?)\s*[，,：:]\s*(.*)$", 剩)
                    if m2:               # `如果 我的年龄 大于 18，显示 你成年了`
                        条件源, 体 = m2.group(1), m2.group(2)
                    elif 剩.rstrip().endswith(("：", ":")):
                        条件源 = 剩.rstrip("：:")
                    elif 剩 and _下一行更缩进(行们, i, 缩进):
                        条件源 = 剩      # `如果 …` 换行后缩进写要做的事
                源 = (条件源 or "").strip()
                if 源 and (源.startswith(("是", "有", "等于", "大于", "小于"))
                          or re.search(r"(?:==|!=|>=|<=|>|<|\+|-|\*|/)\s*$", 源)):
                    源 = ""                  # `如果是奇数`、`1 加到` 这种没主语的，别硬转
                条件 = _条件(源, 已知, 类型) if 源 else ""
                if re.search(r"(?:==|!=|>=|<=|>|<|\+|-|\*|/)\s*$", 条件 or ""):
                    条件 = ""
                if not 条件:
                    新 = f'显示 "{光}"'        # 条件说不清（`如果是奇数`），整句念出来
                else:
                    体 = re.sub(r"^[：:]\s*", "", 体.strip()).rstrip("：:")
                    句子们 = [转义规则(一, 档, True, 已知, 类型)[0].strip()
                            for 一 in re.split(r"[，,；;]\s*", 体) if 一.strip()]
                    句子们 = [x for x in 句子们 if x]
                    if 句子们:
                        新 = f"如果 {条件} {{ " + "; ".join(句子们) + " }"
                    else:
                        新 = f"如果 {条件}："

        # 4) 循环一族：`循环 次数 大于 0 {` 的比较要洗成符号
        if 新 is None:
            m = _循环头.match(文)
            if m:
                头, 中, 收 = m.group(1), m.group(2), m.group(3)
                if 头 in ("循环", "当"):
                    中 = _条件(中, 已知, 类型)
                else:                              # 遍历 项 在 一串东西
                    m2 = re.match(r"^(.+?)\s*(?:在|从)\s*(.+)$", 中)
                    if m2:
                        变量, 可迭 = m2.group(1).strip(), m2.group(2).strip()
                        try:
                            已知.add(变量)          # 循环里的名字，也要认得
                        except AttributeError:
                            pass
                        中 = f"{_包值(_算符化(可迭), 已知, 类型)} 中 {变量}"
                新 = f"{头} {中} {收}"

        # 4a) 「给我随机抽签」+ 下面几行签 → 随机选一个
        if 新 is None and not 片段 and _抽头.match(文):
            候选 = []
            j = i + 1
            while j < len(行们):
                缩2, 正2 = _缩进(行们[j])
                光2 = 正2.strip()
                if not 光2:
                    j += 1
                    continue
                if len(缩2) < len(缩进) or not _当选项(光2):
                    break
                候选.append(光2)
                j += 1
            if len(候选) >= 2:
                名 = "候选"
                k = 2
                while 名 in 已知:
                    名 = f"候选{k}"
                    k += 1
                表 = "[" + ", ".join('"' + x + '"' for x in 候选) + "]"
                块们 = [f"{名} = {表}", f"显示 随机.选择({名})"]
                if not re.search(r"^\s*导入\s*随机", 涂鸦, re.M):
                    出.insert(1, "导入 随机")
                    if 如果行 is not None and 如果行 >= 1:
                        如果行 += 1
                for 句 in 块们:
                    出.append(缩进 + 句)
                对照.append({"行": i + 1, "涂鸦": 光 + "（下面 " + str(len(候选)) + " 个）",
                           "代码": " ／ ".join(块们)})
                跳过.update(range(i + 1, j))
                continue

        # 4a2) 「数到10」「从1数到5」→ 边走边念
        if 新 is None and _数到头.match(文):
            m = _数到头.match(文)
            起 = int(m.group(1) or 1)
            if not m.group(1) and 起 != 1:
                起 = 1
            终 = int(m.group(2))
            名 = "数"
            k = 2
            while 名 in 已知:
                名 = f"数{k}"
                k += 1
            出.append(缩进 + f"{名} = {起}")
            新 = f"循环 {名} <= {终} {{ 显示 {名}; {名} = {名} + 1 }}"

        # 4a3) 「把1到10都加起来」→ 累加求和
        if 新 is None and ("加" in 文 or "和" in 文) and _累加头.match(文):
            m = _累加头.match(文)
            起, 终 = int(m.group(1)), int(m.group(2))
            if 起 <= 终 and 终 - 起 <= 100000:
                合名, 数名 = "合计", "数"
                k = 2
                while 合名 in 已知:
                    合名 = f"合计{k}"
                    k += 1
                while 数名 in 已知:
                    数名 = f"数{k}"
                    k += 1
                块们 = [f"{合名} = 0", f"{数名} = {起}",
                       f"循环 {数名} <= {终} {{ {合名} = {合名} + {数名}; {数名} = {数名} + 1 }}",
                       f"显示 {合名}"]
                for 句 in 块们:
                    出.append(缩进 + 句)
                对照.append({"行": i + 1, "涂鸦": 光, "代码": " ／ ".join(块们)})
                continue

        # 4b) 「循环5次，显示你好」：次数循环 → 自己造一个计数器
        if 新 is None:
            m = _次数循环.match(文)
            if m:
                次, 体 = m.group(1).strip(), m.group(2).strip()
                名 = "第几次"
                k = 2
                while 名 in 已知:
                    名 = f"第几次{k}"
                    k += 1
                句子们 = [转义规则(一, 档, True, 已知, 类型)[0].strip()
                        for 一 in re.split(r"[，,；;]\s*", 体) if 一.strip()]
                句子们 = [x for x in 句子们 if x]
                加一 = f"{名} = {名} + 1"
                if 次.isdigit():
                    出.append(缩进 + f"{名} = 0")
                    if 句子们:
                        新 = f"循环 {名} < {次} {{ " + "; ".join(句子们 + [加一]) + " }"
                    else:
                        新 = f"循环 {名} < {次} {{ {加一} }}"   # 体在下面缩进里
                        待计 = (名, len(缩进), 加一)

        # 5) 往一串东西里加：追加 1 到 一堆
        if 新 is None:
            m = _追加式.match(文) or _追加式2.match(文)
            if m:
                新 = f"{m.group(2)}.追加({_包值(_算符化(m.group(1)), 已知, 类型)})"

        # 5b) 「不大于18，显示未成年」：上一句 如果 的另一半 → 否则
        if 新 is None and 文.startswith("不") and 如果行 is not None and 如果行 == len(出) - 1:
            m = re.match(r"^不\s*(.+?)\s*[，,：:]\s*(.+)$", 文)
            if m:
                句子们 = [转义规则(一, 档, True, 已知, 类型)[0].strip()
                        for 一 in re.split(r"[，,；;]\s*", m.group(2)) if 一.strip()]
                句子们 = [x for x in 句子们 if x]
                if 句子们:
                    块 = "否则 { " + "; ".join(句子们) + " }"
                    前 = 出[如果行].rstrip()
                    if 前.endswith("}"):
                        出[如果行] = 前 + " " + 块
                    else:
                        出.append(缩进 + "否则：")
                        for 句 in 句子们:
                            出.append(缩进 + "    " + 句)
                    对照.append({"行": i + 1, "涂鸦": 光, "代码": 块})
                    continue

        # 5c) `我的年龄是19`：中文里最顺的一种起名字（守卫：别把「要是…」拆开）
        if 新 is None:
            m = _是赋.match(文)
            if (m and (len(m.group(1)) >= 2 or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", m.group(1)))
                    and m.group(1) not in 关键字集
                    and not _条件头.match(文) and not _不然头.match(文)
                    and not _比较词们.search(文)):
                if re.search(r"[，,]", m.group(2)) and not re.search(r"[\[(（]", m.group(2)):
                    新 = f'显示 "{光}"'          # `我的名字是小明，今年9岁`：两件事，先念出来
                else:
                    新 = f"{m.group(1)} = {_赋值右(m.group(2), 已知, 类型)}"

        # 6) 赋值一族（含 `名字 等于 小红`、`设 苹果数 为 3`）
        if 新 is None:
            m = _赋值.match(文)
            if m:
                新 = f"{m.group(1)} = {_赋值右(m.group(2), 已知, 类型)}"
            else:
                m = _设式.match(文)
                if m:
                    新 = f"{m.group(1)} = {_赋值右(m.group(2), 已知, 类型)}"
                else:
                    m = _私自赋.match(文)
                    if m and m.group(1) not in (
                            "显示", "打印", "输出", "如果", "要是", "循环", "遍历",
                            "不然", "否则", "长度", "文本", "整数", "小数"):
                        新 = f"{m.group(1)} = {_赋值右(m.group(2), 已知, 类型)}"

        # 7) 不然 / 否则：接上一句 如果，或者自己起一行带缩进块
        if 新 is None and _不然头.match(文):
            体 = _不然头.sub("", 文).strip()
            有如果 = 如果行 is not None and 如果行 < len(出)
            前 = 出[如果行].rstrip() if 有如果 else ""
            if not 体:
                if 有如果:
                    出.append(缩进 + "否则：")
                    对照.append({"行": i + 1, "涂鸦": 光, "代码": "否则："})
                    continue
            else:
                片段 = [转义规则(一, 档, True, 已知, 类型)[0].strip()
                        for 一 in re.split(r"[，,；;]\s*", 体) if 一.strip()]
                if 片段 and 有如果 and 如果行 == len(出) - 1 and 前.rstrip().endswith("}"):
                    出[如果行] = 前 + " 否则 { " + "; ".join(片段) + " }"
                    对照.append({"行": i + 1, "涂鸦": 光,
                               "代码": "否则 { " + "; ".join(片段) + " }"})
                    continue
                if 片段 and 有如果:
                    出.append(缩进 + "否则 { " + "; ".join(片段) + " }")
                    对照.append({"行": i + 1, "涂鸦": 光,
                               "代码": "否则 { " + "; ".join(片段) + " }"})
                    continue
                if not 有如果:
                    新 = f'显示 "{光}"'      # 前面没 如果 的「否则」，当话念

        # 8) 整行只是一个算式：`5 加 5` → 显示 5 + 5
        if 新 is None:
            算 = _算符化(文)
            if re.fullmatch(r"[\d\s.+\-*/()]+", 算) and re.search(r"[+\-*/]", 算):
                新 = f"显示 {算.strip()}"

        # 8b) `3加4等于几`、`8乘9是多少`：问句尾巴一摘，剩下就是算式
        if 新 is None:
            问 = re.sub(r"\s*(?:是|等于)?\s*(?:多少|几)?\s*(?:呢|啊|呀)?\s*[。！!？?]?$", "", 文)
            算 = _算符化(问)
            if (问 != 文 and re.fullmatch(r"[\d\s.+\-*/()]+", 算)
                    and re.search(r"\d", 算) and re.search(r"[+\-*/]", 算)):
                新 = f"显示 {算.strip()}"

        # 9) `把我的名字打出来：小明` —— 冒号后面才是他要说的话
        if 新 is None:
            m = re.search(r"(?:打|写|显示|输出|说|念|念一遍)出来\s*[:：]\s*(.+)$", 文)
            if m:
                新 = f'显示 "{_算符化(m.group(1)).strip()}"'

        # 10) 还是人话：那就原样替他说出来，绝不报错
        if 新 is None and (not 光.startswith(tuple(关键字集)) or _短话(光)) and _像人话(光):
            句 = re.sub(r"\s*[(（]?\s*(?:请|帮我|麻烦|给我)?\s*"
                      r"(?:显示|打印|输出|说|念|写)(?:出来|一下|看看|一遍)?\s*[)）]?\s*$",
                      "", 光).strip() or 光
            新 = f'显示 "{句}"'

        if 新 is not None and 新.strip() != 光 and _都认得(光, 已知, 类型):
            新 = None                 # 本来就是正经写法（名字都认得），一个字都不改

        if 新 is None or 新.strip() == 光:
            出.append(行)          # 本来就是正经写法，别动，也别记进对照表
            continue
        if 新.startswith("如果 "):
            如果行 = len(出)
        出.append(_改名(缩进 + 新, 改名))
        对照.append({"行": i + 1, "涂鸦": 光, "代码": _改名(新, 改名)})

    if 待计:
        出.append(" " * (待计[1] + 4) + 待计[2])
    代码 = "\n".join(出) + ("\n" if 涂鸦.endswith("\n") else "")
    if not 片段:
        for 名 in _输入数名(涂鸦):
            代码 = re.sub(r"^(\s*)" + re.escape(名) + r" = (输入\s*\(.*)$",
                         r"\g<1>" + 名 + r" = 整数(\g<2>)", 代码, flags=re.M)
        代码, 对照 = _最后兜底(代码, 涂鸦, 对照, {x["行"] for x in 对照})
    return 代码, 对照, []


def _问自家模型(涂鸦, 档, 命令, 超时=60):
    """走自家训练出来的模型：命令吃涂鸦（stdin）、吐代码（stdout）。

    这样接进来的是**我们自己的权重**（教学AI/训练/推理.py 那套），
    不是别人家的模型 —— 换机器、断网也照样能用。
    """
    import subprocess
    提示 = f"档位：{档}\n" + 涂鸦
    p = subprocess.run(命令, shell=True, input=提示, capture_output=True,
                       text=True, timeout=超时, encoding="utf-8")
    文 = (p.stdout or "").strip()
    文 = re.sub(r"^```[a-zA-Z]*\n?", "", 文)
    文 = re.sub(r"\n?```$", "", 文)
    return 文.strip()


def _问模型(涂鸦, 档, 模型=None, 超时=25):
    """规则转不动时，问本机的模型。没有 ollama / 没开模型就直接说不会。"""
    模型 = 模型 or os.environ.get("ZWYY_AI_MODEL", "qwen3:8b")
    地址 = os.environ.get("ZWYY_AI_URL", "http://127.0.0.1:11434/api/generate")
    提示 = (
        "把下面这段小孩子用大白话写的想法，改写成幼雅（zwyy）语言的代码。\n"
        f"这是给{档}看的文件，第 1 行必须是 `特殊声明 {档}`，原样保留。\n"
        "只输出代码，不要解释，不要 Markdown 代码围栏。\n"
        "可用写法示例：显示 \"你好\" ；如果 岁数 > 6： ；循环 i < 3： ；"
        "定义 加（甲：整数，乙：整数）-> 整数：\n\n"
        "想法：\n" + 涂鸦
    )
    体 = json.dumps({"model": 模型, "prompt": 提示, "stream": False,
                     "think": False, "keep_alive": "10m",
                     "options": {"temperature": 0.2, "num_predict": 400}},
                    ensure_ascii=False).encode()
    req = urllib.request.Request(地址, data=体,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=超时) as r:
        回 = json.loads(r.read().decode())
    文 = (回.get("response") or "").strip()
    文 = re.sub(r"^```[a-zA-Z]*\n?", "", 文)
    文 = re.sub(r"\n?```$", "", 文)
    return 文.strip()


def _干净(代码):
    """这份代码能不能直接跑：语法过、类型也过。"""
    from .语法 import 解析
    from .类型检查 import 检查
    try:
        树, _ = 解析(代码)
    except Exception:                    # noqa: BLE001
        return False
    return not 检查(树, "<助写>", 代码)


档们 = ("幼儿", "少年", "青年")


def 页面类型(源码):
    """这一页是「涂鸦页」还是「工程文件」—— 跨过开头的 `预声明 …` 看那一条声明。

    `特殊声明 幼儿/少年/青年` 在文件开头（`预声明 …` 之后）就算涂鸦页，孩子爱怎么写
    都行；注释、空行、代码跑到声明前面去，都算工程文件——和语法层的判定保持一致。
    返回 ("涂鸦页", 档) 或 ("工程文件", "")。
    """
    行们 = 源码.splitlines()
    if not 行们:
        return "工程文件", ""
    # 0.12.57 修 L11：以前只看第 1 行。`预声明 非 py` 打头、第 2 行才
    # `特殊声明 幼儿` 的时候，这一页该按涂鸦走，却被当成工程文件 ——
    # 口气是幼儿档、助写却不来。所以只**跨过 `预声明 …` 这几行**再看。
    # 注释、空行、代码在前都不跨：语法层也只认「文件开头」的声明。
    i = 0
    while i < len(行们) and 行们[i].lstrip("\ufeff").strip().startswith("预声明"):
        i += 1
    if i >= len(行们):
        return "工程文件", ""
    净 = 行们[i].lstrip("\ufeff").strip()
    if not 净.startswith("特殊声明"):
        return "工程文件", ""
    剩 = 净[len("特殊声明"):].strip()
    for 档 in 档们:
        if 剩.startswith(档):
            return "涂鸦页", 档
    return "工程文件", ""


def _固定首行(原, 新):
    """第 1 行的 `特殊声明 …` 是这一页的身份，规则也好模型也好都不许动它。"""
    原行 = 原.splitlines()
    新行 = 新.splitlines()
    if not 原行:
        return 新
    头 = 原行[0]
    if not 头.lstrip().startswith(("特殊声明", "预声明")):
        return 新
    if 新行 and 新行[0].strip() == 头.strip():
        return 新
    新行 = [行 for 行 in 新行 if not 行.lstrip().startswith(("特殊声明", "预声明"))]
    return 头 + "\n" + "\n".join(新行) + ("\n" if 新.endswith("\n") else "")


def 转义(涂鸦, 档="幼儿", 用模型=None):
    """规则先转；还是跑不动就问本机模型；两条路都验一遍解析。

    返回 dict：代码 / 对照 / 来源（"规则" 或 "模型"）/ 备注
    """
    代码, 对照, _ = 转义规则(涂鸦, 档)
    代码 = _固定首行(涂鸦, 代码)
    能跑 = _干净(代码)
    if 能跑:
        return {"代码": 代码, "对照": 对照, "来源": "规则", "备注": ""}

    自家命令 = os.environ.get("ZWYY_AI_CMD")     # 自家权重的入口，优先
    if 用模型 is None:
        用模型 = os.environ.get("ZWYY_AI", "1") != "0"
    if not 用模型:
        return {"代码": 代码, "对照": 对照, "来源": "规则", "备注": "规则没转透，模型关着"}
    try:
        候选 = (_问自家模型(涂鸦, 档, 自家命令) if 自家命令
                else _问模型(涂鸦, 档))
        候选 = _固定首行(涂鸦, 候选)
        if not _干净(候选):
            raise ValueError("模型写出来的东西过不了检查")
        return {"代码": 候选, "对照": 对照, "来源": "模型",
                "备注": "规则没转透，这段是问模型改的"}
    except Exception as e:
        返回 = {"代码": 代码, "对照": 对照, "来源": "规则",
                "备注": f"模型也没帮上（{type(e).__name__}）" if 档 != "幼儿"
                        else "有句子没按规则转透，本机的帮忙模型也没接上；"
                             "下面这版还是照规则转出来的，先看一看。"}
        return 返回


_兜底禁 = ("显示", "打印", "输出", "说", "念", "写", "不然", "否则", "等于", "大于",
           "小于", "加", "减", "乘", "除", "如果", "要是", "循环", "遍历", "让", "把",
           "叫", "是", "为", "在", "我", "你", "请", "帮", "的", "了", "吗", "呢",
           "追问", "追加", "长度", "文本")


_兜底硬禁 = ("显示", "打印", "输出", "不然", "否则", "如果", "要是", "循环", "遍历",
            "追问", "追加", "长度", "文本", "等于", "大于", "小于")


def _能兜底(名):
    """只有像个正经名字（短短的、不是话里的词）才配补一句 `名 = 0`。"""
    if not 名 or len(名) > 6 or any(k in 名 for k in _兜底硬禁):
        return False
    if len(名) >= 3:
        return True                  # `天黑了`、`下雨天` 这种就是孩子起的名字
    return not any(k in 名 for k in _兜底禁)


def _当运算符用(代码, 名):
    """这个名字每次出现都紧跟在「一个值」后面 —— 那是连词/运算符，不是名字。"""
    名 = re.escape(名)
    代码 = _引号块.sub(' "" ', 代码)   # 引号里的是话，不是运算符
    前 = '["\'0-9\uff09)]'          # 引号结束、数字、右括号
    for pat in (r'%s\s*%s\s*\S' % (前, 名), r'%s\s*%s\s*$' % (前, 名)):
        if re.search(pat, 代码, re.M):
            return True
    return False


def 兜底(代码, 档="幼儿"):
    """转义都转完了还是过不了检查 —— 那就替孩子把缺的那口气补上。

    孩子写 `显示 岁数` 忘了定义，正经语言里这就是错。这里只做一件事：
    给「没有定义」的名字补一句定义，值按 `0` → `""` → `假` 逐个试
    （条件里的名字要布尔，别的要数字/文本，试到过检查为止）；
    验通了就把补过的话记下来告诉他，验不通就老实承认帮不了。
    返回 (新代码 或 None, 补了哪些语句)
    """
    from .语法 import 解析
    from .类型检查 import 检查
    值序 = ["0", '""', "假"]
    原行们 = 代码.splitlines()
    落 = 0
    for i, 行 in enumerate(原行们):
        光 = 行.strip()
        if 光.startswith("特殊声明") or 光.startswith("预声明"):
            落 = i + 1
    补 = {}                       # 名 -> 值序下标

    def 补过():
        return [f"{名} = {值序[k]}" for 名, k in 补.items()]

    for _ in range(10):
        行们 = list(原行们)
        for k, (名, 序号) in enumerate(补.items()):
            行们.insert(落 + k, f"{名} = {值序[序号]}")
        码 = "\n".join(行们) + ("\n" if 代码.endswith("\n") else "\n")
        try:
            树, _ = 解析(码)
        except Exception:                # noqa: BLE001 —— 语法过不了，兜不了
            return None, 补过()
        错误 = 检查(树, "<助写>", 码)
        if not 错误:
            return 码, 补过()
        缺 = []
        for e in 错误:
            m = re.search(r"`([^`\s]+)` (?:没有定义|还没定义)", getattr(e, "消息", "") or "")
            if m and m.group(1) not in 缺:
                缺.append(m.group(1))
        if not 缺:
            # 名字都补过了还错（多半是条件要布尔）：换个值再试
            变2 = False
            for 名 in list(补):
                if 补[名] + 1 < len(值序):
                    补[名] += 1
                    变2 = True
                    break
            if not 变2:
                return None, 补过()
            continue
        变了 = False
        for 名 in 缺:
            if _当运算符用(码, 名) or not _能兜底(名):
                # `"你好，" 加 名字` 里的「加」是连词，不是名字：给它补一句定义
                # 会把一句话劈成两半，还假装跑通了 —— 宁可老实说帮不了。
                continue
            if 名 in 补:
                if 补[名] + 1 >= len(值序):
                    continue
                补[名] += 1
            else:
                补[名] = 0
            变了 = True
        if not 变了:
            return None, 补过()
    return None, 补过()


def 两页(结果, 档="幼儿"):
    """涂鸦页 / 助写页，并排给孩子看。"""
    行们 = ["── 涂鸦页（你写的）"+"─"*30, "── 助写页（能跑的代码）"+"─"*26, ""]
    for r in 结果["对照"]:
        行们.append(f"  {r['涂鸦']}")
        行们.append(f"    ↓")
        行们.append(f"  {r['代码']}")
        行们.append("")
    for r in 结果["对照"]:
        pass
    if not 结果["对照"]:
        行们.append("  （这一份本来就是正经写法，不用改）")
    return "\n".join(行们)


def 导出作品(源路径, 结果, 目录=None):
    """把助写结果存成孩子的作品文件：能跑的那份 + 原始涂鸦留在末尾注释里。"""
    目录 = 目录 or os.path.dirname(os.path.abspath(源路径))
    名 = os.path.splitext(os.path.basename(源路径))[0]
    目标 = os.path.join(目录, f"{名}.作品.zwyy")
    with open(源路径, encoding="utf-8") as f:
        原 = f.read()
    尾 = ["", "", "# ── 下面是你当时写的样子（留着做纪念） ──"]
    for 行 in 原.splitlines():
        尾.append("# " + 行)
    with open(目标, "w", encoding="utf-8", newline="\n") as f:
        # `特殊声明` 必须是第 1 行，所以代码在前、说明和涂鸦都放后面当注释
        f.write(结果["代码"].rstrip() + "\n"
                + "\n".join(尾) + "\n"
                + f"# —— 这份是「{名}」的作品，幼雅助写替他写正的，可以直接运行。\n")
    return 目标
