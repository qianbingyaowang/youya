# -*- coding: utf-8 -*-
"""幼雅 模块合并 —— 把 `导入 自己写的模块` 摊进同一棵树

为什么这么做
------------
幼雅是「语法树 → C」的一次性编译，没有链接器那一层。自己写的模块最省事、
也最不容易出语义分歧的做法是：**编译期把它展开**。

    导入 工具
    显示 工具.两倍(21)

等价于把 `工具.zwyy` 的顶层定义整份搬进来，并把它的名字加上 `工具_` 前缀：

    定义 工具_两倍（甲：整数）-> 整数：…
    显示 工具_两倍(21)

好处：
- 解释器、类型检查器、C 后端都不需要知道「模块」这回事，一行不用改；
- 生成的 C 是单文件，gcc 一次编完，没有链接、没有符号可见性问题；
- 名字隔离靠前缀，两个模块各有 `求和` 也不会撞。

规矩（写进文档的）
------------------
1. `导入 X` 找当前文件同目录的 `X.zwyy`；找不到就报错并列出找过的路径。
2. 模块导出它的**顶层定义**：`定义` / `类` / `枚举` / `常量`。
   （顶层普通赋值不导出，模块内部的中间变量留在模块自己的前缀里。）
3. 模块顶层的**语句会按导入顺序执行一次**——和 Python 的 `import` 一样。
4. 循环导入直接报错（把链条打印出来）。
5. `从 X 导入 名` 会把本文件里的 `名` 改写成 `X_名`，所以本文件里不要
   再定义一个同名的东西（会覆盖掉导入）。
6. 标准库（数学/时间/随机/文件/系统/编码/正则）不走这套，各引擎自己接。
"""

import os
import re

from .错误 import 导入错误, 幼雅错误
from .节点 import 节点

标准库 = ("数学", "时间", "随机", "文件", "系统", "编码", "正则",
           "界面", "网络", "并发", "数据库", "服务", "内存",
           "图像", "游戏", "声音", "智能")

# 报错时要能显示模块里那一行源码，所以合并时把读到的文件都记下来
模块源码 = {}


def 取模块行(文件, 行号):
    """给解释器显示「模块里出错的源码行」用。"""
    行们 = 模块源码.get(文件)
    if not 行们:
        return ""
    if 1 <= 行号 <= len(行们):
        return 行们[行号 - 1]
    return ""


def 合并(树, 文件):
    """就地展开 树 里所有「自己写的模块」导入，返回 树。"""
    _去掉导出语句(树)
    绝对 = os.path.abspath(文件)
    if 文件 not in 模块源码:
        try:
            模块源码[文件] = 读源码(文件).splitlines()
            模块源码[绝对] = 模块源码[文件]
        except OSError:
            pass
    _标文件(树, 文件, None)
    _处理(树, os.path.dirname(绝对), [绝对], {}, None)
    return 树


# --------------------------------------------------------------- 内部

def _标文件(树, 文件, 来源):
    """给每个节点打上「我在哪个文件 / 我是被哪个别名导入进来的」。"""
    for n in _所有节点(getattr(树, "语句", [])):
        if getattr(n, "文件", None) is None:
            n.文件 = 文件
        if 来源 is not None and getattr(n, "_来自", None) is None:
            n._来自 = 来源


def _所有节点(东西):
    if isinstance(东西, 节点):
        yield 东西
        for v in list(东西.__dict__.values()):
            yield from _所有节点(v)
    elif isinstance(东西, (list, tuple)):
        for x in 东西:
            yield from _所有节点(x)
    elif isinstance(东西, dict):
        for x in 东西.values():
            yield from _所有节点(x)


def _依赖候选(目录, 名):
    """`导入 彩色日志` 也去 `依赖` 目录里找（包管理器装的东西都在这儿）。

    两种布局都认：
        依赖/彩色日志/彩色日志.zwyy        ← 0.12.22 及以前（老布局，照旧能用）
        依赖/彩色日志/1.2.0/彩色日志.zwyy  ← 0.12.23 起（带版本，先配锁文件再挑最高版）
    """
    出 = []
    当前 = os.path.abspath(目录)
    for _ in range(4):                       # 往上找三四层足够
        依赖 = os.path.join(当前, "依赖")
        if os.path.isdir(依赖):
            出.extend(_模块候选(依赖, 名))
            出.extend(_版本候选(依赖, 名))
        父 = os.path.dirname(当前)
        if 父 == 当前:
            break
        当前 = 父
    return 出


