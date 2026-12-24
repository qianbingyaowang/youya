# -*- coding: utf-8 -*-
"""幼雅 词法分析器

设计要点（对应规范 §2）：
1. 中文标识符与关键字之间必须有分隔符；连写时按「最长标识符」读取，
   同时给出一条友好提示（这是全语言最容易被现实打脸的一条，所以必须给提示）。
2. 换行即语句终止；`；` 与换行等价。分号可选。
3. 缩进即块；括号内的换行被忽略。
4. 注释 `#` 到行尾；`//` 等价（兼容）。
5. 字符串支持 “ ” 与 " " 与 ‘ ’ 与 ' '；可跨行；可插值 `{表达式}`。
"""

from .错误 import 词法错误

import re

# 转义花括号的占位符（私有区字符，正常源码不会出现）
左花占位 = "\ue000"
右花占位 = "\ue001"

# 内嵌段支持的语言：词法遇到这些词（在语句开头）就把整段原样吞下来。
# 以后接 js / lua 就往这里加一条，其余流程自动跟上（见 语法/运行时）。
# `py` 走解释器，`c` 走 C 后端（`构建`）。
内嵌语言 = {"py": "Python", "c": "C"}

# 内嵌段里的「桥指令」：`导入幼雅 …` / `导出幼雅 …`
# 这些行不是目标语言的代码，进入编译/执行前先被摘掉，由幼雅自己处理。
桥指令 = re.compile(r"^\s*(导入幼雅|导出幼雅)\s*(.*?)\s*$")


def _拆名单(文):
    if not 文 or 文 in ("全局", "全部", "*"):
        return "全部"
    名们 = []
    for 片 in re.split(r"[,，、\s]+", 文):
        片 = 片.strip()
        if 片:
            名们.append(片)
    return 名们 or "全部"


def _合名单(旧, 新):
    if 旧 is None:
        return 新
    if 旧 == "全部" or 新 == "全部":
        return "全部"
    return 旧 + [名 for 名 in 新 if 名 not in 旧]


def 剥内嵌指令(源):
    """把内嵌段里的桥指令行摘掉。

    返回 (干净源码, 导入, 导出)：
        导入 / 导出 为 None（没写）、"全部"、或名字列表。
    """
    导入 = None
    导出 = None
    留 = []
    for 行文 in 源.split("\n"):
        m = 桥指令.match(行文)
        if not m:
            留.append(行文)
            continue
        种, 参 = m.group(1), m.group(2)
        if 种 == "导入幼雅":
            导入 = _合名单(导入, _拆名单(参))
        else:
            导出 = _合名单(导出, _拆名单(参))
    return "\n".join(留), 导入, 导出


class Token:
    __slots__ = ("类型", "值", "行", "列", "长度", "附加")

    def __init__(self, 类型, 值, 行=0, 列=0, 长度=0, 附加=None):
        self.类型 = 类型      # NUM STR ID KW OP NEWLINE INDENT DEDENT EOF
        self.值 = 值
        self.行 = 行
        self.列 = 列
        self.长度 = 长度
        self.附加 = 附加

    def __repr__(self):
        return f"Token({self.类型}, {self.值!r}, {self.行}:{self.列})"

    def 是(self, 值):
        return self.值 == 值


# ---------------------------------------------------------------- 关键字表

关键字集 = {
    # 分支
    "如果", "再若", "否则", "最后", "则",
    # 循环
    "循环", "遍历", "中", "成员", "每个",
    "跳出", "继续",
    # 直觉别名（等价于上面的正式词）
    "中断", "停止", "跳过", "下一位",
    # 函数
    "定义", "返回", "函数",
    # 类
    "类", "协议", "符合", "继承", "父类", "构造", "属性", "取", "设",
    "私有", "只读", "不可变", "静态", "重写", "新", "自身", "扩展",
    # 类型
    "常", "常量", "任意", "空", "真", "假", "属于", "是",
    # 错误
    "试错", "错误返回", "最终", "抛出", "重抛", "断言", "延迟", "使用",
    # 模块
    "导入", "从", "作为", "导出",
    # 其他
    "枚举", "匹配", "情形", "编译期", "纯", "测试", "产出",
    # 输出（语句式）
    "显示", "输出", "打印", "构建", "写入",
    # 边写边学
    "帮助",
    # Python 内嵌
    "声明", "预声明",
    # 文件级「教小孩」口径（后面的 幼儿 不当关键字，免得挡住「幼儿园」这种名字）
    "特殊声明",
    # 逻辑
    "与", "且", "或", "或者", "非", "并且", "以及",
}

