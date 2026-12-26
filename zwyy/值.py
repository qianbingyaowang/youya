# -*- coding: utf-8 -*-
"""幼雅 运行时值与类型

值语义 / 引用语义（规范 §6）：
- 整数、小数、布尔、文本、元组 → 值语义，不可变，可作字典键
- 列表、字典、集合、实例     → 引用语义，可变，不可作字典键
"""

from .错误 import 幼雅异常对象


class 内置函数:
    __slots__ = ("名", "函数", "说明", "是方法")

    def __init__(self, 名, 函数, 说明="", 是方法=False):
        self.名 = 名
        self.函数 = 函数
        self.说明 = 说明
        self.是方法 = 是方法

    def __repr__(self):
        return f"<内置函数 {self.名}>"


class 幼雅函数:
    __slots__ = ("名", "参数", "体", "闭包", "文件", "行", "返回类型", "是表达式体")

    def __init__(self, 名, 参数, 体, 闭包, 文件="", 行=0,
                 返回类型=None, 是表达式体=False):
        self.名 = 名
        self.参数 = 参数
        self.体 = 体
        self.闭包 = 闭包
        self.文件 = 文件
        self.行 = 行
        self.返回类型 = 返回类型
        self.是表达式体 = 是表达式体

    def __repr__(self):
        return f"<函数 {self.名}>"


class 幼雅类:
    def __init__(self, 名, 父类=None, 行=0, 文件=""):
        self.名 = 名
        self.父类 = 父类
        self.行 = 行
        self.文件 = 文件
        self.字段定义 = {}     # 名 -> {"类型","默认","修饰"}
        self.方法 = {}         # 名 -> 幼雅函数
        self.属性 = {}         # 名 -> {"取","设","设参","类型"}
        self.是结构 = False    # 值类型：赋值/传参/返回都复制
        self.默认值 = {}       # 结构专用：字段 -> 定好的默认值

    def 链(self):
        类 = self
        while 类:
            yield 类
            类 = 类.父类

    def 找方法(self, 名):
        for 类 in self.链():
            if 名 in 类.方法:
                return 类.方法[名], 类
        return None, None

    def 找属性(self, 名):
        for 类 in self.链():
            if 名 in 类.属性:
                return 类.属性[名], 类
        return None, None

    def 找字段定义(self, 名):
        for 类 in self.链():
            if 名 in 类.字段定义:
                return 类.字段定义[名]
        return None

    def __repr__(self):
        return f"<类 {self.名}>"


class 实例:
    def __init__(self, 类):
        self.类 = 类
        self.字段 = {}

    def __repr__(self):
        return f"<{self.类.名} 实例>"


class 槽池:
    """`池<粒子, 10000>` 在解释器里的样子。

    真实的存储在原生端是一整块连续内存；这里用列表模拟同样的语义：
    取 是 O(1)（空栈弹出）、回收 是 O(1)（压栈）、清空 是 O(1)（重置栈）。
    解释器本身慢，但行为必须和原生端一模一样，否则双引擎对照就白做了。
    """

    def __init__(self, 容量, 元素名, 元素模板):
        self.容量 = 容量
        self.元素名 = 元素名
        self.模板 = 元素模板
        self.存 = [None] * 容量
        self.空 = list(range(容量 - 1, -1, -1))

    @property
    def 用量(self):
        return self.容量 - len(self.空)

    def 取(self):
        if not self.空:
            return -1
        槽 = self.空.pop()
        self.存[槽] = 新元素(self.模板)
        return 槽

    def 回收(self, 下标):
        if not isinstance(下标, int) or 下标 < 0 or 下标 >= self.容量:
            return
        if len(self.空) >= self.容量:
            return
        self.空.append(下标)

    def 清空(self):
        self.存 = [None] * self.容量
        self.空 = list(range(self.容量 - 1, -1, -1))

    def 格子(self, 下标):
        """读一个格子：还没取过的槽按零值铺好（和原生端 memset 后的样子一致）。"""
        if not isinstance(下标, int):
            raise TypeError("池下标必须是整数")
        if not (-self.容量 <= 下标 < self.容量):
            raise IndexError(下标)
        if self.存[下标] is None:
            self.存[下标] = 新元素(self.模板)
        return self.存[下标]

    def __repr__(self):
        return f"<池 {self.元素名} 容量{self.容量} 用量{self.用量}>"


def 新元素(模板):
    """照模板复制一份新的元素（结构是值类型，必须深一层）。"""
    if isinstance(模板, 实例):
        新 = 实例(模板.类)
        新.字段 = {k: 新元素(v) for k, v in 模板.字段.items()}
        return 新
    if isinstance(模板, list):
        return [新元素(x) for x in 模板]
    return 模板


class 外部对象:
    """`py` 块里带出来的 Python 对象：幼雅只能拿着、显示、传回去。"""

    def __init__(self, 值):
        self.值 = 值

    def 描述(self):
        类 = type(self.值)
        return f"{getattr(类, '__module__', '?')}.{getattr(类, '__qualname__', 类.__name__)}"

    def __repr__(self):
        return f"<Python对象 {self.描述()}>"


class 模块:
    def __init__(self, 名, 成员=None):
        self.名 = 名
        self.成员 = 成员 or {}

    def __repr__(self):
        return f"<模块 {self.名}>"


class 枚举成员定义:
    """枚举里的一个成员，可能带载荷字段。"""

    __slots__ = ("名", "字段", "所属")

    def __init__(self, 名, 字段=None, 所属=None):
        self.名 = 名
        self.字段 = 字段 or []      # [(字段名, 类型名 或 None)]
        self.所属 = 所属

    @property
    def 有载荷(self):
        return bool(self.字段)

    def __repr__(self):
        return f"<枚举成员 {self.所属.名 if self.所属 else '?'}.{self.名}>"