def _版本候选(依赖, 名):
    """`依赖/名/<版本>/<入口>.zwyy`，按锁文件优先、然后版本从高到低。"""
    根 = os.path.join(依赖, 名)
    if not os.path.isdir(根):
        return []
    版本们 = [x for x in os.listdir(根)
              if os.path.isdir(os.path.join(根, x)) and x[:1].isdigit()]
    if not 版本们:
        return []
    try:
        from .包管理 import 版本键
        版本们.sort(key=版本键, reverse=True)
    except Exception:
        版本们.sort(reverse=True)
    锁 = _读锁(依赖)
    短 = 名.split(".")[-1]
    出 = []
    if 锁.get(名) and 锁[名] in 版本们:      # 锁文件点了名就它先上
        版本们 = [锁[名]] + [x for x in 版本们 if x != 锁[名]]
    for v in 版本们:
        出.append(os.path.join(根, v, 短 + ".zwyy"))
        出.append(os.path.join(根, v, 名 + ".zwyy"))
        出.append(os.path.join(根, v, "入口.zwyy"))
    return 出


def _读锁(依赖):
    """`依赖/锁.zwyy` 里 `锁 名字 = 1.2.0` 这种行，返回 {名字: 版本}。"""
    路 = os.path.join(依赖, "锁.zwyy")
    if not os.path.isfile(路):
        return {}
    出 = {}
    try:
        for 行 in 读源码(路).splitlines():
            行 = 行.strip()
            if not 行.startswith("锁") or "=" not in 行:
                continue
            左, 右 = 行[1:].split("=", 1)
            名 = 左.split()[-1] if 左.split() else ""
            版 = 右.strip().strip('"').strip()
            if 名 and 版:
                出[名] = 版
    except OSError:
        return {}
    return 出


def _模块候选(目录, 名):
    """`导入 子目录.工具` 找哪些文件（按顺序试）。

    1. D:\项目\子目录\工具.zwyy      —— 普通写法
    2. D:\项目\子目录\工具\工具.zwyy —— 文件夹包（同名入口）
    3. D:\项目\子目录.工具.zwyy       —— 名字里本来就有点的文件
    """
    段 = 名.split(".")
    if len(段) == 1:
        return [os.path.join(目录, 名 + ".zwyy"),
                os.path.join(目录, 名, 名 + ".zwyy")]
    路径 = os.path.join(目录, *段)
    return [路径 + ".zwyy", os.path.join(路径, 段[-1] + ".zwyy"),
            os.path.join(目录, 名 + ".zwyy")]


def _收集白名单(树):
    """模块顶层写 `导出 甲，乙` 就只导出这两个；没写就全导出。"""
    for s in getattr(树, "语句", []):
        if s.种类 == "导出":
            return list(s.名字)
    return None


def _去掉导出语句(树):
    树.语句 = [s for s in getattr(树, "语句", []) if s.种类 != "导出"]


def _收集导出(树, 别名=None):
    """模块导出：它自己文件里的顶层 定义 / 类 / 枚举 / 常量。

    `别名` 是这个模块被导入时用的名字；有它就能把「模块自己写的语句」
    和「模块导入别人带进来的语句」分开，后者不再往外导出。
    """
    导出 = {}
    for s in getattr(树, "语句", []):
        if 别名 is not None and getattr(s, "_来自", None) != 别名:
            continue          # 不是这个文件自己写的，不导出
        种 = s.种类
        if 种 == "定义":
            导出[s.名] = "函数"
        elif 种 == "类":
            导出[s.名] = "类"
        elif 种 == "枚举":
            导出[s.名] = "枚举"
        elif 种 == "常量定义":
            导出[s.名] = "常量"
    return 导出


_编码们 = ("utf-8-sig", "utf-8", "gb18030", "gbk", "big5", "latin-1")


def 读源码(路径):
    """跟 CLI 同一套编码兜底：记事本存的 GBK 也能读进来。"""
    with open(路径, "rb") as f:
        原始 = f.read()
    for 码 in _编码们:
        try:
            return 原始.decode(码)
        except UnicodeDecodeError:
            continue
    return 原始.decode("utf-8", "replace")


def _相近模块提示(名, 目录):
    """模块名敲错时先给候选：标准库名 + 同目录里的 .zwyy / 子目录名。"""
    候选 = set(标准库)
    try:
        for n in os.listdir(目录):
            if n.endswith(".zwyy"):
                候选.add(n[:-5])
            elif os.path.isdir(os.path.join(目录, n)) and \
                    os.path.isfile(os.path.join(目录, n, n + ".zwyy")):
                候选.add(n)
    except OSError:
        pass
    打分 = []
    for c in 候选:
        if c == 名:
            continue
        共有 = len(set(名) & set(c))
        分 = 共有 * 2 - abs(len(c) - len(名))
        if 名[:1] == c[:1] and 名[:1]:
            分 += 1
        if 分 >= 2:
            打分.append((分, c))
    if not 打分:
        return ""
    打分.sort(reverse=True)
    return "是不是想写 `" + "` 或 `".join(c for _, c in 打分[:2]) + "`？\n"


