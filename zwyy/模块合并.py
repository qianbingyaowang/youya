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
           "图像", "声音", "智能")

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
            with open(文件, encoding="utf-8") as f:
                模块源码[文件] = f.read().splitlines()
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
    """`导入 彩色日志` 也去 `依赖` 目录里找（包管理器装的东西都在这儿）。"""
    出 = []
    当前 = os.path.abspath(目录)
    for _ in range(4):                       # 往上找三四层足够
        依赖 = os.path.join(当前, "依赖")
        if os.path.isdir(依赖):
            出.extend(_模块候选(依赖, 名))
        父 = os.path.dirname(当前)
        if 父 == 当前:
            break
        当前 = 父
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


def _处理(树, 目录, 栈, 已并入, 本别名=None):
    """把 树.语句 里的模块导入展开掉（递归处理依赖）。"""
    别名表 = {}     # 别名 -> 导出表
    短名表 = {}     # 本文件里可以直接用的名字 -> 真实名字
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
                提示="找过：" + "；".join(候选) +
                     "（`导入 子目录.工具` 找同目录下的 .zwyy 或同名文件夹）")

        if 子路径 in 栈:
            链 = " → ".join(os.path.basename(p) for p in 栈 + [子路径])
            raise 导入错误(
                f"模块循环导入：{链}",
                getattr(s, "行", 0), getattr(s, "列", 0), getattr(s, "文件", ""),
                提示="把互相依赖的那部分抽到第三个模块里，或者只保留单向导入")

        别名 = (getattr(s, "别名", None) or 名.split(".")[-1])
        if 子路径 in 已并入:
            旧别名 = 已并入[子路径][2]
            if 旧别名 != 别名:
                raise 导入错误(
                    f"模块 `{名}` 上面已经用别名 `{旧别名}` 导入过了",
                    getattr(s, "行", 0), getattr(s, "列", 0), getattr(s, "文件", ""),
                    提示="同一个模块只留一个别名，或者把 `从 … 导入` 写在 `导入 …` 之前统一")
            导出, 前缀 = 已并入[子路径][0], 已并入[子路径][1]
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
            continue
        if 种 == "导入" and 别名 in 别名表:
            raise 导入错误(
                f"别名 `{别名}` 被用了两次",
                getattr(s, "行", 0), getattr(s, "列", 0), getattr(s, "文件", ""),
                提示="用 `导入 X 作为 别的名` 区分开")

        try:
            with open(子路径, encoding="utf-8") as f:
                子源码 = f.read()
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
        _改名字(子树, 导出, 前缀)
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
    _改引用(新语句, 别名表, 短名表, 本别名)


def _改名字(树, 导出, 前缀):
    """模块自己的名字全部加前缀：顶层名、标识符、类型标注。"""
    类名们 = [n for n, 种 in 导出.items() if 种 in ("类", "枚举")]

    for s in getattr(树, "语句", []):
        if getattr(s, "名", None) in 导出:
            s.名 = 前缀 + s.名

    for n in _所有节点(getattr(树, "语句", [])):
        if n.种类 == "标识符" and getattr(n, "名", None) in 导出:
            n.名 = 前缀 + n.名
        elif n.种类 == "类" and getattr(n, "父类", None) in 导出:
            n.父类 = 前缀 + n.父类
        elif n.种类 == "枚举模式" and getattr(n, "枚举", None) in 导出:
            n.枚举 = 前缀 + n.枚举
        # 类型标注是纯文本，按词边界替换（中文也是「词」，所以不用 \b）
        for 字段 in ("返回类型", "类型"):
            旧 = getattr(n, 字段, None)
            if isinstance(旧, str):
                新 = _换类型名(旧, 类名们, 前缀)
                if 新 != 旧:
                    setattr(n, 字段, 新)
        for 参 in (getattr(n, "参数", None) or []):
            if isinstance(参, dict):
                旧 = 参.get("类型")
                if isinstance(旧, str):
                    新 = _换类型名(旧, 类名们, 前缀)
                    if 新 != 旧:
                        参["类型"] = 新


def _换类型名(文本, 类名们, 前缀):
    for 旧 in 类名们:
        文本 = re.sub(r"(?<![\w])" + re.escape(旧) + r"(?![\w])",
                      前缀 + 旧, 文本)
    return 文本


def _改引用(语句们, 别名表, 短名表, 本别名=None):
    """改写本文件里的引用；被别人导入进来、又展开在本层的那部分整棵跳过。"""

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
                    东西.名 = 对.名 + "_" + 成员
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