# 运算符
# 名字开头正好是个关键字、但它确实是合法名字的，不提示「是不是漏了空格」
_前缀豁免 = {"取反", "取值", "取整"}
_前缀豁免缓存 = None


def _已知名字():
    """所有「真名字」的集合：内置函数、容器方法、标准库成员、关键字别名。

    这些名字开头碰巧是关键字（`类型` 开头是 `类`，`是否空` 开头是 `是`，`否则如果`
    开头是 `否则`）时不该刷提示——用户没写错，是语言自己的命名撞上了。
    """
    global _前缀豁免缓存
    if _前缀豁免缓存 is not None:
        return _前缀豁免缓存
    集 = set(_前缀豁免)
    try:
        from .帮助 import 名字们
        for 名 in 名字们():
            集.add(名)
            集.add(名.split(".")[-1])
    except Exception:
        pass
    for 名 in ("否则如果", "关键字", "类型名", "默认值", "返回值"):
        集.add(名)
    _前缀豁免缓存 = 集
    return 集

双字符运算符 = ("**", "//", "<<", ">>", "==", "!=", "<=", ">=",
               "+=", "-=", "*=", "/=", "->", "?.", "++", "--")
单字符运算符 = "+-*/%=<>()[]{}.,!:|&~^"

# 全角符号归一化
符号归一 = {
    "，": ",", "：": ":", "；": "；", ";": "\n", "！": "!",
    "（": "(", "）": ")", "【": "【", "】": "】", "〈": "〈", "〉": "〉",
    "．": ".", "＞": ">", "＜": "<", "＝": "=", "＋": "+", "－": "-",
    "＊": "*", "／": "/", "％": "%", "［": "[", "］": "]", "、": ",", "。": "\n",
}

左括号 = {"(", "[", "{", "【", "〈"}
右括号 = {")", "]", "}", "】", "〉"}

字符串开引 = {'"', "“", "'", "‘"}
字符串闭引 = {'"', "”", "'", "’"}
引号配对 = {'"': '"', "“": "”", "'": "'", "‘": "’"}


def 是标识符字符(c):
    return c.isalnum() or c == "_"


