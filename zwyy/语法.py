# -*- coding: utf-8 -*-
"""幼雅 语法分析器（手写递归下降）

对应规范 §4（EBNF）与 §5（优先级）。

设计取舍：
- 手写递归下降而不是生成器，因为中文关键字边界需要高度定制化的错误提示。
- 类型标注会真的检查（渐进类型：没标注的地方按 `任意` 放行，见 `类型检查.py`），
  运行时再用 `是` / 类型名收窄做判断。
"""

import ast
import re

from .错误 import 语法错误, 未实现错误
from .节点 import 节点
from .词法 import (Token, 词法器, 左花占位, 右花占位, 内嵌语言, 剥内嵌指令,
                   桥指令, _拆名单, _合名单, 关键字集 as 关键字表)

# 构建工程专用限制词（0.12.18）：每一个都必须在检查/编译期真的产生效果，
# 不做「写了没反应」的假词。带参的词在括号里写参数。
限制词集 = {"非负", "正", "值域", "不可变", "对齐",
            "非零", "偶", "奇", "无符号", "只读", "紧凑", "不越界",
            "不重叠"}
限制词参数数 = {"值域": 2, "对齐": 1}


# ---------------------------------------------------------------- c 段自动识别
# 只认「一眼能翻成幼雅类型」的 C。认不出的不猜，悄悄跳过。

c基型 = {
    "void": "空",
    "int": "整数", "long": "整数", "short": "整数", "char": "整数",
    "signed": "整数", "unsigned": "整数", "size_t": "整数", "ssize_t": "整数",
    "int8_t": "整数", "int16_t": "整数", "int32_t": "整数", "int64_t": "整数",
    "uint8_t": "整数", "uint16_t": "整数", "uint32_t": "整数", "uint64_t": "整数",
    "double": "小数", "float": "小数",
    "bool": "布尔", "_Bool": "布尔",
}

宏定义 = re.compile(r"^#\s*define\s+([A-Za-z_\u4e00-\u9fff]\w*)\s+([^\s(].*)$")
声明修饰 = ("static", "inline", "extern", "const", "register", "volatile")


def _拆类型和名(头):
    """`static const char * 问候` → ("char *", "问候")；拆不出给 (None, None)。"""
    for 词 in 声明修饰:
        if 头.startswith(词 + " ") or 头.startswith(词 + "\t"):
            头 = 头[len(词):].strip()
    m = re.match(r"^(.*?)([A-Za-z_\u4e00-\u9fff]\w*)$", 头)
    if not m:
        return None, None
    型 = m.group(1).strip()
    名 = m.group(2)
    if not 型:
        return None, None
    return 型, 名


def _认C函数(算):
    """`long 平方(long x) { … }` → (返回型, 名, 参数们)；原型/认不出给 None。"""
    左 = 算.find("(")
    if 左 < 0:
        return None
    右 = 算.find(")", 左)
    if 右 < 0:
        return None
    尾 = 算[右 + 1:].strip()
    if 尾 and not 尾.startswith("{"):
        return None                      # 以 `;` 收尾的就是函数原型，跳过
    型, 名 = _拆类型和名(算[:左].strip())
    if 名 is None:
        return None
    返回 = _C型到幼雅(型)
    if 返回 is None:
        return None
    参数 = _C参数(算[左 + 1:右])
    if 参数 is None:
        return None
    return 返回, 名, 参数


def _认C变量(算):
    """`static long 上限 = 99;` → (型, 名)；不是声明给 None。"""
    if not 算.endswith(";"):
        return None
    体 = 算[:-1]
    if "=" in 体:
        体 = 体.split("=", 1)[0]
    if any(算.startswith(词 + " ") for 词 in ("return", "if", "while", "for",
                                              "switch", "case", "goto", "break",
                                              "continue", "else", "do")):
        return None
    型, 名 = _拆类型和名(" ".join(体.split()))
    if 名 is None:
        return None
    幼 = _C型到幼雅(型)
    if 幼 is None:
        return None
    return 幼, 名


def _C型到幼雅(文本):
    """`long` → 整数、`const char *` → 文本、`void *` → 任意；认不出给 None。"""
    if 文本 is None:
        return None
    干净 = " ".join(文本.replace("const", " ").split())
    星 = 干净.count("*")
    基 = 干净.replace("*", " ").strip()
    基 = " ".join(基.split())
    if 星 == 0:
        return c基型.get(基) if 基 in c基型 else None
    if 星 == 1:
        if 基 == "char":
            return "文本"
        if 基 == "void":
            return "任意"
    return None


def _C参数(参文):
    """`long 甲, long 乙` → [{名, 类型}]；有一个认不出就整体 None。"""
    参文 = 参文.strip()
    if not 参文 or " ".join(参文.split()) == "void":
        return []
    出 = []
    for 片 in 参文.split(","):
        片 = " ".join(片.strip().split())
        if not 片:
            continue
        m = re.match(r"^(.*?)([A-Za-z_\u4e00-\u9fff]\w*)$", 片)
        if not m:
            return None
        型 = _C型到幼雅(m.group(1).strip())
        if 型 is None or 型 == "空":
            return None
        出.append({"名": m.group(2), "类型": 型, "默认": None, "行": 0, "列": 0})
    return 出

# 二元运算符优先级（数字越大结合越紧）
# 0.12.41 起向 Python 靠：比较 < 位或 < 位异或 < 位与 < 移位 < 加减 < 乘除。
# 原来 `&`(21) 比 `==`(40) 松，`甲 & 3 == 1` 会被读成 `甲 & (3 == 1)`（C 的坑）；
# `<<`(45) 比 `+`(50) 松，`1 << 2 + 3` 读成 `1 << 5`。这两条都改掉了。
二元优先 = {
    "或": 10, "或者": 10,
    "与": 20, "且": 20,
    "==": 40, "!=": 40, "<": 40, ">": 40, "<=": 40, ">=": 40,
    "|": 42,
    "^": 43,
    "&": 44,
    "<<": 46, ">>": 46,
    "+": 50, "-": 50,
    "*": 60, "/": 60, "//": 60, "%": 60,
    "**": 70,
}

比较符 = {"==", "!=", "<", ">", "<=", ">="}
赋值符 = {"=", "+=", "-=", "*=", "/="}

# 允许「冒号标签参数」的内置函数（必须是已知名字，否则会和块冒号冲突）
标签函数集 = {"输入", "输入整数", "输入小数", "输入是否"}

# v0.2 才实现的语法，遇到时给明确提示
待实现关键字 = {
    "编译期": "编译期求值",
    "测试": "内置测试块",
}