def _处理(树, 目录, 栈, 已并入, 本别名=None):
    """把 树.语句 里的模块导入展开掉（递归处理依赖）。"""
    别名表 = {}     # 别名 -> 导出表
    短名表 = {}     # 本文件里可以直接用的名字 -> 真实名字
    别名前缀 = {}   # 别名 -> 真正落到代码里的前缀（跨文件各起别名时要跟着先到者走）
    新语句 = []

    for s in getattr(树, "语句", []):
        种 = s.种类
        if 种 not in ("导入", "从导入"):
            新语句.append(s)
            continue

        名 = s.模块
        if 名 in 标准库:
            新语句.append(s)
            continue

        候选 = _模块候选(目录, 名) + _依赖候选(目录, 名)
        子路径 = next((p for p in 候选 if os.path.isfile(p)), None)
        if 子路径 is None:
            raise 导入错误(
                f"找不到模块 `{名}`",
                getattr(s, "行", 0), getattr(s, "列", 0), getattr(s, "文件", ""),
                提示=_相近模块提示(名, 目录) +
                     "找过：" + "；".join(候选) +
                     "（`导入 子目录.工具` 找同目录下的 .zwyy 或同名文件夹）")

        if 子路径 in 栈:
            链 = " → ".join(os.path.basename(p) for p in 栈 + [子路径])
            raise 导入错误(
                f"模块循环导入：{链}",
                getattr(s, "行", 0), getattr(s, "列", 0), getattr(s, "文件", ""),
                提示="把互相依赖的那部分抽到第三个模块里，或者只保留单向导入")

        别名 = (getattr(s, "别名", None) or 名.split(".")[-1])
        if 子路径 in 已并入:
            # 0.12.23 起：同一个包在不同文件里各起各的别名是正常写法
            # （库 A 里叫 `工具`、库 B 里叫 `工具2`，不该互相打架）。
            # 冲突只在「同一个文件内」算，所以查本文件的 别名表，不看全局的旧别名。
            导出, 前缀 = 已并入[子路径][0], 已并入[子路径][1]
            本文件已用 = 别名表.get(别名)
            if 本文件已用 is not None and 本文件已用 is not 导出:
                raise 导入错误(
                    f"这个文件里别名 `{别名}` 已经给了别的模块",
                    getattr(s, "行", 0), getattr(s, "列", 0), getattr(s, "文件", ""),
                    提示="同一个文件里两个模块不能共用一个别名；"
                         "写 `导入 X 作为 甲` / `导入 Y 作为 乙` 分开")
            if 种 == "从导入":
                for 原名, 别 in s.名字:
                    if 原名 not in 导出:
                        raise 导入错误(
                            f"模块 `{名}` 里没有 `{原名}`",
                            getattr(s, "行", 0), getattr(s, "列", 0),
                            getattr(s, "文件", ""),
                            提示="能导入的有：" + "、".join(导出))
                    短名表[别 or 原名] = 前缀 + 原名
            else:
                别名表[别名] = 导出        # 代码已经在上层展开过了，这里只登记名字
            别名前缀[别名] = 已并入[子路径][1]    # 真前缀按「第一个导入它的名字」算
            continue
        if 种 == "导入" and 别名 in 别名表:
            raise 导入错误(
                f"别名 `{别名}` 被用了两次",
                getattr(s, "行", 0), getattr(s, "列", 0), getattr(s, "文件", ""),
                提示="用 `导入 X 作为 别的名` 区分开")

        try:
            子源码 = 读源码(子路径)
        except OSError as e:
            raise 导入错误(
                f"读不了模块文件 `{子路径}`：{e}",
                getattr(s, "行", 0), getattr(s, "列", 0), getattr(s, "文件", ""))

        模块源码[子路径] = 子源码.splitlines()

        from .语法 import 解析
        子树, _ = 解析(子源码, 子路径)
        _标文件(子树, 子路径, 别名)
        _处理(子树, os.path.dirname(子路径), 栈 + [子路径], 已并入, 别名)

        白名单 = _收集白名单(子树)
        _去掉导出语句(子树)
        导出 = _收集导出(子树, 别名)
        全导出 = dict(导出)      # 含没写进 `导出` 白名单的内部函数，它们也要加前缀
        if 白名单 is not None:
            缺 = [x for x in 白名单 if x not in 导出]
            if 缺:
                raise 导入错误(
                    f"模块 `{名}` 的 `导出` 里写了没有的东西："
                    + "、".join(缺),
                    getattr(s, "行", 0), getattr(s, "列", 0), getattr(s, "文件", ""),
                    提示="`导出` 只能列本模块最外层的 定义 / 类 / 枚举 / 常量")
            导出 = {k: v for k, v in 导出.items() if k in 白名单}
        if not 导出:
            raise 导入错误(
                f"模块 `{名}` 里没有可导入的东西",
                getattr(s, "行", 0), getattr(s, "列", 0), getattr(s, "文件", ""),
                提示="模块要导出就把 `定义` / `类` / `枚举` / `常` 写在最外层")

        前缀 = 别名 + "_"
        别名前缀[别名] = 前缀
        # 按「全量顶层名」改名：`十六值` 这类没进白名单的内部辅助函数
        # 以前没加前缀，两个模块各写一份就在 C 里撞名了。
        _改名字(子树, 全导出, 前缀)
        已并入[子路径] = (导出, 前缀, 别名)

        if 种 == "从导入":
            for 原名, 别 in s.名字:
                if 原名 not in 导出:
                    raise 导入错误(
                        f"模块 `{名}` 里没有 `{原名}`",
                        getattr(s, "行", 0), getattr(s, "列", 0), getattr(s, "文件", ""),
                        提示="能导入的有：" + "、".join(导出))
                短名表[别 or 原名] = 前缀 + 原名
        else:
            别名表[别名] = 导出

        新语句.extend(子树.语句)

    树.语句 = 新语句

    if not 别名表 and not 短名表:
        return

    # 第二遍：把本文件里 `别名.成员` / 短名 改写成带前缀的真名。
    # 注意跳过被展开进来的模块代码（它们在自己的递归里已经处理过）。
    _改引用(新语句, 别名表, 短名表, 本别名, 别名前缀)