class 词法器:
    def __init__(self, 源码, 文件=""):
        源码 = 源码.replace("\r\n", "\n").replace("\r", "\n")
        self.源码 = self._归一源码(源码)
        self.文件 = 文件
        self.行列表 = self.源码.split("\n")
        self.提示列表 = []      # 编译期友好提示（不中断）

    @staticmethod
    def _归一源码(源码):
        """把全角符号换成半角（字符串内部不动），使 `＞=` 能正确读成 `>=`。

        `py` / `c` 段里是别的语言的源码，一个字都不动（0.9.4 起）——
        否则 C 的 `;` 会被当成幼雅行尾，C 代码就被拆烂了。
        """
        行们 = 源码.split("\n")
        出 = []
        在块 = None
        前句 = ""
        for 行文 in 行们:
            if 在块 is not None:
                出.append(行文)
                收 = 行文.rstrip(" \t")
                if 在块 == "c":
                    收尾 = 收.strip() == "end"
                else:
                    收尾 = (收.endswith("end")
                            and (len(收) == 3 or 收[-4] in " \t"))
                if 收尾:
                    在块 = None
                continue
            秃 = 行文.strip()
            if 秃 in 内嵌语言 and 前句 == "声明":
                在块 = 秃
                出.append(行文)
                前句 = 秃
                continue
            if 秃:
                前句 = 秃
            出.append(词法器._归一一行(行文))
        return "\n".join(出)

    @staticmethod
    def _归一一行(源码):
        """只归一「代码」部分；注释原样留着。

        注释里写全角句号（`。`）是很正常的中文写法，可 `。` 本身在代码里
        等价于换行 —— 以前整行无脑归一，注释会在 `。` 处被截断，后半句
        被当成代码去词法分析，于是 `# 注释。后面这几个字` 报「无法识别的字符」。
        0.12.5 起：遇到 `#` 就把剩下的原样搬过去。
        """
        出 = []
        闭 = None
        i = 0
        n = len(源码)
        while i < n:
            c = 源码[i]
            if 闭 is not None:
                出.append(c)
                if c == "\\" and i + 1 < n:
                    出.append(源码[i + 1])
                    i += 2
                    continue
                if c == 闭:
                    闭 = None
                i += 1
                continue
            if c in 字符串开引:
                闭 = 引号配对[c]
                出.append(c)
                i += 1
                continue
            if c == "#":
                出.append(源码[i:])
                break
            if c in 符号归一:
                出.append(符号归一[c])
                i += 1
                continue
            出.append(c)
            i += 1
        return "".join(出)

    # ------------------------------------------------------------ 主循环

    @staticmethod
    def _是语句开头(结果):
        if not 结果:
            return True
        return 结果[-1].类型 in ("NEWLINE", "INDENT", "DEDENT")

    def _读py块(self, pos, 行, 列, 缩进, 语言="py"):
        """从 `py` 右边开始原样吞字符，直到行末独立的 `end`。

        返回 (行, 列, 新位置, 源码)。多行段按所在块的缩进整体左移。
        """
        源码 = self.源码
        n = len(源码)
        起行 = 行
        # C 的收尾更严：整行只有 `end` 才算（C 里 `x->send` 这类结尾不该误判）
        严收尾 = 语言 == "c"
        片段 = []
        while True:
            底 = 源码.find("\n", pos)
            行末 = n if 底 < 0 else 底
            本行 = 源码[pos:行末]
            裁 = 本行.rstrip(" \t")
            if 严收尾:
                # 整行只有 `end`，或者行末是「 end」（C 的 `x->send` 不算）
                是收尾 = 裁.strip() == "end" or 裁.endswith(" end")
            else:
                是收尾 = (裁.endswith("end")
                          and (len(裁) == 3 or 裁[-4] in " \t"))
            if 是收尾:
                if 严收尾:
                    片段.append("" if 裁.strip() == "end"
                              else 裁[:-3].rstrip(" \t"))
                else:
                    片段.append(裁[:-3].rstrip(" \t"))
                if 底 < 0:
                    pos = n
                else:
                    pos = 底 + 1
                    行 += 1
                列 = 1
                return 行, 列, pos, self._去py缩进(片段, 缩进)
            片段.append(本行)
            if 底 < 0:
                raise 词法错误(
                    f"`{语言}` 块没有收尾：这一段的最后要有一行 `end`",
                    起行, 1, self.文件, self.取行(起行),
                    f"写法：`声明` 换行，然后 `{语言} …`，最后一行写 `end`",
                )
            pos = 底 + 1
            行 += 1

    @staticmethod
    def _去py缩进(片段, 缩进):
        if not 片段:
            return ""
        出 = [片段[0]]
        for 行文 in 片段[1:]:
            k = 0
            while k < 缩进 and k < len(行文) and 行文[k] == " ":
                k += 1
            出.append(行文[k:])
        return "\n".join(出).strip("\n")

    def 分词(self):
        源码 = self.源码
        n = len(源码)
        i = 0
        行 = 1
        列 = 1
        缩进栈 = [0]
        深度 = 0
        花深 = 0
        结果 = []
        行首 = True

        def 推(类型, 值, 长=0, 附加=None, 用行=None, 用列=None):
            结果.append(Token(类型, 值, 用行 or 行, 用列 or 列, 长, 附加))

        while i < n:
            c = 源码[i]

            # ---------- 行首缩进处理
            if 行首 and 深度 == 0 and 花深 == 0:
                j = i
                宽 = 0
                while j < n and 源码[j] in " \t":
                    宽 += 4 if 源码[j] == "\t" else 1
                    j += 1
                if j >= n:
                    break
                if 源码[j] == "\n":
                    i = j + 1
                    行 += 1
                    列 = 1
                    continue
                if 源码[j] == "#":
                    while j < n and 源码[j] != "\n":
                        j += 1
                    i = j + 1 if j < n else n
                    行 += 1
                    列 = 1
                    continue
                if 宽 > 缩进栈[-1]:
                    缩进栈.append(宽)
                    推("INDENT", 宽, 用行=行, 用列=1)
                else:
                    while 宽 < 缩进栈[-1]:
                        缩进栈.pop()
                        推("DEDENT", 0, 用行=行, 用列=1)
                    if 宽 != 缩进栈[-1]:
                        raise 词法错误(
                            "缩进不一致：这一行比外层的块更浅，但又不等于任何外层缩进",
                            行, 1, self.文件, self.取行(行),
                            "检查这一行的空格数，块内必须对齐",
                        )
                i = j
                列 = 宽 + 1
                行首 = False
                continue

            行首 = False

            # ---------- 空白
            if c == " ":
                i += 1
                列 += 1
                continue
            if c == "\t":
                i += 1
                列 += 4
                continue
            if c == "\\" and i + 1 < n and 源码[i + 1] == "\n":
                i += 2
                行 += 1
                列 = 1
                continue

            # ---------- 换行
            if c == "\n":
                i += 1
                if 深度 == 0:
                    推("NEWLINE", "\n", 用行=行, 用列=列)
                行 += 1
                列 = 1
                行首 = True
                continue

            # ---------- 注释（只有 `#`；`//` 留给整除，避免二义）
            if c == "#":
                while i < n and 源码[i] != "\n":
                    i += 1
                continue

            # ---------- 字符串
            if c in 字符串开引:
                起行, 起列 = 行, 列
                文本, 长, 行, 列, i = self._读字符串(i, 行, 列)
                推("STR", 文本, 长, 用行=起行, 用列=起列)
                continue
            # ---------- 数字
            if c.isdigit():
                起行, 起列 = 行, 列
                j = i
                while j < n and 源码[j].isdigit():
                    j += 1
                if j + 1 < n and 源码[j] == "." and 源码[j + 1].isdigit():
                    j += 1
                    while j < n and 源码[j].isdigit():
                        j += 1
                    值 = float(源码[i:j])
                else:
                    值 = int(源码[i:j])
                长 = j - i
                推("NUM", 值, 长, 用行=起行, 用列=起列)
                列 += 长
                i = j
                continue

            # ---------- 标识符 / 关键字（最长匹配）
            if 是标识符字符(c):
                起行, 起列 = 行, 列
                j = i
                while j < n and 是标识符字符(源码[j]):
                    j += 1
                词 = 源码[i:j]
                长 = j - i

                # 内嵌语言段：`py … end` 里原样吞字符，不当幼雅词法看
                if 词 in 内嵌语言 and self._是语句开头(结果) \
                        and j < n and 源码[j] in " \t\n":
                    k = j
                    while k < n and 源码[k] in " \t":
                        k += 1
                    if k < n and 源码[k] not in "=.:,)]+-*/%":
                        行, 列, i, 源 = self._读py块(k, 行, 列 + 长, 起列 - 1, 词)
                        推("PYBLOCK", 源, 用行=起行, 用列=起列, 附加=词)
                        推("NEWLINE", "\n", 用行=行, 用列=1)
                        行首 = True
                        continue

                if 词 in 关键字集:
                    推("KW", 词, 长, 用行=起行, 用列=起列)
                else:
                    推("ID", 词, 长, 用行=起行, 用列=起列)
                    前一个 = 结果[-2].值 if len(结果) >= 2 else None
                    前缀 = self._找关键字前缀(词)
                    if 前缀 and 前一个 not in (".", "?.", "："):
                        if 词 in _已知名字():
                            前缀 = None
                    if 前缀 and 前一个 not in (".", "?.", "："):
                        self.提示列表.append(
                            f"{self.文件}:{起行}:{起列}  `{词}` 是一个标识符。"
                            f"它开头正好是关键字 `{前缀}`，如果你本意是调用关键字，"
                            f"请写成 `{前缀} {词[len(前缀):]}`（关键字与名字之间必须有空格）。"
                        )
                列 += 长
                i = j
                continue

            # ---------- 运算符（长优先）
            匹配 = None
            for op in 双字符运算符:
                if 源码.startswith(op, i):
                    匹配 = op
                    break
            if 匹配:
                推("OP", 匹配, 2)
                i += len(匹配)
                列 += len(匹配)
                continue

            if c in 单字符运算符:
                推("OP", c, 1)
                if c == "{":
                    花深 += 1          # 花括号是块，不是括号：换行照常保留
                elif c == "}":
                    花深 = max(0, 花深 - 1)
                elif c in 左括号:
                    深度 += 1
                elif c in 右括号:
                    深度 = max(0, 深度 - 1)
                i += 1
                列 += 1
                continue

            if c in 符号归一:
                归 = 符号归一[c]
                if c == "；" or 归 == "\n":
                    推("NEWLINE", "\n")
                elif c in 左括号 or c in 右括号:
                    推("OP", c, 1)
                    深度 += 1 if c in 左括号 else -1
                else:
                    推("OP", 归, 1)
                i += 1
                列 += 1
                continue

            raise 词法错误(
                f"无法识别的字符 `{c}`",
                行, 列, self.文件, self.取行(行),
                "删掉它，或者换成合法的符号",
            )

        # 收尾
        while len(缩进栈) > 1:
            缩进栈.pop()
            结果.append(Token("DEDENT", 0, 行, 列))
        结果.append(Token("EOF", "EOF", 行, 列))
        return 结果

    # ------------------------------------------------------------ 子过程

    def 取行(self, 行):
        if 1 <= 行 <= len(self.行列表):
            return self.行列表[行 - 1]
        return ""

    def _找关键字前缀(self, 词):
        """词是否以某个关键字开头，且剩余部分非空。返回最长的那个关键字。"""
        最佳 = ""
        for k in 关键字集:
            if len(词) > len(k) and 词.startswith(k) and len(k) > len(最佳):
                最佳 = k
        return 最佳

    def _读字符串(self, i, 行, 列):
        源码 = self.源码
        n = len(源码)
        开 = 源码[i]
        闭 = 引号配对[开]
        i += 1
        列 += 1
        缓冲 = []
        长 = 1
        while i < n:
            c = 源码[i]
            if c == 闭:
                i += 1
                列 += 1
                长 += 1
                return "".join(缓冲), 长, 行, 列, i
            if c == "\\" and i + 1 < n:
                e = 源码[i + 1]
                if e == "n":
                    缓冲.append("\n")
                elif e == "t":
                    缓冲.append("\t")
                elif e == "r":
                    缓冲.append("\r")
                elif e == "0":
                    缓冲.append("\0")
                elif e == "\\":
                    缓冲.append("\\")
                elif e == "{":
                    缓冲.append(左花占位)
                elif e == "}":
                    缓冲.append(右花占位)
                else:
                    缓冲.append(e)
                i += 2
                列 += 2
                长 += 2
                continue
            if c == "\n":
                缓冲.append("\n")
                i += 1
                行 += 1
                列 = 1
                长 += 1
                continue
            缓冲.append(c)
            i += 1
            列 += 1
            长 += 1
        raise 词法错误(
            "字符串没有闭合",
            行, 列, self.文件, self.取行(行),
            f"这个字符串用 {开} 开头，必须用 {闭} 结尾",
        )


def 分词(源码, 文件=""):
    器 = 词法器(源码, 文件)
    return 器.分词(), 器.提示列表