class 语法分析器:
    def __init__(self, 词列表, 文件="", 词法器实例=None):
        self.词 = 词列表
        self.i = 0
        self.文件 = 文件
        self.器 = 词法器实例
        self.禁止内嵌 = set()        # `预声明 非 …` 立的规矩，作用于整个文件
        self.允许预声明 = True       # 只有文件最前面能写
        self.教学模式 = False        # `特殊声明 幼儿` 打开后为真
        self.构建工程 = False        # `构建工程` 打开后为真（目标是编译成原生程序）
        self.结构名集 = set()        # 已声明的结构名：`粒子 我` 这种前置声明靠它

    # ------------------------------------------------------------ 基础

    def 当前(self, 偏移=0):
        j = self.i + 偏移
        if j >= len(self.词):
            return self.词[-1]
        return self.词[j]

    def 前进(self):
        t = self.词[self.i]
        if self.i < len(self.词) - 1:
            self.i += 1
        return t

    def 是(self, 值):
        t = self.当前()
        if t.值 != 值:
            return False
        # 字符串/数字字面量的「值」也可能正好等于一个符号：
        # 比如 f(")") 里的 ")"，如果只看值就会被误判成调用的右括号。
        # 符号位置的判断必须要求它是一个符号 token。
        if t.类型 in ("STR", "NUM"):
            return False
        return True

    def 接受(self, 值):
        if self.是(值):
            return self.前进()
        return None

    def 取行(self, 行):
        if self.器:
            return self.器.取行(行)
        return ""

    def 名字段(self, 说明="名字"):
        """一个名字段：ID 优先，关键字也收。

        只给「名字本来就自由」的位置用（类名、模块名）。关键字当变量名仍然挡在外面。
        """
        t = self.当前()
        if t.类型 in ("ID", "KW"):
            self.前进()
            return t.值
        self.报错(f"这里应该是一个{说明}，但遇到了 `{t.值}`")

    def 模块名段(self):
        """模块名位置放宽：关键字也能当模块名。

        库文件叫 `结构.zwyy`（`结构` 同时是值类型关键字），用户写 `导入 结构`
        天经地义；以前这里只收 ID，直接被判成「这里应该是一个模块名」。
        名字位置本来就是自由的，放宽不会让别处变含糊。

        实现只剩一行：规则和 `名字段` 一模一样，只有报错里那个词不同。
        原来这里是整段复制的，改一处忘另一处就会「一半放宽一半没放宽」。
        """
        return self.名字段("模块名")

    def 报错(self, 消息, tok=None, 提示="", 类别=语法错误):
        tok = tok or self.当前()
        raise 类别(消息, tok.行, tok.列, self.文件, self.取行(tok.行), 提示,
                   max(1, tok.长度 or 1))

    def 期望(self, 值, 说明=""):
        if self.是(值):
            return self.前进()
        self.报错(f"这里应该是 `{值}`，但遇到了 `{self.当前().值}`",
                 提示=说明)

    def _拆右尖(self):
        """`列表<列表<整数>>` 里的 `>>` 在类型位置要拆成两个 `>`。

        词法把 `>>` 当成位移运算符（`1 >> 4`），只有类型上下文才知道
        这里其实是两个泛型闭合。拆出来的尾巴插回词流，下一个 `>` 继续用。
        """
        t = self.当前()
        if t.值 in (">>", ">>>"):
            尾 = t.值[1:]
            self.词[self.i] = Token(t.类型, ">", t.行, t.列)
            self.词.insert(self.i + 1,
                           Token(t.类型, 尾[1:] if len(尾) > 1 else ">",
                                 t.行, t.列 + 1))
            return True
        return False

    def 期望右尖(self):
        if self.是(">"):
            return self.前进()
        if self._拆右尖():
            return self.前进()
        self.报错(f"这里应该是 `>`，但遇到了 `{self.当前().值}`")

    def 期望类型(self, 类型, 说明=""):
        if self.当前().类型 == 类型:
            return self.前进()
        self.报错(f"这里应该是一个{说明 or 类型}，但遇到了 `{self.当前().值}`")

    def 跳过换行(self):
        while self.当前().类型 == "NEWLINE":
            self.前进()

    def 收尾换行(self):
        self.跳过换行()

    # ------------------------------------------------------------ 顶层

    def 解析程序(self):
        语句列表 = []
        self.跳过换行()
        while self.当前().类型 != "EOF":
            if self.当前().类型 == "DEDENT":
                self.前进()
                continue
            语句列表.append(self.语句())
            if 语句列表[-1].种类 not in ("预声明", "特殊声明", "构建工程"):
                self.允许预声明 = False
            self.跳过换行()
        return 节点("程序", 语句=self._合并扩展(语句列表))

    def _合并扩展(self, 语句列表):
        """把 `扩展 类名：` 的成员并进那个类，然后把 扩展 语句删掉。

        放在解析收尾做，是为了让类型检查 / 解释器 / C 后端都看不到
        `扩展` 这个东西 —— 它们看到的仍然是一个普通的类。
        """
        类表 = {}
        for n in 语句列表:
            if n.种类 == "类":
                类表[n.名] = n
        出 = []
        for n in 语句列表:
            if n.种类 != "扩展":
                出.append(n)
                continue
            目标 = 类表.get(n.名)
            if 目标 is None:
                raise 语法错误(
                    f"`扩展 {n.名}` 找不到这个类",
                    n.行, n.列, self.文件, self.取行(n.行),
                    "先写 `类 {n.名}：`，再写 `扩展 {n.名}：`",
                )
            已有 = {m.名 for m in 目标.成员 if m.种类 == "方法"}
            for m in n.成员:
                if m.种类 == "方法" and m.名 in 已有:
                    raise 语法错误(
                        f"类 `{n.名}` 里已经有 `{m.名}` 了",
                        m.行, m.列, self.文件, self.取行(m.行),
                        "扩展里不要重复定义已有的方法",
                    )
                目标.成员.append(m)
        return 出

    # ------------------------------------------------------------ 语句

    def _预声明(self, tok):
        """`预声明 非 py` / `预声明 非 全部`：给整个文件立一条规矩。

        写了之后，这个文件里再出现对应的内嵌块就直接报语法错 —— 是承诺，
        不是提示。第三方库够用之后，想证明「这份文件一点外部语言都不掺」，
        在开头写一行就够，检查器和别人都能验。
        """
        self.已有预声明 = tok.行 == 1
        头一行是声明 = (tok.行 == 2 and getattr(self, "已有特殊声明", False))
        if not self.允许预声明 or (tok.行 != 1 and not 头一行是声明):
            self.报错(
                "`预声明` 要写在文件最前面（`特殊声明` 之下可以紧跟一行）",
                tok,
                "它是对整个文件立的规矩，夹在代码中间就没有意义了；"
                "挪到第一行再写一遍")
        self.前进()
        self.期望("非", "写法：`预声明 非 py` 或 `预声明 非 全部`")
        可写 = sorted(内嵌语言) + ["全部"]
        语言们 = []
        while True:
            当前 = self.当前()
            if 当前.值 not in 可写:
                self.报错(
                    "`预声明 非` 后面只认 "
                    + "、".join(f"`{x}`" for x in 可写)
                    + f"，这里写的是 `{当前.值}`",
                    当前,
                    "`非 py` = 这份文件绝不用 Python 块；"
                    "`非 全部` = 任何内嵌语言都不用；"
                    "要写多个就逗号隔开：`预声明 非 py, c`")
            self.前进()
            if 当前.值 not in 语言们:
                语言们.append(当前.值)
            if not self.接受(","):
                break
        self.禁止内嵌.update(语言们)
        return 节点("预声明", 行=tok.行, 列=tok.列, 语言=语言们)

    def _前置类型声明(self, tok):
        """`类型 名 = 值` —— 构建工程里允许类型写在名字前面。"""
        起点 = self.i
        self._误用限制 = None
        try:
            型 = self.类型名()
            名 = self.期望类型("ID", "变量名").值
            值 = None
            if self.是("="):
                self.前进()
                值 = self.表达式()
            elif not (self.是(";") or self.当前().类型 in ("换行", "EOF", "NEWLINE")):
                raise 语法错误("这里要写 `=` 接初值，或者直接换行",
                               self.当前().行, self.当前().列, self.文件,
                               self.取行(self.当前().行))
            return 节点("赋值标注", 行=tok.行, 列=tok.列,
                        名=名, 类型=型, 值=值, 限制=[])
        except 语法错误:
            self.i = 起点
            return None

    def _限制声明(self, tok):
        """`限制词* 类型 名 = 值` —— 只在 `构建工程` 文件里成立。

        解析不出来就回滚，交回普通语句处理（比如用户真有个变量叫「正」）。
        """
        起点 = self.i
        self._误用限制 = None
        try:
            限制 = []
            while (self.当前().类型 in ("ID", "KW")
                   and self.当前().值 in 限制词集):
                词 = self.前进().值
                参 = []
                if self.是("("):
                    self.前进()
                    需要 = 限制词参数数.get(词, 0)
                    for k in range(需要):
                        t = self.当前()
                        if t.类型 != "NUM":
                            raise 语法错误(
                                f"`{词}` 的括号里要写 {需要} 个数",
                                t.行, t.列, self.文件, self.取行(t.行),
                                f"例如：`{词}(" + ", ".join(["0"] * 需要) + ")`")
                        self.前进()
                        参.append(int(t.值))
                        if k + 1 < 需要:
                            self.期望(",")
                    self.期望(")")
                限制.append((词, 参))
            型 = self.类型名()
            名 = self.期望类型("ID", "变量名").值
            self.期望("=")
            值 = self.表达式()
            if not self.构建工程:
                self._误用限制 = (tok.行, tok.列, tok.值)
                self.i = 起点
                return None
            return 节点("赋值标注", 行=tok.行, 列=tok.列,
                        名=名, 类型=型, 值=值, 限制=限制)
        except 语法错误:
            self.i = 起点
            return None

    def _上面只有注释(self, 行):
        """第 1 行到第 N-1 行如果全是空行 / `#` 注释，就当作没写东西。

        大家习惯先写一行说明文件干什么，再写 `构建工程`；这种写法不该报错。
        """
        空行 = {"NEWLINE", "换行", "EOF"}
        for t in self.词[:getattr(self, "i", 0)]:
            if t.行 >= 行:
                break
            if t.类型 not in 空行:
                return False
        return True

    def _构建工程声明(self, tok):
        """`构建工程`：这份文件当作要编译成原生程序的工程来严查。

        排在文件最前面（第 1 行；第 1 行已经是 `预声明` 时紧跟其后）。
        打开后：不许 `声明 py`、不许 `特殊声明`、类型必须定得下来。
        """
        if self.教学模式:
            raise 语法错误(
                "这一行之前已经写了 `特殊声明`，不能再来 `构建工程`",
                tok.行, tok.列, self.文件, self.取行(tok.行),
                "`特殊声明` 是教学档（放宽语法），`构建工程` 是编译档（要求类型严），"
                "两者只能选一个，把其中一行删掉。",
            )
        紧随预声明 = (tok.行 == 2 and getattr(self, "已有预声明", False))
        if tok.行 != 1 and not 紧随预声明 and not self._上面只有注释(tok.行):
            raise 语法错误(
                "`构建工程` 只能写在文件最前面",
                tok.行, tok.列, self.文件, self.取行(tok.行),
                "它要管整份文件（类型怎么查、怎么编译），所以得写在第一行；"
                "第 1 行已经是 `预声明` 的话，它可以紧跟在第 2 行。",
            )
        self.构建工程 = True
        self.已有构建工程 = True
        self.前进()
        return 节点("构建工程", 行=tok.行, 列=tok.列)

    def _特殊声明(self, tok):
        """`特殊声明 幼儿 / 少年 / 青年`：声明这份文件的读者年龄档。

        打开之后，同一个文件里的报错改成对着这个年龄说话的口径 ——
        幼儿（8–12 岁）先安慰、少年（13–17 岁）直话加解释、青年（18–22 岁）
        接近工程口径但把术语说明白；三档都一次只讲一个错。
        它只管「怎么说」，不动「算什么」：算出来的结果和平时一模一样。
        """
        if self.构建工程:
            raise 语法错误(
                "`构建工程` 和 `特殊声明` 不能同时写",
                tok.行, tok.列, self.文件, self.取行(tok.行),
                "`特殊声明` 是放宽语法给孩子写大白话，`构建工程` 是要求类型"
                "严到能静态编译——两者方向相反，只能选一个。",
            )
        self.已有特殊声明 = tok.行 == 1
        紧随预声明 = (tok.行 == 2 and getattr(self, "已有预声明", False))
        if tok.行 != 1 and not 紧随预声明:
            self.报错(
                "`特殊声明` 只能写在文件第 1 行",
                tok,
                "它是对整个文件说话方式的设定，夹在代码中间就晚了；"
                "挪到第一行再写一遍")
        # 一看就"特殊声明"，不管后面写没写对，先把讲法切成最软的一档 ——
        # 免得这一行自己写错了还甩一句硬邦邦的术语过去。
        from .错误 import 设置教学模式, 教学档位
        设置教学模式("幼儿")
        self.教学模式 = "幼儿"
        self.前进()
        当前 = self.当前()
        if 当前.值 not in 教学档位:
            self.报错(
                "`特殊声明` 后面写 `幼儿`（8–12 岁）、`少年`（13–17 岁）或 `青年`（18–22 岁），"
                "这里写的是 `%s`" % 当前.值,
                当前,
                "写法：`特殊声明 少年` —— 意思是「这份文件的读者是这个年龄，"
                "报错请按这个年龄讲」；年龄档由写代码（或带孩子）的人自己定")
        self.教学模式 = 当前.值
        设置教学模式(当前.值)
        self.前进()
        return 节点("特殊声明", 行=tok.行, 列=tok.列, 模式=当前.值)

    def 语句(self):
        tok = self.当前()

        # `紧凑 结构 名`：紧凑是提示词（谁都能写，不强制构建工程）
        if (tok.类型 == "ID" and tok.值 == "紧凑"
                and self.当前(1).值 == "结构"):
            self.前进()
            return self.结构语句()

        if tok.类型 == "KW":
            名 = tok.值
            if 名 == "符合":
                self.报错(
                    "`符合` 只能写在类里",
                    提示="两种写法：`类 名 符合 协议名：` 写在类头上，"
                        "或者在类体里单独写一行 `符合 协议名`（多个协议用全角逗号隔开）")
            if 名 in ("显示", "输出", "打印"):
                self.前进()
                值 = None
                if self.是("(") and self.当前(1).值 == ")":
                    self.前进()
                    self.前进()
                elif self.当前().类型 not in ("NEWLINE", "DEDENT", "EOF", "}"):
                    值 = self.表达式()
                    # `显示 a, b` / `显示 a、b` —— Python 习惯，幼雅一次只显示一个值
                    if self.是(",") or self.是("、") or self.是("，"):
                        self.报错(
                            "`显示` 后面只能跟一个表达式，这里是第二个值",
                            提示="分行写：`显示 a` 然后 `显示 b`；"
                                "一行里要并排显示就先把它们装进列表，比如 `显示 [a, b]`")
                return 节点("显示", 行=tok.行, 列=tok.列, 值=值)

            if 名 == "帮助":
                self.前进()
                目标 = None
                if self.当前().类型 not in ("NEWLINE", "DEDENT", "EOF", "}"):
                    片 = []
                    while self.当前().类型 not in ("NEWLINE", "DEDENT",
                                                  "EOF", "}"):
                        片.append(str(self.当前().值))
                        self.前进()
                    目标 = "".join(片)
                return 节点("帮助", 行=tok.行, 列=tok.列, 目标=目标)

            if 名 == "如果":
                return self.如果语句()

            if 名 == "循环":
                self.前进()
                条件 = None
                if not self.是(":") and self.当前().类型 != "NEWLINE":
                    条件 = self.表达式()
                体 = self.块()
                return 节点("循环", 行=tok.行, 列=tok.列, 条件=条件, 体=体)

            if 名 == "遍历":
                return self.遍历语句()

            if 名 == "并行":
                if not self.构建工程:
                    raise 语法错误(
                        "`并行` 只能写在 `构建工程` 文件里"
                        "（普通文件走解释器，没有多核可分）",
                        tok.行, tok.列, self.文件)
                self.前进()
                if not self.是("遍历"):
                    raise 语法错误(
                        "`并行` 后面只能跟 `遍历`：并行 遍历 表 中 项 ：",
                        tok.行, tok.列, self.文件)
                节 = self.遍历语句()
                节.种类 = "并行遍历"
                return 节

            if 名 in ("内联", "热", "纯", "冷") and not self.构建工程:
                raise 语法错误(
                    "`内联` / `热` / `纯` / `冷` 只能写在 `构建工程` 文件里",
                    tok.行, tok.列, self.文件)

            if 名 in ("内联", "热", "纯", "冷"):
                # 函数级限制词：可以叠加，例如 `内联 热 定义 f(...)`
                词们 = []
                while self.当前().类型 == "KW" and self.当前().值 in ("内联", "热", "纯", "冷"):
                    词们.append(self.当前().值)
                    self.前进()
                if not self.是("定义") and not self.是("函数"):
                    raise 语法错误(
                        "`内联` / `热` / `纯` / `冷` 后面要跟 `定义 函数名(...)`",
                        tok.行, tok.列, self.文件)
                节 = self.定义语句()
                节.函数限制 = 词们
                return 节

            if 名 == "汇编":
                # `汇编 … end`：里面原样是汇编指令，构建时整段塞进
                # `__asm__ __volatile__(…)`。只做内联，不接管寄存器分配。
                下 = self.当前()
                if 下.类型 != "PYBLOCK" or 下.附加 != "汇编":
                    raise 语法错误(
                        "`汇编` 要单独占一行，下面写指令，最后一行写 `end`",
                        tok.行, tok.列, self.文件, self.取行(tok.行),
                        "例如：\n汇编\n    nop\nend")
                self.前进()
                return 节点("汇编块", 行=tok.行, 列=tok.列, 源=下.值)

            if 名 in ("定义", "函数"):
                return self.定义语句()

            if 名 == "返回":
                self.前进()
                值 = None
                if self.当前().类型 not in ("NEWLINE", "DEDENT", "EOF", "}"):
                    值 = self.表达式()
                return 节点("返回", 行=tok.行, 列=tok.列, 值=值)

            if 名 in ("跳出", "中断", "停止"):
                self.前进()
                return 节点("跳出", 行=tok.行, 列=tok.列)

            if 名 == "产出":
                self.前进()
                值 = None
                if self.当前().类型 not in ("NEWLINE", "DEDENT", "EOF", "}"):
                    值 = self.表达式()
                return 节点("产出", 行=tok.行, 列=tok.列, 值=值)

            if 名 in ("继续", "跳过", "下一位"):
                self.前进()
                return 节点("继续", 行=tok.行, 列=tok.列)

            if 名 == "协议":
                return self.协议语句()

            if 名 == "扩展":
                return self.扩展语句()

            if 名 == "类":
                return self.类语句()

            if 名 == "结构":
                return self.结构语句()

            if 名 == "枚举":
                return self.枚举语句()

            if 名 == "匹配":
                return self.匹配语句()

            if 名 == "试错":
                return self.试错语句()

            if 名 == "使用":
                return self.使用语句()

            if 名 == "抛出":
                self.前进()
                值 = self.表达式()
                return 节点("抛出", 行=tok.行, 列=tok.列, 值=值)

            if 名 == "重抛":
                self.前进()
                return 节点("重抛", 行=tok.行, 列=tok.列)

            if 名 == "断言":
                self.前进()
                条件 = self.表达式()
                消息 = None
                if self.是("否则") or self.是(","):
                    self.前进()
                    消息 = self.表达式()
                return 节点("断言", 行=tok.行, 列=tok.列, 条件=条件, 消息=消息)

            if 名 == "导出":
                self.前进()
                名字 = []
                while True:
                    名字.append(self.期望类型("ID", "要导出的名字").值)
                    if not self.接受(","):
                        break
                return 节点("导出", 行=tok.行, 列=tok.列, 名字=名字)

            if 名 == "导入":
                self.前进()
                模块 = self.模块名段()
                while self.接受("."):
                    模块 += "." + self.模块名段()
                别名 = None
                if self.接受("作为"):
                    别名 = self.期望类型("ID", "别名").值
                return 节点("导入", 行=tok.行, 列=tok.列, 模块=模块, 别名=别名)

            if 名 == "从":
                self.前进()
                模块 = self.模块名段()
                while self.接受("."):
                    模块 += "." + self.模块名段()
                self.期望("导入", "写成：从 时间 导入 延时")
                名字表 = []
                while True:
                    名2 = self.期望类型("ID", "要导入的名字").值
                    别 = None
                    if self.接受("作为"):
                        别 = self.期望类型("ID", "别名").值
                    名字表.append((名2, 别))
                    if not self.接受(","):
                        break
                return 节点("从导入", 行=tok.行, 列=tok.列, 模块=模块, 名字=名字表)

            if 名 == "构建":
                self.前进()
                缓冲名 = self.期望类型("ID", "缓冲名").值
                体 = self.块()
                return 节点("构建", 行=tok.行, 列=tok.列, 名=缓冲名, 体=体)

            if 名 == "写入":
                self.前进()
                值 = self.表达式()
                return 节点("写入", 行=tok.行, 列=tok.列, 值=值)

            if 名 == "完成":
                self.前进()
                if self.是("("):
                    self.前进()
                    self.期望(")")
                return 节点("完成", 行=tok.行, 列=tok.列)

            if 名 == "延迟":
                self.前进()
                if self.是(":"):
                    体 = self.块()
                else:
                    体 = [self.语句()]
                return 节点("延迟", 行=tok.行, 列=tok.列, 体=体)

            if 名 == "使用":
                self.前进()
                变量 = self.期望类型("ID", "变量名").值
                self.期望("=", "写成：使用 文件 = 打开读取(\"a.txt\")：")
                值 = self.表达式()
                体 = self.块()
                return 节点("使用", 行=tok.行, 列=tok.列, 变量=变量, 值=值, 体=体)

            if 名 in ("常", "常量"):
                return self.常语句()

            if 名 in 待实现关键字:
                raise 未实现错误(
                    f"`{名}`（{待实现关键字[名]}）在 0.1 版本还没实现",
                    tok.行, tok.列, self.文件, self.取行(tok.行),
                    "这是 v0.2 的计划项，规范里有定义，解释器还没做",
                )

        return self.普通语句()

    # ------------------------------------------------------------ 各语句

    def 如果语句(self):
        tok = self.前进()
        分支 = []
        条件 = self.表达式()
        体 = self.块()
        分支.append((条件, 体))
        否则体 = None
        while True:
            self.跳过换行()
            if self.是("再若") or self.是("否则如果"):
                self.前进()
                条件 = self.表达式()
                体 = self.块()
                分支.append((条件, 体))
                continue
            if self.是("否则") or self.是("最后"):
                self.前进()
                否则体 = self.块()
            break
        return 节点("如果", 行=tok.行, 列=tok.列, 分支=分支, 否则=否则体)

    def 遍历语句(self):
        tok = self.前进()
        if self.是("每个"):
            self.前进()
        可迭代 = self.表达式()
        变量 = None
        if self.是("中") or self.是("成员") or self.是("每个"):
            self.前进()
        变量 = self.期望类型("ID", "循环变量名").值
        体 = self.块()
        return 节点("遍历", 行=tok.行, 列=tok.列, 可迭代=可迭代, 变量=变量, 体=体)

    def 定义语句(self):
        tok = self.前进()
        名 = self.期望类型("ID", "函数名").值
        参数 = self.参数表()
        返回类型 = None
        if self.接受("->"):
            返回类型 = self.类型名()
        体 = self.块()
        return 节点("定义", 行=tok.行, 列=tok.列, 名=名, 参数=参数,
                  返回类型=返回类型, 体=体)

    def 常语句(self):
        tok = self.前进()
        名 = self.期望类型("ID", "常量名").值
        类型 = None
        if self.是(":"):
            self.前进()
            类型 = self.类型名()
        self.期望("=", "常量的写法：常 生命：整数 = 150")
        值 = self.表达式()
        return 节点("常量定义", 行=tok.行, 列=tok.列, 名=名, 类型=类型, 值=值)

    def 普通语句(self):
        tok = self.当前()

        # 限制词声明（只在 `构建工程` 文件里认）：
        #   非负 整数32 甲 = 128
        #   值域(0, 255) 整数32 像素 = 0
        #   不可变 整数64 底 = 7
        if tok.类型 in ("ID", "KW") and tok.值 in 限制词集:
            声明节点 = self._限制声明(tok)
            if 声明节点 is not None:
                return 声明节点
            误用 = getattr(self, "_误用限制", None)
            if 误用:
                self._误用限制 = None
                raise 语法错误(
                    "限制词只能写在 `构建工程` 文件里",
                    误用[0], 误用[1], self.文件, self.取行(误用[0]),
                    "在文件第 1 行写 `构建工程`，限制词才有意义；"
                    "普通文件保持极简，不写限制词")

        # 文件级预声明：`预声明 非 py` / `预声明 非 全部`
        if tok.类型 == "KW" and tok.值 == "预声明":
            return self._预声明(tok)

        # 文件级口径：`特殊声明 幼儿`
        if tok.类型 == "KW" and tok.值 == "特殊声明":
            return self._特殊声明(tok)

        # 文件级口径：`构建工程`（目标是编译成原生程序）
        if tok.类型 == "KW" and tok.值 == "构建工程":
            return self._构建工程声明(tok)

        # 内嵌语言段：声明 + `py … end`（`声明` 是这一段的开关）
        # 两种写法等价：`声明` 一行 + 下一行 `py`；或者同一行直接写 `声明 py`
        if tok.类型 == "KW" and tok.值 == "声明":
            self.前进()
            self.跳过换行()
            下 = self.当前()
            if 下.类型 != "PYBLOCK":
                if 下.类型 in ("ID", "KW"):
                    if 下.值 in 内嵌语言:
                        raise 语法错误(
                            f"`{下.值}` 块没写对：`{下.值}` 后面要直接换行写代码",
                            下.行, 下.列, self.文件, self.取行(下.行),
                            f"写法：`声明 {下.值}` 或 `声明` 换行 `{下.值}`，"
                            f"然后写你的代码，最后单独一行 `end`。"
                            f"这一处 `{下.值}` 后面跟的不是代码行，所以没认出来",
                        )
                    支持 = "、".join(f"`{k}`" for k in sorted(内嵌语言))
                    raise 语法错误(
                        f"`{下.值}` 不是能内嵌的语言",
                        下.行, 下.列, self.文件, self.取行(下.行),
                        f"`声明` 只用来开头内嵌语言块，现在支持 {支持}；"
                        "普通变量和函数不用写 `声明`，直接 `甲 = 1`、"
                        "`定义 名（参数）：…` 就行",
                    )
                raise 语法错误(
                    "`声明` 后面要跟一个内嵌语言块",
                    下.行, 下.列, self.文件, self.取行(下.行),
                    "写法：`声明 py`（或 `声明` 换行 `py`），接着写代码，最后一行 `end`",
                )
            self.前进()
            语言 = 下.附加 or "py"
            if self.构建工程 and 语言 == "py":
                raise 语法错误(
                    "`构建工程` 的文件里不能用 `py` 块",
                    tok.行, tok.列, self.文件, self.取行(tok.行),
                    "`构建工程` 是要编译成原生程序的，内嵌 Python 会把整份程序"
                    "拖回解释执行，速度目标就没了。"
                    "要么把这段改写成幼雅，要么去掉第 1 行的 `构建工程`。"
                    "（`声明 c` 是允许的——C 会和你的代码一起编进去）",
                )
            禁 = self.禁止内嵌
            if "全部" in 禁 or 语言 in 禁:
                规矩 = "`预声明 非 全部`" if "全部" in 禁 \
                    else f"`预声明 非 {语言}`"
                raise 语法错误(
                    f"文件开头写了 {规矩}，这里不能再用 `{语言}` 块",
                    下.行, 下.列, self.文件, self.取行(下.行),
                    f"要么把这段 `{语言}` 改写成幼雅，要么把文件头那条 "
                    "`预声明` 删掉 —— 两条不能同时成立",
                )
            if 语言 == "汇编":
                # `汇编` 块：里面原样是机器指令，整段交给 C 后端塞进 __asm__。
                # 0.12.42 之前这里漏了分支，`声明 汇编` 会掉到下面的 py 分支，
                # 拿汇编指令去喂 ast.parse，报「汇编块里的 Python 语法错了」——
                # 而错误提示本身还推荐这个写法。
                return 节点("汇编块", 行=tok.行, 列=tok.列, 源=下.值)

            if 语言 == "c":
                # C 段：桥指令单独解析（导入幼雅 = C 用幼雅的变量，
                # 导出幼雅 = 把 C 的函数/常量交给幼雅），剩下的原文照搬
                干净, 导入表, 导出表 = self._c块指令(下.值, tok)
                return 节点("c块", 行=tok.行, 列=tok.列, 源=干净,
                            语言="c", 原文=下.值, 导入=导入表, 导出=导出表)
            干净, 导入表, 导出表 = 剥内嵌指令(下.值)
            if 语言 == "py":
                try:
                    ast.parse(干净)
                except SyntaxError as e:
                    raise 语法错误(
                        f"`py` 块里的 Python 语法错了：{e.msg}",
                        tok.行 + (e.lineno or 1), 1, self.文件,
                        self.取行(tok.行),
                        f"块内第 {e.lineno} 行：{(e.text or '').strip()}",
                    ) from None
            return 节点("py块", 行=tok.行, 列=tok.列, 源=干净,
                        语言=语言, 导入=导入表, 导出=导出表,
                        原文=下.值)

        # 前置类型声明（只在构建工程里，且排在所有关键字语句之后，
        # 免得 `特殊声明 幼儿` 这种两词一行的声明被它抢走）：`整数(0~18) 甲 = 12`
        # 与 `甲：整数(0~18) = 12` 等价，写起来更顺。
        if self.构建工程 and tok.类型 in ("ID", "KW"):
            前置 = self._前置类型声明(tok)
            if 前置 is not None:
                return 前置
        # 结构变量在任何文件里都写成 `粒子 我`（零值），和构建工程里的口径统一
        # `数组<粒子, 3> 群` 这种以结构为元素的容器同理
        if (tok.类型 in ("ID", "KW")
                and (tok.值 in self.结构名集
                     or tok.值 in ("数组", "池", "列表", "字典", "集合"))):
            前置 = self._前置类型声明(tok)
            if 前置 is not None:
                return 前置

        if tok.类型 == "PYBLOCK" and tok.附加 == "汇编":
            # `汇编` 这个字样已经被词法层当成块头吞掉了，这里直接成节点
            self.前进()
            return 节点("汇编块", 行=tok.行, 列=tok.列, 源=tok.值)

        if tok.类型 == "PYBLOCK":
            # 教学模式放行「裸 py 段」（0.12.57）：孩子写 `py … end` 不必先记
            # `声明` 这个词。教学档以外照旧严格要求——工程文件里 `py` 是一个
            # 承诺，得写明。
            from .教学 import 是教学 as _是教学
            if _是教学():
                语言 = tok.附加 or "py"
                禁 = self.禁止内嵌
                if "全部" in 禁 or 语言 in 禁:
                    raise 语法错误(
                        f"文件开头写了 `预声明 非 {语言}`，这里不能再用 `{语言}` 块",
                        tok.行, tok.列, self.文件, self.取行(tok.行),
                        "要么把这段改写成幼雅，要么把文件头那条 `预声明` 删掉",
                    )
                self.前进()
                干净, 导入表, 导出表 = 剥内嵌指令(tok.值)
                if 语言 == "py":
                    try:
                        ast.parse(干净)
                    except SyntaxError as e:
                        raise 语法错误(
                            f"`py` 块里的 Python 语法错了：{e.msg}",
                            tok.行 + (e.lineno or 1), 1, self.文件,
                            self.取行(tok.行),
                            f"块内第 {e.lineno} 行：{(e.text or '').strip()}",
                        ) from None
                return 节点("py块", 行=tok.行, 列=tok.列, 源=干净,
                            语言=语言, 导入=导入表, 导出=导出表,
                            原文=tok.值)
            raise 语法错误(
                f"`{tok.附加 or 'py'}` 块前面要写 `声明`",
                tok.行, tok.列, self.文件, self.取行(tok.行),
                f"写法两种都行：`声明 {tok.附加 or 'py'}` 写在同一行，"
                f"或者 `声明` 一行、下一行写 `{tok.附加 or 'py'}`，"
                "代码写在下面，最后单独一行 `end`",
            )

        # 解构赋值：甲, 乙 = 元组
        if tok.类型 == "ID" and self.当前(1).值 == ",":
            起点 = self.i
            try:
                目标表 = []
                while True:
                    目标表.append(self.表达式(90))
                    if not self.接受(","):
                        break
                if self.是("="):
                    self.前进()
                    值 = self.表达式()
                    return 节点("解构赋值", 行=tok.行, 列=tok.列,
                               目标=目标表, 值=值)
                self.i = 起点
            except 语法错误:
                self.i = 起点

        # 变量标注声明：甲：整数 = 3 / 队伍：列表<点> = []
        if tok.类型 == "ID" and self.当前(1).值 == ":":
            起点2 = self.i
            try:
                名2 = tok.值
                self.i += 2
                类型2 = self.类型名()
                if self.是("="):
                    self.前进()
                    值2 = self.表达式()
                    return 节点("赋值标注", 行=tok.行, 列=tok.列,
                               名=名2, 类型=类型2, 值=值2)
                self.i = 起点2
            except 语法错误:
                self.i = 起点2

        左 = self.表达式()

        t = self.当前()
        if t.类型 == "OP" and t.值 in 赋值符:
            self.前进()
            右 = self.表达式()
            return 节点("赋值", 行=tok.行, 列=tok.列, 目标=左, 值=右,
                       运算符=t.值)
        if t.类型 == "OP" and t.值 in ("++", "--"):
            self.前进()
            return 节点("自增", 行=tok.行, 列=tok.列, 目标=左,
                       增量=1 if t.值 == "++" else -1)
        return 节点("表达式语句", 行=tok.行, 列=tok.列, 值=左)

    def 类语句(self):
        tok = self.前进()
        名 = self.期望类型("ID", "类名").值
        父类 = None
        符合表 = []
        # 类头两件事可以任意顺序写，也可以都不写：
        #     类 配置 继承 基础
        #     类 配置 符合 可保存，可打印
        #     类 配置 继承 基础 符合 可保存
        for _ in range(2):
            if 父类 is None and self.接受("继承"):
                父类 = self.期望类型("ID", "父类名").值
                continue
            if self.是("符合"):
                符合表.extend(self._符合名单())
                continue
            break
        成员 = self.体循环(
            self.类成员,
            "类的写法：类 名 继承 父类： 或 类 名 符合 协议： 或 类 名 { … }")
        # 类体里的那一行 `符合 可保存` 与类头写法等价，统一收到 符合表，
        # 成员表里不留它 —— 解释器和 C 后端就不用认识这个新种类了
        干净成员 = []
        for m in 成员:
            if m.种类 == "符合声明":
                符合表.extend(m.协议们)
            else:
                干净成员.append(m)
        return 节点("类", 行=tok.行, 列=tok.列, 名=名, 父类=父类,
                    成员=干净成员, 符合表=符合表)

    def _符合名单(self):
        """`符合 可保存，可打印` —— 返回协议名列表。"""
        tok = self.前进()          # 吃掉 `符合`
        名们 = []
        while True:
            self.跳过换行()
            t = self.当前()
            if t.类型 not in ("ID", "KW"):
                self.报错("`符合` 后面要写协议名",
                          提示="写法：`符合 可保存` 或 `符合 可保存，可打印`")
            名们.append(t.值)
            self.前进()
            if self.接受(","):
                continue
            break
        return 名们

    def 结构语句(self):
        """`结构 粒子` + 缩进块，字段写成 `类型 名`（和变量声明同一个顺序）。

        结构是纯数据：没有方法、没有构造、没有继承、没有属性。
        换来的东西是值语义 + 栈上零分配 + 连续内存，游戏和内核都靠它吃饭。
        """
        tok = self.前进()
        名 = self.期望类型("ID", "结构名").值
        self.结构名集.add(名)
        成员 = self.体循环(
            self.结构成员,
            "结构的写法：结构 名： 然后每行写 `类型 字段名`", 可省冒号=True)
        return 节点("结构", 行=tok.行, 列=tok.列, 名=名, 成员=成员)

    def 结构成员(self):
        tok = self.当前()
        if self.是("定义") or self.是("构造") or self.是("属性"):
            self.报错(
                "结构是纯数据，不能带方法/构造/属性；"
                "要行为就把它写成 `类`，结构只负责「内存长得整齐」")
        if self.是("私有") or self.是("静态") or self.是("继承"):
            self.报错("结构没有私有/静态/继承，所有字段都是公开的")
        类型 = self.类型名()
        名 = self.期望类型("ID", "字段名").值
        默认 = None
        if self.是("="):
            self.前进()
            默认 = self.表达式()
        return 节点("结构字段", 行=tok.行, 列=tok.列,
                    名=名, 类型=类型, 值=默认)

    def 类成员(self):
        tok = self.当前()
        修饰 = set()
        while True:
            if self.是("私有"):
                修饰.add("私有"); self.前进(); continue
            if self.是("只读"):
                修饰.add("只读"); self.前进(); continue
            if self.是("静态"):
                修饰.add("静态"); self.前进(); continue
            if self.是("重写"):
                修饰.add("重写"); self.前进(); continue
            if self.是("纯"):
                修饰.add("纯"); self.前进(); continue
            break

        tok = self.当前()
        if self.是("符合"):
            # 类体里单独一行 `符合 可保存，可打印`，和写在类头上完全等价
            协议们 = self._符合名单()
            return 节点("符合声明", 行=tok.行, 列=tok.列, 协议们=协议们)

        if self.是("构造"):
            self.前进()
            参数 = self.参数表()
            体 = self.块()
            return 节点("方法", 行=tok.行, 列=tok.列, 名="构造", 参数=参数,
                        返回类型=None, 体=体, 修饰=修饰, 是构造=True)

        if self.是("定义"):
            self.前进()
            if self.当前().类型 == "KW" and self.当前().值 in ("每个", "迭代"):
                名 = self.当前().值
                self.前进()
            else:
                名 = self.期望类型("ID", "方法名").值
            参数 = self.参数表()
            返回类型 = None
            if self.接受("->"):
                返回类型 = self.类型名()
            体 = self.块()
            return 节点("方法", 行=tok.行, 列=tok.列, 名=名, 参数=参数,
                        返回类型=返回类型, 体=体, 修饰=修饰, 是构造=False)

        if self.是("属性"):
            self.前进()
            名 = self.期望类型("ID", "属性名").值
            类型 = None
            if self.是(":") and self.当前(1).类型 in ("ID", "KW") \
                    and self.当前(2).值 == ":":
                self.前进()
                类型 = self.类型名()
            方式 = self.开体("属性的写法：属性 名：类型： 或 属性 名 { … }")
            取体 = None
            设体 = None
            设参 = None
            while self.体续(方式):
                if self.是("取"):
                    self.前进()
                    取体 = self.块()
                elif self.是("设"):
                    self.前进()
                    self.期望("(", "设 后面要写参数，例如 设(值)：")
                    if not self.是(")"):
                        设参 = self.期望类型("ID", "参数名").值
                    self.期望(")")
                    设体 = self.块()
                else:
                    self.报错("属性体里只能写 `取：` 或 `设(值)：`")
            return 节点("属性", 行=tok.行, 列=tok.列, 名=名, 类型=类型,
                        取=取体, 设=设体, 设参=设参, 修饰=修饰)

        if self.是("常") or self.是("常量"):
            self.前进()
            名 = self.期望类型("ID", "常量名").值
            类型 = None
            if self.是(":"):
                self.前进()
                类型 = self.类型名()
            self.期望("=")
            值 = self.表达式()
            return 节点("字段", 行=tok.行, 列=tok.列, 名=名, 类型=类型,
                        默认=值, 修饰=修饰 | {"只读"})

        # 普通字段
        名 = self.期望类型("ID", "字段名").值
        类型 = None
        默认 = None
        if self.是(":"):
            self.前进()
            类型 = self.类型名()
        if self.是("="):
            self.前进()
            默认 = self.表达式()
        return 节点("字段", 行=tok.行, 列=tok.列, 名=名, 类型=类型,
                    默认=默认, 修饰=修饰)

    # -------------------------------------------------- c 段里的桥指令

    def _c块指令(self, 原文, tok):
        """`声明 c` 段里的桥指令，行首写，不占 C 的缩进。

        - `导入幼雅 a, b` / `导入幼雅 全局`：C 里直接读写幼雅的全局变量
        - `导出幼雅 名（参数）-> 返回`：C 函数交给幼雅调用（参数类型自己写）
        - `导出幼雅 名：类型`：C 的常量/变量交给幼雅（类型自己写）

        指令行本身在 C 里换成注释，行号不错位。类型手写最准；没写的，
        这里会从 C 源码里尽量认出来（认不出就跳过，不瞎猜）。
        """
        导入 = None
        导出 = []
        留 = []
        for 行文 in 原文.split("\n"):
            m = 桥指令.match(行文)
            if not m:
                留.append(行文)
                continue
            种, 参 = m.group(1), m.group(2)
            # 行尾注释不算名字：`导入幼雅 生命, 名字   # 一个个点名`
            参 = re.split(r"\s*(?:#|//)", 参, 1)[0].strip()
            if 种 == "导入幼雅":
                导入 = _合名单(导入, _拆名单(参))
            else:
                导出.append(self._解析导出(参, tok))
            留.append("/* 幼雅：" + 行文.strip() + " */")
        干净 = "\n".join(留)
        导出 = 导出 + self._c自动导出(干净, {项.名 for 项 in 导出}, tok)
        return 干净, 导入, 导出

    # -------------------------------------------------- c 段里自动认名字

    def _c自动导出(self, 源, 已有, tok):
        """把 C 段里定义的函数/全局变量自动登记给幼雅（0.9.4）。

        这就是「c 被承认」：写了 `long 平方(long x) { … }`，幼雅里就能直接
        `平方(7)`，不用再补一句 `导出幼雅`。显式写了的以显式为准。

        只认**能从 C 类型翻成幼雅类型**的：整数/小数/布尔/文本/任意。
        指针指向别的类型、结构体、不认识的自定义类型一律跳过（幼雅不瞎猜）。
        """
        出 = []
        深度 = 0
        别认 = 已有 | {"main"}      # main 是 C 的入口，后端另有安排，不当幼雅函数
        for 行文 in self._去C注释(源).split("\n"):
            算 = 行文.strip()
            if not 算:
                continue
            函数 = _认C函数(算) if 深度 == 0 else None
            if 函数:
                返回, 名, 参数 = 函数
                if 名 not in 别认 and 名 not in 关键字表:
                    出.append(节点("c导出", 行=tok.行, 列=tok.列, 名=名, 函数=True,
                                 C名=名, 参数=参数, 返回类型=返回, 自动=True))
            变量 = _认C变量(算) if 深度 == 0 else None
            if 变量:
                型, 名 = 变量
                if 名 not in 别认 and 名 not in 关键字表:
                    出.append(节点("c导出", 行=tok.行, 列=tok.列, 名=名, 函数=False,
                                 C名=名, 类型=型, 参数=[], 返回类型=None, 自动=True))
            宏 = 宏定义.match(算)
            if 宏 and 深度 == 0:
                名, 值 = 宏.group(1), 宏.group(2).strip()
                型 = "小数" if re.match(r"^-?\d*\.\d+$", 值) else (
                    "整数" if re.match(r"^-?\d+$", 值) else None)
                if 型 and 名 not in 别认 and 名 not in 关键字表:
                    出.append(节点("c导出", 行=tok.行, 列=tok.列, 名=名, 函数=False,
                                 C名=名, 类型=型, 参数=[], 返回类型=None, 自动=True))
            深度 += 行文.count("{") - 行文.count("}")
            深度 = max(0, 深度)
        return 出

    @staticmethod
    def _去C注释(源):
        """去掉 // 和 /* */，字符串里的原样保留（够用就好，不当 C 编译器）。"""
        出 = []
        i = 0
        n = len(源)
        while i < n:
            c = 源[i]
            if c == '"' or c == "'":
                引 = c
                出.append(c)
                i += 1
                while i < n:
                    出.append(源[i])
                    if 源[i] == "\\" and i + 1 < n:
                        出.append(源[i + 1])
                        i += 2
                        continue
                    if 源[i] == 引:
                        i += 1
                        break
                    i += 1
                continue
            if 源.startswith("//", i):
                while i < n and 源[i] != "\n":
                    i += 1
                continue
            if 源.startswith("/*", i):
                j = 源.find("*/", i + 2)
                i = n if j < 0 else j + 2
                出.append("\n")
                continue
            出.append(c)
            i += 1
        return "".join(出)

    def _解析导出(self, 参, tok):
        """把一行 `导出幼雅 …` 变成 c导出 节点（函数或常量）。"""
        C名 = None
        m = re.search(r'\s*来自\s*["“]([^"”]+)["”]\s*$', 参)
        if m:
            C名 = m.group(1)
            参 = 参[:m.start()].rstrip()
        if not 参:
            self._c报错(tok, "`导出幼雅` 后面要写名字",
                        "函数：`导出幼雅 加法（甲：整数，乙：整数）-> 整数`；"
                        "常量：`导出幼雅 上限：整数`")
        if "（" in 参 or "(" in 参:
            源 = f"定义 {参}：\n    返回 0\n"
            try:
                树, _ = 解析(源, self.文件)
                定义 = 树.语句[0]
            except Exception:
                self._c报错(tok, f"`导出幼雅` 的函数签名看不懂：{参}",
                            "照幼雅的定义写：`导出幼雅 加法（甲：整数，乙：整数）-> 整数`")
            return 节点("c导出", 行=tok.行, 列=tok.列, 名=定义.名, 函数=True,
                        C名=C名 or 定义.名, 参数=定义.参数, 返回类型=定义.返回类型)
        try:
            树, _ = 解析(f"{参} = 0\n", self.文件)
            赋值 = 树.语句[0]
            名 = 赋值.名
            型 = 赋值.类型
        except Exception:
            self._c报错(tok, f"`导出幼雅` 的常量写法看不懂：{参}",
                        "写 `导出幼雅 上限：整数`（冒号后面是类型）")
        return 节点("c导出", 行=tok.行, 列=tok.列, 名=名, 函数=False,
                    C名=C名 or 名, 类型=型, 参数=[], 返回类型=None)

    def _c报错(self, tok, 消息, 提示=""):
        raise 语法错误(消息, tok.行, tok.列, self.文件, self.取行(tok.行), 提示)

    def 协议语句(self):
        """`协议 可关闭：` 后面一行一个 `定义 名（参数）-> 返回类型`，不写体。

        协议是「结构性」的：任何类只要方法对得上，就自动符合它，
        不需要显式声明 `符合`。这样加协议不会动到已有的类。
        """
        tok = self.前进()
        名 = self.期望类型("ID", "协议名").值
        提示 = "协议的写法：协议 名： 然后每行一个 定义 签名，也可以写成 协议 名 { … }"
        方式 = self.开体(提示)
        成员 = []
        while True:
            if 方式 == "花":
                self.跳空()
                if self.是("}"):
                    self.前进()
                    break
                if self.当前().类型 == "EOF":
                    self.报错("`{` 没有等到配对的 `}`")
            else:
                self.跳过换行()
                if self.当前().类型 in ("DEDENT", "EOF"):
                    if self.当前().类型 == "DEDENT":
                        self.前进()
                    break
            t = self.当前()
            if not self.是("定义"):
                self.报错("协议里只能写 `定义 名（参数）-> 返回类型`",
                          提示="协议只描述「有什么方法」，不写实现；实现写在类里")
            self.前进()
            方法名 = self.期望类型("ID", "方法名").值
            参数 = self.参数表()
            返回类型 = None
            if self.接受("->"):
                返回类型 = self.类型名()
            成员.append(节点("协议方法", 行=t.行, 列=t.列, 名=方法名,
                             参数=参数, 返回类型=返回类型))
        return 节点("协议", 行=tok.行, 列=tok.列, 名=名, 成员=成员)

    def 扩展语句(self):
        """`扩展 类名：` 后面写方法，解析完就并进那个类的成员表。

        纯语法糖：类型检查、解释器、C 后端看到的还是原来那个类，
        所以三个引擎不需要为它加任何新逻辑。
        """
        tok = self.前进()
        名 = self.期望类型("ID", "要扩展的类名").值
        成员 = self.体循环(
            self.类成员, "扩展的写法：扩展 类名： 然后写方法（也可以 扩展 类名 { … }）")
        return 节点("扩展", 行=tok.行, 列=tok.列, 名=名, 成员=成员)

    def 枚举语句(self):
        tok = self.前进()
        名 = self.期望类型("ID", "枚举名").值
        方式 = self.开体("枚举的写法：枚举 名： 然后每个成员一行，或者 枚举 名 { … }")
        成员 = []
        while self.体续(方式):
            t = self.期望类型("ID", "枚举成员名")
            字段 = []
            if self.是("("):
                self.前进()
                self.跳过换行()
                while not self.是(")"):
                    字段名 = self.期望类型("ID", "载荷字段名").值
                    字段类型 = None
                    if self.是(":"):
                        self.前进()
                        字段类型 = self.类型名()
                    字段.append((字段名, 字段类型))
                    self.跳过换行()
                    if not self.接受(","):
                        break
                    self.跳过换行()
                self.期望(")")
            成员.append(节点("枚举成员", 行=t.行, 列=t.列,
                             名=t.值, 字段=字段))
        if not 成员:
            self.报错(f"枚举 `{名}` 里一个成员都没有", tok,
                      "至少要写一个成员名")
        return 节点("枚举", 行=tok.行, 列=tok.列, 名=名, 成员=成员)

    def 匹配语句(self):
        tok = self.前进()
        目标 = self.表达式()
        方式 = self.开体("匹配的写法：匹配 值： 然后每个 情形 …： 也可以 匹配 值 { 情形 …：… }")
        分支 = []
        否则体 = None
        while self.体续(方式):
            if self.是("情形"):
                self.前进()
                模式 = self._模式()
                体 = self.块()
                分支.append((模式, 体))
                continue
            if self.是("否则") or self.是("最后"):
                self.前进()
                否则体 = self.块()
                continue
            self.报错("匹配体里只能写 `情形 …：` 或 `否则：`")
        if not 分支 and 否则体 is None:
            self.报错("匹配里一个分支都没有", tok)
        return 节点("匹配", 行=tok.行, 列=tok.列, 目标=目标,
                    分支=分支, 否则=否则体)

    def _模式(self):
        t = self.当前()
        if t.类型 in ("NUM", "STR"):
            self.前进()
            return 节点("字面模式", 行=t.行, 列=t.列,
                        值=节点("常量", 行=t.行, 列=t.列, 值=t.值),
                        原文=self._简写(t.值))
        if t.类型 == "KW" and t.值 in ("真", "假", "空"):
            self.前进()
            值 = {"真": True, "假": False, "空": None}[t.值]
            return 节点("字面模式", 行=t.行, 列=t.列,
                        值=节点("常量", 行=t.行, 列=t.列, 值=值),
                        原文=t.值)
        名 = self.期望类型("ID", "模式：枚举.成员 或 常量名").值
        if self.是("."):
            self.前进()
            成员 = self._成员名()
            绑定 = []
            if self.是("("):
                self.前进()
                self.跳过换行()
                while not self.是(")"):
                    绑定.append(self.期望类型("ID", "绑定名").值)
                    self.跳过换行()
                    if not self.接受(","):
                        break
                    self.跳过换行()
                self.期望(")")
            return 节点("枚举模式", 行=t.行, 列=t.列,
                        枚举=名, 成员=成员, 绑定=绑定)
        return 节点("字面模式", 行=t.行, 列=t.列,
                    值=节点("标识符", 行=t.行, 列=t.列, 名=名),
                    原文=名)

    @staticmethod
    def _简写(值):
        if isinstance(值, str):
            return "“" + 值 + "”"
        return str(值)

    def 使用语句(self):
        """`使用 名 = 表达式：` —— 块一结束就调 `名.关闭()`。

        没有引入新语义：直接降成
            名 = 表达式
            试错：
                <块>
            最终：
                名.关闭()

        所以「正常结束 / 跳出 / 继续 / 返回 / 抛错」都会走到关闭；
        对象没有 `关闭()` 时，类型检查会当场报「没有这个成员」。
        """
        tok = self.前进()
        名 = self.期望类型("ID", "`使用` 后面要写一个名字：使用 文件 = 打开(路径)：")
        self.期望("=", "`使用` 要写成 `使用 名字 = 表达式：`")
        值 = self.表达式()
        体 = self.块()

        def 用(名tok_):
            return 节点("标识符", 行=名tok_.行, 列=名tok_.列, 名=名tok_.值)

        赋值 = 节点("赋值", 行=tok.行, 列=tok.列,
                    目标=用(名), 值=值, 运算符="=", 声明=False)
        关闭 = 节点("调用", 行=tok.行, 列=tok.列,
                    目标=节点("取成员", 行=tok.行, 列=tok.列,
                              对象=用(名), 名="关闭"),
                    参数=[], 标签={})
        收尾 = 节点("表达式语句", 行=tok.行, 列=tok.列, 值=关闭)
        尝试 = 节点("试错", 行=tok.行, 列=tok.列,
                    体=体, 处理=[], 最终=[收尾])
        return 节点("串", 行=tok.行, 列=tok.列, 语句=[赋值, 尝试])

    def 试错语句(self):
        tok = self.前进()
        体 = self.块()
        处理 = []
        最终体 = None
        while True:
            self.跳过换行()
            if self.是("错误返回"):
                self.前进()
                类型名 = None
                变量名 = None
                if self.当前().类型 == "ID":
                    类型名 = self.前进().值
                    if self.当前().类型 == "ID":
                        变量名 = self.前进().值
                体2 = self.块()
                处理.append((类型名, 变量名, 体2))
                continue
            if self.是("最终") or self.是("最后"):
                self.前进()
                最终体 = self.块()
            break
        return 节点("试错", 行=tok.行, 列=tok.列, 体=体, 处理=处理, 最终=最终体)

    def 开体(self, 提示="这里要用 `：` 开一个缩进块，或者用 `{ }` 包起来",
             可省冒号=False):
        """吃掉块头，返回 "缩进" 或 "花"。

        两种写法等价：
            如果 条件：            如果 (条件) {
                语句                  语句;
                                    }
        冒号后直接跟 `{` 也认（`如果 条件：{`）。
        """
        if self.是(":"):
            self.前进()
            if self.是("{"):
                self.前进()
                return "花"
            self.跳过换行()
            self.期望类型("INDENT", "缩进的语句块（4 个空格）")
            return "缩进"
        if self.是("{"):
            self.前进()
            return "花"
        # 结构和字段表习惯「名字写完直接换行」，冒号可省
        if 可省冒号 and self.当前().类型 == "NEWLINE":
            self.跳过换行()
            self.期望类型("INDENT", "缩进的语句块（4 个空格）")
            return "缩进"
        self.报错(提示, 提示="块头写完后用全角冒号 `：`，下一行往里缩进 4 个空格；"
                              "也可以把整块用 `{ }` 包起来（`如果 条件 { … }`）。")

    def 跳空(self):
        """花括号块里换行不算内容，跳过去（`;` 也是换行）。"""
        while self.当前().类型 in ("NEWLINE", "INDENT", "DEDENT"):
            self.前进()

    def 体续(self, 方式):
        """块里还有下一项吗：有就 True（已跳过空白），到头就 False。"""
        if 方式 == "花":
            self.跳空()
            if self.是("}"):
                self.前进()
                return False
            if self.当前().类型 == "EOF":
                self.报错("`{` 没有等到配对的 `}`", self.当前(),
                          "花括号要成对，别漏了收尾的 `}`")
            return True
        self.跳过换行()
        if self.当前().类型 == "DEDENT":
            self.前进()
            return False
        if self.当前().类型 == "EOF":
            return False
        return True

    def 体循环(self, 项, 提示="这里要用 `：` 开一个缩进块，或者用 `{ }` 包起来",
               可省冒号=False):
        """通用的块：逐项解析，缩进体看到 DEDENT 收，花体看到 `}` 收。"""
        方式 = self.开体(提示, 可省冒号=可省冒号)
        出 = []
        while self.体续(方式):
            出.append(项())
        return 出

    def 块(self):
        return self.体循环(self.语句)

    # ------------------------------------------------------------ 类型

    def 类型名(self):
        t = self.当前()
        if t.类型 not in ("ID", "KW"):
            self.报错("这里应该是一个类型名")
        self.前进()
        名 = t.值
        # 模块里的类型可以写全：`几何.形状` —— 合并后就是 `几何_形状`
        while self.是("."):
            self.前进()
            名 += "_" + self.期望类型("ID", "类型名").值
        # 函数类型：`函数(整数，整数)->整数`（0.12.41 起可写；以前写了会被当值域）
        if 名 == "函数" and self.是("("):
            self.前进()
            参们 = []
            if not self.是(")"):
                while True:
                    参们.append(self.类型名())
                    if not self.接受(",") and not self.接受("，"):
                        break
            self.期望(")")
            if not self.接受("->"):
                self.报错("函数类型要写成 `函数(整数)->整数`，别忘了 `->`")
            返 = self.类型名()
            return f"函数({'，'.join(参们)})->{返}"
        # 值域后缀：`整数(0~18)` —— 元素/变量的取值区间，C 里据此选最窄的存储宽度
        if self.是("("):
            self.前进()
            下 = self.期望类型("NUM", "值域下界")
            if not (self.接受("~") or self.接受("到") or self.接受(",")):
                self.报错("值域写成 `(下~上)`，例如 `整数(0~18)`")
            上 = self.期望类型("NUM", "值域上界")
            self.期望(")")
            名 = f"{名}({下.值}~{上.值})"
        if self.是("<") or self.是("〈"):
            闭合 = ">" if self.是("<") else "〉"
            self.前进()
            参数 = []
            while not self.是(闭合):
                if self.当前().类型 == "NUM":       # 数组长度这种常量参数
                    参数.append(self.前进().值)
                else:
                    参数.append(self.类型名())
                if not self.接受(","):
                    break
            if 闭合 == ">":
                self.期望右尖()
            else:
                self.期望(闭合)
            名 = f"{名}<{'，'.join(str(x) for x in 参数)}>"
        if self.是("或"):
            self.前进()
            右 = self.类型名()
            名 = f"{名} 或 {右}"
        return 名

    def 参数表(self):
        self.期望("(", "参数要用括号包起来")
        参数 = []
        self.跳过换行()
        if self.是(")"):
            self.前进()
            return 参数
        while True:
            self.跳过换行()
            t = self.期望类型("ID", "参数名")
            类型 = None
            默认 = None
            if self.是(":"):
                self.前进()
                类型 = self.类型名()
            if self.是("="):
                self.前进()
                默认 = self.表达式()
            参数.append({"名": t.值, "类型": 类型, "默认": 默认,
                         "行": t.行, "列": t.列})
            self.跳过换行()
            if self.接受(","):
                self.跳过换行()
                if self.是(")"):
                    break
                continue
            break
        self.跳过换行()
        self.期望(")")
        return 参数

    # ------------------------------------------------------------ 表达式

    def 表达式(self, 最小=0):
        左 = self.一元表达式()
        while True:
            t = self.当前()
            if t.类型 not in ("OP", "KW"):
                break
            op = t.值
            if op in ("属于", "是"):
                优先 = 40
            elif op in 二元优先:
                优先 = 二元优先[op]
            else:
                break
            if 优先 < 最小:
                break
            self.前进()
            if op == "**":
                右 = self.表达式(优先)
            else:
                右 = self.表达式(优先 + 1)
            左 = 节点("二元", 行=t.行, 列=t.列, op=op, 左=左, 右=右)
        return 左

    def 一元表达式(self):
        t = self.当前()
        if t.类型 in ("OP", "KW") and t.值 in ("-", "+", "非", "!", "~"):
            self.前进()
            操作数 = self.一元表达式()
            return 节点("一元", 行=t.行, 列=t.列, op=t.值, 操作数=操作数)
        return self.后缀表达式()

    def 后缀表达式(self):
        节点_ = self.主表达式()
        while True:
            t = self.当前()
            if t.是("."):
                self.前进()
                名 = self._成员名()
                节点_ = 节点("取成员", 行=t.行, 列=t.列, 对象=节点_, 名=名)
                continue
            if t.是("?."):
                self.前进()
                名 = self._成员名()
                节点_ = 节点("空成员", 行=t.行, 列=t.列, 对象=节点_, 名=名)
                continue
            if t.是("["):
                self.前进()
                节点_ = self.索引或切片(节点_, t)
                continue
            if t.是("【"):
                # 全角方括号也能当下标用：表【"键"】
                self.前进()
                节点_ = self.索引或切片(节点_, t, "】")
                continue
            if t.是("("):
                self.前进()
                节点_ = self.调用(节点_, t)
                continue
            if t.是("!") and t.类型 == "OP":
                self.前进()
                节点_ = 节点("非空", 行=t.行, 列=t.列, 值=节点_)
                continue
            break
        return 节点_

    def _成员名(self):
        t = self.当前()
        if t.类型 not in ("ID", "KW"):
            self.报错(f"这里应该是一个成员名，但遇到了 `{t.值}`")
        self.前进()
        return t.值

    def 索引或切片(self, 对象, tok, 闭="]"):
        起 = None
        止 = None
        步 = None
        有冒号 = False
        if not self.是(":"):
            起 = self.表达式()
        if self.是(闭):
            self.前进()
            return 节点("取索引", 行=tok.行, 列=tok.列, 对象=对象, 索引=起)
        self.期望(":", "切片写法：列表[起：止：步]")
        有冒号 = True
        if not self.是(闭) and not (self.是(":") and self.当前().值 == ":"):
            if not self.是(":"):
                止 = self.表达式()
        if self.是(":"):
            # 可能第二个冒号（步长）
            if self.当前().值 == ":":
                self.前进()
                步 = self.表达式()
        self.期望(闭, f"切片的收尾应该是 `{闭}`")
        return 节点("切片", 行=tok.行, 列=tok.列, 对象=对象,
                    起=起, 止=止, 步=步)

    def 调用(self, 目标, tok):
        位置参数 = []
        标签参数 = {}
        self.跳过换行()
        if not self.是(")"):
            while True:
                self.跳过换行()
                # 命名参数 名=值
                if self.当前().类型 == "ID" and self.当前(1).值 == "=":
                    名 = self.前进().值
                    self.前进()
                    self.跳过换行()
                    标签参数[名] = self.表达式()
                else:
                    位置参数.append(self.表达式())
                self.跳过换行()
                if self.接受(","):
                    self.跳过换行()
                    if self.是(")"):
                        break
                    continue
                break
        self.跳过换行()
        self.期望(")")
        return 节点("调用", 行=tok.行, 列=tok.列, 目标=目标,
                    参数=位置参数, 标签=标签参数)

    def 主表达式(self):
        t = self.当前()

        if t.类型 == "NUM":
            self.前进()
            return 节点("常量", 行=t.行, 列=t.列, 值=t.值)

        if t.类型 == "STR":
            self.前进()
            return self.文本节点(t)

        if t.类型 == "ID":
            self.前进()
            if t.值 in 标签函数集 and self.是(":"):
                self.前进()
                值 = self.表达式()
                return 节点("调用", 行=t.行, 列=t.列,
                            目标=节点("标识符", 行=t.行, 列=t.列, 名=t.值),
                            参数=[], 标签={"提示": 值})
            return 节点("标识符", 行=t.行, 列=t.列, 名=t.值)

        if t.类型 == "KW":
            名 = t.值
            if 名 in ("真", "假"):
                self.前进()
                return 节点("常量", 行=t.行, 列=t.列, 值=(名 == "真"))
            if 名 == "空":
                self.前进()
                return 节点("常量", 行=t.行, 列=t.列, 值=None)
            if 名 == "自身":
                self.前进()
                return 节点("标识符", 行=t.行, 列=t.列, 名="自身")
            if 名 == "父类":
                self.前进()
                return 节点("标识符", 行=t.行, 列=t.列, 名="父类")
            if 名 == "新":
                self.前进()
                # 类名位置同样放宽关键字：`新 结构.栈()` 里的 `结构` 是模块名
                类名 = self.名字段("类名")
                类节点 = 节点("标识符", 行=t.行, 列=t.列, 名=类名)
                # 允许 `新 模块.类(...)`：点号一路走到底，最后再套 `构造`
                while self.是("."):
                    点 = self.前进()
                    成员 = self.名字段("类名")
                    类节点 = 节点("取成员", 行=点.行, 列=点.列,
                                  对象=类节点, 名=成员)
                if self.是("("):
                    self.前进()
                    return self.调用(节点("取成员", 行=t.行, 列=t.列,
                                         对象=类节点, 名="构造"),
                                      t)
                return 节点("调用", 行=t.行, 列=t.列,
                            目标=节点("取成员", 行=t.行, 列=t.列,
                                     对象=类节点, 名="构造"),
                            参数=[], 标签={})
            if 名 == "如果":
                self.前进()
                条件 = self.表达式()
                self.期望("则", "条件表达式的写法：如果 条件 则 甲 否则 乙")
                真值 = self.表达式()
                self.期望("否则", "条件表达式必须有 否则 分支")
                假值 = self.表达式()
                return 节点("条件表达式", 行=t.行, 列=t.列,
                            条件=条件, 真=真值, 假=假值)
            if 名 == "函数":
                self.前进()
                参数 = self.参数表()
                self.期望(":", "匿名函数的写法：函数(甲，乙)：甲 + 乙")
                体 = self.表达式()
                return 节点("匿名函数", 行=t.行, 列=t.列, 参数=参数, 体=体)
            if 名 in 待实现关键字:
                raise 未实现错误(
                    f"`{名}`（{待实现关键字[名]}）在 0.1 版本还没实现",
                    t.行, t.列, self.文件, self.取行(t.行),
                )

        if t.类型 == "OP":
            if t.值 == "(":
                self.前进()
                self.跳过换行()
                if self.是(")"):
                    self.前进()
                    return 节点("元组", 行=t.行, 列=t.列, 元素=[])
                首个 = self.表达式()
                self.跳过换行()
                if self.是(","):
                    元素 = [首个]
                    while self.接受(","):
                        self.跳过换行()
                        if self.是(")"):
                            break
                        元素.append(self.表达式())
                        self.跳过换行()
                    self.跳过换行()
                    self.期望(")")
                    return 节点("元组", 行=t.行, 列=t.列, 元素=元素)
                self.跳过换行()
                self.期望(")")
                return 首个
            if t.值 == "[":
                self.前进()
                元素 = []
                self.跳过换行()
                while not self.是("]"):
                    元素.append(self.表达式())
                    self.跳过换行()
                    if not self.接受(","):
                        break
                    self.跳过换行()
                self.跳过换行()
                self.期望("]")
                return 节点("列表", 行=t.行, 列=t.列, 元素=元素)
            if t.值 == "【":
                self.前进()
                对 = []
                self.跳过换行()
                while not self.是("】"):
                    键 = self.表达式()
                    self.期望(":", "字典的写法：【键：值】")
                    值 = self.表达式()
                    对.append((键, 值))
                    self.跳过换行()
                    if not self.接受(","):
                        break
                    self.跳过换行()
                self.跳过换行()
                self.期望("】")
                return 节点("字典", 行=t.行, 列=t.列, 对=对)
            if t.值 == "〈":
                self.前进()
                元素 = []
                self.跳过换行()
                while not self.是("〉"):
                    元素.append(self.表达式())
                    self.跳过换行()
                    if not self.接受(","):
                        break
                    self.跳过换行()
                self.跳过换行()
                self.期望("〉")
                return 节点("元组", 行=t.行, 列=t.列, 元素=元素)

        self.报错(f"这里应该是一个表达式，但遇到了 `{t.值}`", t,
                  "这里要放一个「值」：数字、文本、变量名、`(...)`，或者一次函数调用。"
                  "运算符后面缺东西、多写了一个逗号，都会落到这儿。")

    # ------------------------------------------------------------ 文本插值

    def 文本节点(self, tok):
        原文 = tok.值
        if "{" not in 原文 and 左花占位 not in 原文:
            return 节点("常量", 行=tok.行, 列=tok.列, 值=原文)

        片段 = []
        缓冲 = []
        i = 0
        n = len(原文)
        while i < n:
            c = 原文[i]
            if c == "{":
                j = self._找右花(原文, i)
                if j < 0:
                    self.报错("字符串插值缺少右花括号 `}`", tok,
                              "用全角 ｛｝ 可以表示字面上的花括号")
                if 缓冲:
                    片段.append(("字面", "".join(缓冲)))
                    缓冲 = []
                内部 = 原文[i + 1:j]
                表达式文, 格式 = self._拆格式(内部)
                if not 表达式文.strip():
                    self.报错("插值里是空的，`{}` 里要有表达式", tok)
                子节点 = self._子表达式(表达式文, tok)
                子节点 = self._偏移位置(子节点, tok.行, tok.列 + i + 1)
                片段.append(("表达式", 子节点, 格式))
                i = j + 1
                continue
            if c == "}":
                self.报错("字符串里有多余的 `}`", tok,
                          "要表示字面上的花括号请用全角 ｛ ｝")
            缓冲.append(c)
            i += 1
        if 缓冲:
            片段.append(("字面", "".join(缓冲)))

        还原 = []
        for 片 in 片段:
            if 片[0] == "字面":
                还原.append(("字面", 片[1].replace(左花占位, "{").replace(右花占位, "}")))
            else:
                还原.append(片)
        if all(p[0] == "字面" for p in 还原):
            return 节点("常量", 行=tok.行, 列=tok.列,
                        值="".join(p[1] for p in 还原))
        return 节点("文本", 行=tok.行, 列=tok.列, 片段=还原)

    def _偏移位置(self, 节点_, 行基, 列基):
        """把插值子表达式的位置映射回源文件的真实行列。"""
        def 走(x):
            if isinstance(x, 节点):
                原行 = getattr(x, "行", 0)
                x.行 = 行基 + 原行 - 1
                if 原行 <= 1:
                    x.列 = 列基 + getattr(x, "列", 1) - 1
                for v in x.__dict__.values():
                    走(v)
            elif isinstance(x, (list, tuple)):
                for v in x:
                    走(v)
        走(节点_)
        return 节点_

    def _找右花(self, 文本, 起):
        深 = 0
        引号 = None
        i = 起
        while i < len(文本):
            c = 文本[i]
            if 引号:
                if c == 引号:
                    引号 = None
            elif c in "\"'“”‘’":
                引号 = c
            elif c in "([【〈":
                深 += 1
            elif c in ")]】〉":
                深 -= 1
            elif c == "}" and 深 <= 0:
                return i
            i += 1
        return -1

    def _拆格式(self, 内部):
        深 = 0
        引号 = None
        for i, c in enumerate(内部):
            if 引号:
                if c == 引号:
                    引号 = None
                continue
            if c in "\"'“”‘’":
                引号 = c
            elif c in "([【〈":
                深 += 1
            elif c in ")]】〉":
                深 -= 1
            elif c in ":：" and 深 == 0:
                return 内部[:i], 内部[i + 1:].strip()
        return 内部, None

    def _子表达式(self, 源码, tok):
        器 = 词法器(源码, self.文件)
        try:
            词列表 = 器.分词()
        except Exception as e:
            raise 语法错误(
                f"插值里的表达式无法解析：{e}",
                tok.行, tok.列, self.文件, self.取行(tok.行),
            )
        子 = 语法分析器(词列表, self.文件, 器)
        子.跳过换行()
        if 子.当前().类型 == "EOF":
            raise 语法错误("插值里的表达式是空的",
                           tok.行, tok.列, self.文件, self.取行(tok.行))
        结果 = 子.表达式()
        子.跳过换行()
        if 子.当前().类型 != "EOF":
            raise 语法错误(
                f"插值里的表达式后面还有多余内容：`{子.当前().值}`",
                tok.行, tok.列, self.文件, self.取行(tok.行),
                "插值只能放一个表达式；复杂的请先算好存到变量里",
            )
        return 结果