def _体局部名(体):
    """一段函数体里自己声明出来的名字：形参之外的那些（赋值 / 遍历 / 解构 / 标注）。

    这些名字和模块顶层同名时，函数体里用的是**局部**那个，不能跟着加模块前缀。
    嵌套的 `定义` / `类` 自带作用域，只把「它们自己的名字」算进本层。
    """
    出 = set()

    def 走(x):
        if isinstance(x, 节点):
            种 = x.种类
            名 = getattr(x, "名", None)
            if 种 in ("定义", "构造器"):
                if isinstance(名, str):
                    出.add(名)
                return
            if 种 == "类":
                if isinstance(名, str):
                    出.add(名)
                return
            if 种 == "赋值标注":
                if isinstance(名, str):
                    出.add(名)
            elif 种 == "赋值":
                目 = getattr(x, "目标", None)
                if getattr(目, "种类", None) == "标识符":
                    出.add(目.名)
                elif isinstance(目, list):
                    for 子 in 目:
                        if getattr(子, "种类", None) == "标识符":
                            出.add(子.名)
            elif 种 == "解构赋值":
                目 = getattr(x, "目标", None)
                项们 = 目 if isinstance(目, list) else [目]
                for 子 in 项们:
                    if getattr(子, "种类", None) == "标识符":
                        出.add(子.名)
            elif 种 == "遍历":
                if isinstance(getattr(x, "变量", None), str):
                    出.add(x.变量)
            for 值 in vars(x).values():
                走(值)
        elif isinstance(x, (list, tuple)):
            for y in x:
                走(y)
        elif isinstance(x, dict):
            for y in x.values():
                走(y)

    走(体)
    return {n for n in 出 if n}


def _改名字(树, 导出, 前缀):
    """模块自己的名字全部加前缀：顶层名、标识符、类型标注。

    加前缀时要躲开「这个名字在当前位置已被局部变量/形参占住」的情况 ——
    否则 `定义 取首(名们：列表<文本>)` 里那句 `名们[0]` 会被改成
    `模块_名们[0]`，形参白拿了（0.12.32 修，见 `库修改说明.md`）。
    """
    类名们 = [n for n, 种 in 导出.items() if 种 in ("类", "枚举")]

    for s in getattr(树, "语句", []):
        if getattr(s, "名", None) in 导出:
            s.名 = 前缀 + s.名

    _走改名(getattr(树, "语句", []), 导出, 前缀, 类名们, frozenset())


