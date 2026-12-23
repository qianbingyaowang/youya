# -*- coding: utf-8 -*-
"""编辑器用的「悬停看类型」和「转到定义」。

流程很短：光标位置 → 找到那个词（标识符）→ 语法树里找同一个词、同一位置的节点
→ 类型检查给节点挂上的 `_类型` 就是它 → 再找它的定义在哪一行。
任何一步失败都返回 None，不瞎猜。
"""

import json

from .词法 import 分词
from .语法 import 解析
from .类型检查 import 检查, _描述
from .节点 import 节点

# 不该当「变量」跳转的关键字种类（这里只用来过滤明显不是名字的词）
非名字 = {"关键字", "数字", "文本", "符号", "运算符", "注释", "缩进", "换行", "结束"}


def _词在(源码, 行, 列):
    """光标（行、列都从 1 开始）落在哪个词上。"""
    try:
        词们, _ = 分词(源码, "<悬停>")
    except Exception:
        return None
    for 词 in 词们:
        if getattr(词, "行", 0) != 行:
            continue
        起 = 词.列
        值 = getattr(词, "值", "")
        长 = len(值) if isinstance(值, str) else 1
        止 = 起 + max(1, 长)
        if 起 <= 列 < 止:
            return 词
    return None


def _子节点们(节点_):
    """节点的直接子节点（跳过纯数据字段）。"""
    出 = []
    if not isinstance(节点_, 节点):
        return 出
    for 键, 值 in 节点_.__dict__.items():
        if 键 in ("种类", "行", "列") or 键.startswith("_"):
            continue
        出.extend(_展开(值))
    return 出


def _展开(值):
    if isinstance(值, 节点):
        return [值]
    if isinstance(值, (list, tuple)):
        出 = []
        for 项 in 值:
            出.extend(_展开(项))
        return 出
    return []


def _遍历(树, 函数):
    """深度优先，先自己再孩子。"""
    栈 = [树]
    while 栈:
        n = 栈.pop()
        函数(n)
        栈.extend(reversed(_子节点们(n)))


def _同位置标识符(树, 名, 行, 列):
    命中 = []

    def 看(n):
        if n.种类 == "标识符" and getattr(n, "名", None) == 名 \
                and n.行 == 行 and n.列 == 列:
            命中.append(n)

    _遍历(树, 看)
    if 命中:
        return 命中[0]
    # 列对不上（比如光标停在第二段）时，退一步：同名的第一个标识符
    放宽 = []

    def 看2(n):
        if n.种类 == "标识符" and getattr(n, "名", None) == 名 and n.行 == 行:
            放宽.append(n)

    _遍历(树, 看2)
    return 放宽[0] if 放宽 else None


def _定义位置(树, 名):
    """这个名字在哪儿第一次被定义 / 赋值（行、列、种类）。"""
    候选 = []

    def 看(n):
        种 = n.种类
        if 种 in ("定义", "类", "枚举", "常量定义") and getattr(n, "名", None) == 名:
            候选.append((0, n.行, n.列, 种))
        elif 种 == "赋值":
            目标 = getattr(n, "目标", None)
            if isinstance(目标, 节点) and 目标.种类 == "标识符" \
                    and 目标.名 == 名:
                候选.append((1, n.行, n.列, "赋值"))
        elif 种 in ("定义", "方法", "构造"):
            for 参 in getattr(n, "参数", []) or []:
                if getattr(参, "名", None) == 名:
                    候选.append((2, 参.行 or n.行, 参.列 or n.列, "参数"))
        elif 种 == "遍历":
            for 键 in ("变量", "名字", "项名"):
                变 = getattr(n, 键, None)
                if isinstance(变, 节点) and getattr(变, "名", None) == 名:
                    候选.append((3, n.行, n.列, "遍历变量"))
        elif 种 == "字段":
            if getattr(n, "名", None) == 名:
                候选.append((4, n.行, n.列, "字段"))
        elif 种 == "导入" or 种 == "从导入":
            别名 = getattr(n, "别名", None)
            if 别名 == 名:
                候选.append((5, n.行, n.列, "模块"))

    _遍历(树, 看)
    if not 候选:
        return None
    候选.sort()
    _, 行, 列, 种 = 候选[0]
    return {"行": 行, "列": 列, "种类": 种}


_种类说明 = {
    "变量": "变量",
    "参数": "参数",
    "字段": "字段",
    "函数": "函数",
    "类": "类",
    "枚举": "枚举",
    "模块": "模块",
}


def 悬停(源码, 文件, 行, 列):
    """返回一个 dict（给 CLI / 编辑器用），拿不到就返回 None。"""
    词 = _词在(源码, 行, 列)
    if 词 is None:
        return None
    if getattr(词, "类型", "") not in ("ID", "KW"):
        return None
    名 = getattr(词, "值", None)
    if not isinstance(名, str) or not 名:
        return None
    try:
        树, _ = 解析(源码, 文件)
    except Exception:
        return None
    try:
        检查(树, 文件, 源码)
    except Exception:
        pass

    节点_ = _同位置标识符(树, 名, 行, 列)
    类型名 = None
    if 节点_ is not None:
        型 = getattr(节点_, "_类型", None)
        if 型 is not None:
            try:
                类型名 = _描述(型)
            except Exception:
                类型名 = getattr(型, "名", None)
    if not 类型名:
        # 赋值左边这种位置自身没挂类型，退一步：同一个名字在别处算出来的类型
        同类 = []

        def 找型(n):
            if n.种类 == "标识符" and getattr(n, "名", None) == 名:
                型 = getattr(n, "_类型", None)
                if 型 is not None and not 同类:
                    同类.append(型)

        _遍历(树, 找型)
        if 同类:
            try:
                类型名 = _描述(同类[0])
            except Exception:
                类型名 = getattr(同类[0], "名", None)
    定义 = _定义位置(树, 名)
    出 = {"词": 名, "行": 行, "列": 列}
    if 类型名:
        出["类型"] = 类型名
    if 定义:
        出["定义"] = 定义
    if len(出) <= 3:
        return None
    return 出
