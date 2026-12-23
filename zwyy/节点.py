# -*- coding: utf-8 -*-
"""幼雅 语法树节点

用一个可自由挂字段的轻量节点类，避免几十个类定义把代码撑爆。
种类 决定解释器走哪条分支。
附带 行/列 用于错误定位。
"""


class 节点:
    __slots__ = ("种类", "行", "列", "__dict__")

    def __init__(self, 种类, 行=0, 列=0, **字段):
        self.种类 = 种类
        self.行 = 行
        self.列 = 列
        self.__dict__.update(字段)

    def __repr__(self):
        简要 = {k: v for k, v in self.__dict__.items() if k not in ("种类", "行", "列")}
        return f"<{self.种类} {简要}>"