def _走改名(东西, 导出, 前缀, 类名们, 遮蔽):
    if isinstance(东西, 节点):
        种 = 东西.种类
        if 种 == "标识符":
            if 东西.名 in 导出 and 东西.名 not in 遮蔽:
                东西.名 = 前缀 + 东西.名
        elif 种 == "类" and getattr(东西, "父类", None) in 导出 \
                and 东西.父类 not in 遮蔽:
            东西.父类 = 前缀 + 东西.父类
        elif 种 == "枚举模式" and getattr(东西, "枚举", None) in 导出:
            东西.枚举 = 前缀 + 东西.枚举
        # 类型标注是纯文本，按词边界替换（中文也是「词」，所以不用 \b）
        for 字段 in ("返回类型", "类型"):
            原文 = getattr(东西, 字段, None)
            if isinstance(原文, str):
                新文 = _换类型名(原文, 类名们, 前缀)
                if 新文 != 原文:
                    setattr(东西, 字段, 新文)

        参们 = getattr(东西, "参数", None)
        if 参们:
            for 参 in 参们:
                if isinstance(参, dict):
                    类型文 = 参.get("类型")
                    if isinstance(类型文, str):
                        新文 = _换类型名(类型文, 类名们, 前缀)
                        if 新文 != 类型文:
                            参["类型"] = 新文
                    # 默认值在定义处求值，用的是外层作用域，不吃形参遮蔽
                    if 参.get("默认") is not None:
                        _走改名(参["默认"], 导出, 前缀, 类名们, 遮蔽)

        子遮蔽 = 遮蔽
        if 种 in ("定义", "构造器"):
            新遮蔽 = {p["名"] for p in (参们 or []) if isinstance(p, dict)
                      and isinstance(p.get("名"), str)}
            新遮蔽 |= _体局部名(getattr(东西, "体", []) or [])
            子遮蔽 = 遮蔽 | 新遮蔽

        # 只有 定义/构造器 的 `参数` 是形参声明（已单独处理）；
        # `调用` 的 `参数` 是实参列表，必须照常往下走，否则实参里的名字全漏改。
        跳过 = {"种类", "行", "列", "名", "父类", "枚举", "返回类型", "类型"}
        if 种 in ("定义", "构造器"):
            跳过.add("参数")
        for 键, 值 in list(vars(东西).items()):
            if 键 in 跳过:
                continue
            _走改名(值, 导出, 前缀, 类名们, 子遮蔽)
    elif isinstance(东西, (list, tuple)):
        for x in 东西:
            _走改名(x, 导出, 前缀, 类名们, 遮蔽)
    elif isinstance(东西, dict):
        for x in 东西.values():
            _走改名(x, 导出, 前缀, 类名们, 遮蔽)


def _换类型名(文本, 类名们, 前缀):
    for 旧 in 类名们:
        文本 = re.sub(r"(?<![\w])" + re.escape(旧) + r"(?![\w])",
                      前缀 + 旧, 文本)
    return 文本


def _改引用(语句们, 别名表, 短名表, 本别名=None, 别名前缀=None):
    """改写本文件里的引用；被别人导入进来、又展开在本层的那部分整棵跳过。

    `别名前缀` 记的是「这个别名最终落到哪个前缀上」：同一个包在不同文件里
    各起各的别名（甲 / 乙）时，后进来的那个要跟着先到者的前缀走，
    否则 C 后端里就出现 `乙_说` 这种根本不存在的名字。
    """
    别名前缀 = 别名前缀 or {}

    def 走(东西):
        if isinstance(东西, 节点):
            来源 = getattr(东西, "_来自", None)
            if 来源 is not None and 来源 != 本别名:
                return                      # 别的模块的代码，它自己那层已经处理过
            if 东西.种类 == "取成员":
                对 = getattr(东西, "对象", None)
                if 对 is not None and 对.种类 == "标识符" and 对.名 in 别名表:
                    导出 = 别名表[对.名]
                    成员 = getattr(东西, "名", None)
                    if 成员 not in 导出:
                        raise 导入错误(
                            f"模块 `{对.名}` 里没有 `{成员}`",
                            东西.行, 东西.列, getattr(东西, "文件", ""),
                            提示="有的是：" + "、".join(导出))
                    东西.种类 = "标识符"
                    东西.名 = 别名前缀.get(对.名, 对.名 + "_") + 成员
                    东西.__dict__.pop("对象", None)
                    return
            elif 东西.种类 == "标识符" and getattr(东西, "名", None) in 短名表:
                东西.名 = 短名表[东西.名]
                return
            for v in list(东西.__dict__.values()):
                走(v)
        elif isinstance(东西, (list, tuple)):
            for x in 东西:
                走(x)
        elif isinstance(东西, dict):
            for x in 东西.values():
                走(x)

    走(语句们)