def 解析(源码, 文件=""):
    # 每解析一个文件都把「教学口径」归零，由这个文件自己的
    # `特殊声明 幼儿 / 少年 / 青年` 决定开哪一档 —— 免得跑到第二个文件还在用上一个的口径。
    from .错误 import 设置教学模式, 教学档位
    设置教学模式("")
    # 先扫一眼开头几行：分词阶段就会报的错（比如引号没关上）那时还没解析到
    # `特殊声明`，只能靠这个预扫，才能让「第一课」从一开始就是对的口径。
    for 行 in 源码.splitlines()[:1]:
        干净 = 行.strip().lstrip("\ufeff")
        if not 干净 or 干净.startswith("#"):
            continue
        if "特殊声明" in 干净:
            档 = "幼儿"
            for 候选 in 教学档位:
                if 候选 in 干净:
                    档 = 候选
                    break
            设置教学模式(档)
        break
    器 = 词法器(源码, 文件)
    词列表 = 器.分词()
    分析器 = 语法分析器(词列表, 文件, 器)
    树 = 分析器.解析程序()
    树.构建工程 = bool(getattr(分析器, "构建工程", False))
    from .错误 import 设置构建工程
    设置构建工程(树.构建工程)
    提示 = 器.提示列表
    if 树.构建工程:
        # 限制词（非负/正/值域/不可变/对齐）本来就会被词法当成「关键字开头的标识符」，
        # 在构建工程里它们是正经语法，不该冒提示。
        提示 = [p for p in 提示
                if not any(f"`{词}`" in p for 词 in 限制词集)]
    return 树, 提示