class 枚举类型:
    def __init__(self, 名, 行=0, 文件=""):
        self.名 = 名
        self.行 = 行
        self.文件 = 文件
        self.成员 = {}              # 名 -> 枚举成员定义

    def 加成员(self, 名, 字段):
        m = 枚举成员定义(名, 字段, self)
        self.成员[名] = m
        return m

    def __repr__(self):
        return f"<枚举 {self.名}>"


class 枚举值:
    """枚举的一个具体值。无载荷时载荷为空元组。值语义，可作字典键。"""

    __slots__ = ("定义", "载荷")

    def __init__(self, 定义, 载荷=()):
        self.定义 = 定义
        self.载荷 = tuple(载荷)

    def __eq__(self, 其他):
        return (isinstance(其他, 枚举值) and 其他.定义 is self.定义
                and 其他.载荷 == self.载荷)

    def __hash__(self):
        return hash((id(self.定义), self.载荷))

    def __repr__(self):
        if self.载荷:
            return f"{self.定义.所属.名}.{self.定义.名}({self.载荷!r})"
        return f"{self.定义.所属.名}.{self.定义.名}"


class 缓冲:
    """文本构建器：循环里拼接字符串的正解（O(n) 而不是 O(n²)）。"""

    def __init__(self):
        self.片段 = []
        self.已关闭 = False

    def 写入(self, 文本):
        self.片段.append(文本)

    def 完成(self):
        return "".join(self.片段)

    def __repr__(self):
        return f"<缓冲 {len(self.片段)} 段>"


class 用户抛出(Exception):
    """用户代码 `抛出` 的错误，可以被 试错 捕获。"""

    def __init__(self, 对象):
        super().__init__(对象.描述 if hasattr(对象, "描述") else str(对象))
        self.对象 = 对象


class 返回信号(Exception):
    def __init__(self, 值):
        self.值 = 值


class 跳出信号(Exception):
    pass


class 继续信号(Exception):
    pass


# ---------------------------------------------------------------- 反射

def 类型名(值):
    if 值 is None:
        return "空"
    if isinstance(值, bool):
        return "布尔"
    if isinstance(值, int):
        return "整数"
    if isinstance(值, float):
        return "小数"
    if isinstance(值, str):
        return "文本"
    if isinstance(值, list):
        return "列表"
    if isinstance(值, tuple):
        return "元组"
    if isinstance(值, dict):
        return "字典"
    if isinstance(值, set):
        return "集合"
    if isinstance(值, (幼雅函数, 内置函数)):
        return "函数"
    if isinstance(值, 幼雅类):
        return "类"
    if isinstance(值, 枚举类型):
        return "枚举"
    if isinstance(值, 枚举值):
        return 值.定义.所属.名
    if isinstance(值, 实例):
        return 值.类.名
    if isinstance(值, 模块):
        return "模块"
    if isinstance(值, 外部对象):
        return "Python对象"
    if isinstance(值, 缓冲):
        return "缓冲"
    if isinstance(值, 幼雅异常对象):
        return "错误"
    return type(值).__name__


def 检视(值, _深=0):
    """给人和给调试用的表示：中文标点、文本带引号。"""
    if _深 > 6:
        return "…"
    缩进 = "  " * _深
    内缩进 = "  " * (_深 + 1)
    if 值 is None:
        return "空"
    if isinstance(值, bool):
        return "真" if 值 else "假"
    if isinstance(值, str):
        return "“" + 值.replace("\\", "\\\\").replace("“", "\\“").replace("”", "\\”") + "”"
    if isinstance(值, float):
        return repr(值)
    if isinstance(值, int):
        return str(值)
    if isinstance(值, list):
        # 一律紧凑单行：与 C 后端显示口径一致（也是 Python repr 的习惯）
        return "[" + "，".join(检视(x, _深 + 1) for x in 值) + "]"
    if isinstance(值, tuple):
        if len(值) == 1:
            return "〈" + 检视(值[0], _深 + 1) + "，〉"
        return "〈" + "，".join(检视(x, _深 + 1) for x in 值) + "〉"
    if isinstance(值, dict):
        if not 值:
            return "【】"
        return "【" + "，".join(
            f"{检视(k, _深 + 1)}：{检视(v, _深 + 1)}" for k, v in 值.items()
        ) + "】"
    if isinstance(值, set):
        return "｛" + "，".join(检视(x, _深 + 1) for x in sorted(值, key=str)) + "｝"
    if isinstance(值, 幼雅函数):
        return f"<函数 {值.名}>"
    if isinstance(值, 内置函数):
        return f"<内置函数 {值.名}>"
    if isinstance(值, 幼雅类):
        return f"<类 {值.名}>"
    if isinstance(值, 枚举类型):
        return f"<枚举 {值.名}>"
    if isinstance(值, 枚举值):
        名 = f"{值.定义.所属.名}.{值.定义.名}"
        if 值.载荷:
            return 名 + "(" + "，".join(检视(x, _深 + 1) for x in 值.载荷) + ")"
        return 名
    if isinstance(值, 实例):
        return f"<{值.类.名} {检视(值.字段, _深 + 1)}>"
    if isinstance(值, 模块):
        return f"<模块 {值.名}>"
    if isinstance(值, 外部对象):
        return f"<Python对象 {值.描述()}>"
    if isinstance(值, 缓冲):
        return f"<缓冲 {len(值.片段)} 段>"
    if isinstance(值, 幼雅异常对象):
        return f"<错误 {值.类型名}：{值.描述}>"
    return repr(值)

