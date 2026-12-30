# -*- coding: utf-8 -*-
"""幼雅 内置函数与标准库

调用约定统一为：函数(解释器, 参数列表, 标签字典, 调用节点)
方法另有第一个参数「对象」：函数(解释器, 对象, 参数列表, 标签字典, 调用节点)

命名规律（规范 §14）：
- 动词         → 原地修改，返回 空      （追加、插入、移除、排序、反转、清空）
- 带「后」      → 返回修改后的副本       （后追加、后排序、后反转）
- 其余         → 返回新值               （查找、计数、包含、复制、连接）
"""

import math
import os
import subprocess
import sys
import random
import time as _time
import datetime as _dt
import json
import re

from .错误 import 幼雅异常对象
from .值 import (内置函数, 幼雅函数, 幼雅类, 实例, 模块, 缓冲,
                 类型名, 检视, 用户抛出)


# ---------------------------------------------------------------- 文件流
#
# `文件` 里的静态函数（读取文件 / 写入文件）用完即走，适合小文件；
# 要「打开 → 逐行读 → 一定关掉」这种成对的资源管理，用流对象配 `使用`：
#
#     使用 流 = 文件.打开读取("名单.txt")：
#         遍历 流 中 行：
#             显示 行
#
# 流对象自己不持有跨语句的文件句柄：`每个()` 第一次被调时才真读盘，
# 只留行列表、不留整份字符串，所以「忘了关」也不会漏文件描述符；`关闭()` 把缓存一起放掉，
# `使用` 块结束自动调它。
#
# 注意它<b>不是</b>逐行流式读：`行们()` 一次读完再 splitlines，内存里是「全部行」。
# 几 MB 的文本没问题；几百 MB 的日志要自己 `打开` 循环，或先切分文件。

class 读流对象:
    """`文件.打开读取(路径)` 的返回值。"""

    def __init__(self, 路径):
        self.路径 = 路径
        self.内容 = None
        self.行列表 = None      # 行模式与整串模式分开缓存，别为了给行就多留一整份字符串
        self.已关 = False

    # 遍历协议：`遍历 流 中 行`
    def 每个(self):
        return self.行们()

    def 行们(self):
        if self.已关:
            raise ValueError("这个文件流已经关了")
        # 遍历只要行，就别把整份字符串一直留着：原先是 f.read() 存下来再 splitlines()，
        # 大文件等于同一份内容常驻两遍（原串 + 行列表）。现在读一次切成行，只留行列表。
        if self.行列表 is None:
            if self.内容 is not None:
                self.行列表 = self.内容.splitlines()
            else:
                with open(self.路径, "r", encoding="utf-8") as f:
                    self.行列表 = f.read().splitlines()
        return self.行列表

    def 全部(self):
        if self.已关:
            raise ValueError("这个文件流已经关了")
        # 要整串就老老实实读文件：由行列表拼回去会丢掉连续空行与末尾换行，
        # 「读两次结果一样」的语义就破了。行模式省的是「只要行时多留一份整串」。
        if self.内容 is None:
            with open(self.路径, "r", encoding="utf-8") as f:
                self.内容 = f.read()
        return self.内容

    def 行数(self):
        return len(self.行们())

    def 关闭(self):
        self.内容 = None
        self.行列表 = None
        self.已关 = True
        return None

    def __repr__(self):
        return f"<读流 {self.路径}>"


class 写流对象:
    """`文件.打开写入(路径)` / `文件.打开追加(路径)` 的返回值。"""

    def __init__(self, 路径, 模式):
        self.路径 = 路径
        self.模式 = 模式
        self.句柄 = open(路径, 模式, encoding="utf-8", newline="\n")
        self.已关 = False

    def 写(self, 文本):
        if self.已关:
            raise ValueError("这个文件流已经关了")
        self.句柄.write(str(文本))
        return None

    def 写一行(self, 文本):
        if self.已关:
            raise ValueError("这个文件流已经关了")
        self.句柄.write(str(文本) + "\n")
        return None

    def 刷新(self):
        if not self.已关:
            self.句柄.flush()
        return None

    def 关闭(self):
        if not self.已关:
            try:
                self.句柄.close()
            finally:
                self.已关 = True
        return None

    def __repr__(self):
        return f"<写流 {self.路径}>"


# ---------------------------------------------------------------- 工具

def _错(I, 节点, 消息, 提示=""):
    I.运行错(消息, 节点, 提示)


def _个(I, 节点, 参, 最少, 最多=None, 名="函数"):
    最多 = 最少 if 最多 is None else 最多
    if not (最少 <= len(参) <= 最多):
        if 最少 == 最多:
            要 = f"正好 {最少} 个"
        else:
            要 = f"{最少}～{最多} 个"
        _错(I, 节点, f"`{名}` 需要{要}参数，实际给了 {len(参)} 个",
            "数一下括号里的逗号")


def _转列表(值):
    if isinstance(值, list):
        return 值
    if isinstance(值, (tuple, str, dict, set)):
        return list(值)
    return None


# ---------------------------------------------------------------- 通用内置

def _显示(I, 参, 标, 节点):
    parts = []
    for v in 参:
        parts.append(I.转显示(v))
    I.输出(" ".join(parts))
    return None


def _输入(I, 参, 标, 节点):
    _个(I, 节点, 参, 0, 2, "输入")
    提示 = 标.get("提示", 参[0] if 参 else "")
    if 提示:
        I.输出_raw(str(提示))
    try:
        行 = input()
    except EOFError:
        行 = ""
    return 行


def _输入整数(I, 参, 标, 节点):
    原 = _输入(I, 参, 标, 节点)
    try:
        return int(原.strip())
    except ValueError:
        _错(I, 节点, f"输入的内容不是整数：`{原}`")


def _输入小数(I, 参, 标, 节点):
    原 = _输入(I, 参, 标, 节点)
    try:
        return float(原.strip())
    except ValueError:
        _错(I, 节点, f"输入的内容不是小数：`{原}`")


def _输入是否(I, 参, 标, 节点):
    原 = _输入(I, 参, 标, 节点).strip().lower()
    if 原 in ("是", "y", "yes", "真", "1", "对"):
        return True
    if 原 in ("否", "n", "no", "假", "0", "不"):
        return False
    _错(I, 节点, f"看不懂的回答：`{原}`", "请输入 是 / 否")


def _长度(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "长度")
    v = 参[0]
    if isinstance(v, (str, list, tuple, dict, set)):
        return len(v)
    if isinstance(v, 缓冲):
        return len(v.完成())
    _错(I, 节点, f"`长度` 不能用于「{类型名(v)}」")


def _类型(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "类型")
    return 类型名(参[0])


def _整数(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "整数")
    v = 参[0]
    if isinstance(v, bool):
        return 1 if v else 0
    if isinstance(v, int):
        return v
    if isinstance(v, float):
        # inf / nan 转整数会抛 OverflowError / ValueError，原来直接穿成 Python traceback。
        if v != v:
            _错(I, 节点, "「非数」转不成整数", "先判断一下它是不是数字：`甲 等于 甲` 为假就说明是「非数」")
        if v == float("inf") or v == float("-inf"):
            _错(I, 节点, f"「{'无穷大' if v > 0 else '负无穷大'}」转不成整数",
                "先看这个数是怎么来的：除以 0、或者溢出成了「无穷大」，再取整数就没有意义了")
        结果 = int(v)
        # 1e300 这类值 int() 得很轻松（Python 是大整数），但幼雅的整数是 64 位——
        # 以前这里直接返回一个 Python 大整数，而原生端会把 double 硬转成 int64_t，
        # 给回 INT64_MIN。两边都在「悄悄给一个错值」，不是「报错」。
        if not (-2 ** 63 <= 结果 <= 2 ** 63 - 1):
            _错(I, 节点, "整数溢出：超出 64 位整数的范围",
                f"这里的小数是 {检视(v)}，它比 64 位整数能装下的范围还大；"
                "确实要大数就先别转整数，或者拆成整数 + 小数两部分")
        return 结果
    if isinstance(v, str):
        try:
            return int(v.strip())
        except ValueError:
            _错(I, 节点, f"文本 `{v}` 不能转成整数")
    _错(I, 节点, f"`整数` 不能用于「{类型名(v)}」")


def _小数(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "小数")
    v = 参[0]
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.strip())
        except ValueError:
            _错(I, 节点, f"文本 `{v}` 不能转成小数")
    _错(I, 节点, f"`小数` 不能用于「{类型名(v)}」")


def _文本(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "文本")
    v = 参[0]
    if isinstance(v, str):
        return v
    return I.转显示(v)


def _布尔(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "布尔")
    v = 参[0]
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v != 0
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("真", "是", "true", "1"):
            return True
        if s in ("假", "否", "false", "0", ""):
            return False
        _错(I, 节点, f"文本 `{v}` 不能转成布尔")
    _错(I, 节点, f"`布尔` 不能用于「{类型名(v)}」")


def _试转整数(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "试转整数")
    try:
        return int(str(参[0]).strip())
    except (ValueError, TypeError):
        return None


def _试转小数(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "试转小数")
    try:
        return float(str(参[0]).strip())
    except (ValueError, TypeError):
        return None


def _绝对值(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "绝对值")
    return abs(参[0])


def _取整(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "取整")
    return int(参[0])


def _向下取整(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "向下取整")
    return math.floor(参[0])


def _向上取整(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "向上取整")
    return math.ceil(参[0])


def _四舍五入(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 2, "四舍五入")
    位 = 参[1] if len(参) > 1 else 0
    v = 参[0]
    因子 = 10 ** 位
    r = math.floor(abs(v) * 因子 + 0.5) / 因子
    return r if v >= 0 else -r


def _最小(I, 参, 标, 节点):
    if len(参) == 1 and isinstance(参[0], (list, tuple)):
        return min(参[0])
    return min(参)


_位符 = {"位与": "&", "位或": "|", "位异或": "^", "左移": "<<", "右移": ">>"}


def _位运算(I, 参, 标, 节点, 名):
    _个(I, 节点, 参, 2, 2, 名)
    甲, 乙 = 参
    for v, 侧 in ((甲, "左边"), (乙, "右边")):
        if isinstance(v, bool) or not isinstance(v, int):
            _错(I, 节点, f"`{名}` 只接受整数，「{类型名(v)}」不行（{侧}）")
    符 = _位符[名]
    if 符 in ("<<", ">>") and (乙 < 0 or 乙 > 62):
        _错(I, 节点, f"移位数要在 0~62 之间，这里是 {乙}")
    if 符 == "&":
        return 甲 & 乙
    if 符 == "|":
        return 甲 | 乙
    if 符 == "^":
        return 甲 ^ 乙
    if 符 == "<<":
        return I._收整(甲 << 乙, 节点)
    return 甲 >> 乙


def _位与(I, 参, 标, 节点):
    return _位运算(I, 参, 标, 节点, "位与")


def _位或(I, 参, 标, 节点):
    return _位运算(I, 参, 标, 节点, "位或")


def _位异或(I, 参, 标, 节点):
    return _位运算(I, 参, 标, 节点, "位异或")


def _左移(I, 参, 标, 节点):
    return _位运算(I, 参, 标, 节点, "左移")


def _右移(I, 参, 标, 节点):
    return _位运算(I, 参, 标, 节点, "右移")


def _取反(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "取反")
    v = 参[0]
    if isinstance(v, bool) or not isinstance(v, int):
        _错(I, 节点, f"`取反` 只接受整数，「{类型名(v)}」不行")
    return ~v


def _要整数一个(I, 参, 标, 节点, 名):
    _个(I, 节点, 参, 1, 1, 名)
    v = 参[0]
    if isinstance(v, bool) or not isinstance(v, int):
        _错(I, 节点, f"`{名}` 只接受整数，「{类型名(v)}」不行")
    return v


def _位计数(I, 参, 标, 节点):
    """一个整数里 1 的个数（把它当 64 位无符号看）。"""
    v = _要整数一个(I, 参, 标, 节点, "位计数")
    return bin(v & 0xFFFFFFFFFFFFFFFF).count("1")


def _前导零(I, 参, 标, 节点):
    """64 位里，最高的 1 前面还有几个 0。0 给 64。"""
    v = _要整数一个(I, 参, 标, 节点, "前导零") & 0xFFFFFFFFFFFFFFFF
    if v == 0:
        return 64
    return 64 - v.bit_length()


def _尾零(I, 参, 标, 节点):
    """最低的 1 后面有几个 0。0 给 64。"""
    v = _要整数一个(I, 参, 标, 节点, "尾零") & 0xFFFFFFFFFFFFFFFF
    if v == 0:
        return 64
    return (v & -v).bit_length() - 1


def _周期计数(I, 参, 标, 节点):
    """CPU 走过的周期数（解释器版用纳秒代替，只保证单调递增）。"""
    import time
    _个(I, 节点, 参, 0, 0, "周期计数")
    return time.perf_counter_ns()


def _厂商串(I, 参, 标, 节点):
    """CPU 厂商串。解释器拿不到，给个空串，别让程序崩。"""
    _个(I, 节点, 参, 0, 0, "厂商串")
    return ""


def _字节翻转(I, 参, 标, 节点):
    """64 位整数的字节序整个倒过来（大端 ↔ 小端）。"""
    v = _要整数一个(I, 参, 标, 节点, "字节翻转") & 0xFFFFFFFFFFFFFFFF
    return int.from_bytes(v.to_bytes(8, "little"), "big")


def _最大(I, 参, 标, 节点):
    if len(参) == 1 and isinstance(参[0], (list, tuple)):
        return max(参[0])
    return max(参)


def _求和(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "求和")
    lst = _转列表(参[0])
    if lst is None:
        _错(I, 节点, "`求和` 需要一个列表")
    return sum(lst)


def _平均(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "平均")
    lst = _转列表(参[0])
    if lst is None or not lst:
        _错(I, 节点, "`平均` 需要一个非空列表")
    return sum(lst) / len(lst)


def _并行求和(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "并行求和")
    lst = _转列表(参[0])
    if lst is None:
        _错(I, 节点, "`并行求和` 需要一个列表")
    return sum(lst)


def _并行最大(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "并行最大")
    lst = _转列表(参[0])
    if not lst:
        _错(I, 节点, "`并行最大` 需要一个非空列表")
    return max(lst)


def _并行最小(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "并行最小")
    lst = _转列表(参[0])
    if not lst:
        _错(I, 节点, "`并行最小` 需要一个非空列表")
    return min(lst)


def _列表(I, 参, 标, 节点):
    _个(I, 节点, 参, 0, 1, "列表")
    if not 参:
        return []
    v = 参[0]
    if isinstance(v, list):
        return list(v)
    if isinstance(v, (tuple, set)):
        return list(v)
    if isinstance(v, str):
        return list(v)
    if isinstance(v, dict):
        return list(v.keys())
    return [v]


def _元组(I, 参, 标, 节点):
    _个(I, 节点, 参, 0, 1, "元组")
    if not 参:
        return ()
    v = 参[0]
    if isinstance(v, tuple):
        return v
    if isinstance(v, (list, set, str)):
        return tuple(v)
    return (v,)


def _字典(I, 参, 标, 节点):
    _个(I, 节点, 参, 0, 1, "字典")
    if not 参:
        return {}
    v = 参[0]
    if isinstance(v, dict):
        return dict(v)
    if isinstance(v, (list, tuple)):
        out = {}
        for 项 in v:
            if isinstance(项, (list, tuple)) and len(项) == 2:
                out[项[0]] = 项[1]
            else:
                _错(I, 节点, "把列表转成字典时，每一项都必须是 〈键，值〉 二元组")
        return out
    _错(I, 节点, f"`字典` 不能把「{类型名(v)}」转成字典")


def _集合(I, 参, 标, 节点):
    _个(I, 节点, 参, 0, 1, "集合")
    if not 参:
        return set()
    v = 参[0]
    if isinstance(v, set):
        return set(v)
    if isinstance(v, (list, tuple, str)):
        return set(v)
    return {v}


def _区间(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 3, "区间")
    if len(参) == 1:
        return list(range(参[0]))
    if len(参) == 2:
        return list(range(参[0], 参[1]))
    return list(range(参[0], 参[1], 参[2]))


def _带序号(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 2, "带序号")
    lst = _转列表(参[0])
    if lst is None:
        _错(I, 节点, "`带序号` 需要一个可遍历的东西")
    起 = 参[1] if len(参) > 1 else 0
    return [(起 + i, v) for i, v in enumerate(lst)]


def _映射(I, 参, 标, 节点):
    _个(I, 节点, 参, 2, 2, "映射")
    lst = _转列表(参[0])
    if lst is None:
        _错(I, 节点, "`映射` 的第一个参数必须是列表")
    f = 参[1]
    return [I.调用值(f, [x], {}, 节点) for x in lst]


def _筛选(I, 参, 标, 节点):
    _个(I, 节点, 参, 2, 2, "筛选")
    lst = _转列表(参[0])
    if lst is None:
        _错(I, 节点, "`筛选` 的第一个参数必须是列表")
    f = 参[1]
    return [x for x in lst if I.要布尔(I.调用值(f, [x], {}, 节点), 节点)]


def _归约(I, 参, 标, 节点):
    _个(I, 节点, 参, 2, 3, "归约")
    lst = _转列表(参[0])
    if lst is None:
        _错(I, 节点, "`归约` 的第一个参数必须是列表")
    f = 参[1]
    if len(参) == 3:
        累计 = 参[2]
        起 = 0
    else:
        if not lst:
            _错(I, 节点, "空列表做 `归约` 必须给初值")
        累计 = lst[0]
        起 = 1
    for x in lst[起:]:
        累计 = I.调用值(f, [累计, x], {}, 节点)
    return 累计


def _排序(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 3, "排序")
    lst = _转列表(参[0])
    if lst is None:
        _错(I, 节点, "`排序` 需要一个列表")
    倒序 = 参[1] if len(参) > 1 else False
    键 = 参[2] if len(参) > 2 else None
    if 键 is not None:
        return sorted(lst, key=lambda x: I.调用值(键, [x], {}, 节点),
                      reverse=bool(倒序))
    return sorted(lst, reverse=bool(倒序))


def _反转(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "反转")
    lst = _转列表(参[0])
    if lst is None:
        _错(I, 节点, "`反转` 需要一个列表")
    return list(reversed(lst))


def _连接(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 2, "连接")
    lst = _转列表(参[0])
    if lst is None:
        _错(I, 节点, "`连接` 需要一个列表")
    分隔 = 参[1] if len(参) > 1 else ""
    return 分隔.join(I.转显示(x) for x in lst)


def _是否空(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "是否空")
    v = 参[0]
    if v is None:
        return True
    if isinstance(v, (str, list, tuple, dict, set)):
        return len(v) == 0
    return False


def _同一(I, 参, 标, 节点):
    _个(I, 节点, 参, 2, 2, "同一")
    a, b = 参
    if isinstance(a, (int, float, str, bool, tuple)) and \
            isinstance(b, (int, float, str, bool, tuple)):
        return type(a) is type(b) and a == b
    return a is b


def _兜底(I, 参, 标, 节点):
    _个(I, 节点, 参, 2, 2, "兜底")
    return 参[0] if 参[0] is not None else 参[1]


def _检视(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "检视")
    return 检视(参[0])


def _断言(I, 参, 标, 节点):
    _个(I, 节点, 参, 1, 2, "断言")
    条件 = I.要布尔(参[0], 节点)
    if not 条件:
        消息 = I.转显示(参[1]) if len(参) > 1 else "断言失败"
        I.抛出(I, 节点, 消息)


def _退出(I, 参, 标, 节点):
    _个(I, 节点, 参, 0, 1, "退出")
    码 = int(参[0]) if 参 else 0
    raise SystemExit(码)


def _完成(I, 参, 标, 节点):
    _个(I, 节点, 参, 0, 0, "完成")
    if not I.缓冲栈:
        _错(I, 节点, "`完成()` 只能写在 `构建` 块里面",
            "通常不需要它：构建块结束后，缓冲名本身就是拼好的文本")
    return I.缓冲栈[-1].完成()


# ---------------------------------------------------------------- 列表方法

def _改原地(目标, 值):
    目标[:] = 值


def 列表_追加(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 1, 3, "追加")
    对象.extend(参)
    return None


def 列表_后追加(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 1, 3, "后追加")
    return list(对象) + list(参)


def 列表_弹出(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 0, 1, "弹出")
    if not 对象:
        _错(I, 节点, "空列表不能 `弹出`")
    if 参:
        i = 参[0]
        if not isinstance(i, int) or not (-len(对象) <= i < len(对象)):
            _错(I, 节点, f"索引 {i} 超出范围（列表长度 {len(对象)}）")
        return 对象.pop(i)
    return 对象.pop()


def 列表_插入(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 2, 2, "插入")
    对象.insert(参[0], 参[1])
    return None


def 列表_移除(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "移除")
    try:
        对象.remove(参[0])
    except ValueError:
        _错(I, 节点, f"列表里没有 {检视(参[0])}")
    return None


def 列表_排序(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 0, 2, "排序")
    倒序 = 参[0] if 参 else False
    键 = 参[1] if len(参) > 1 else None
    if 键 is not None:
        对象.sort(key=lambda x: I.调用值(键, [x], {}, 节点), reverse=bool(倒序))
    else:
        对象.sort(reverse=bool(倒序))
    return None


def 列表_后排序(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 0, 2, "后排序")
    倒序 = 参[0] if 参 else False
    键 = 参[1] if len(参) > 1 else None
    if 键 is not None:
        return sorted(对象, key=lambda x: I.调用值(键, [x], {}, 节点),
                      reverse=bool(倒序))
    return sorted(对象, reverse=bool(倒序))


def 列表_反转(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 0, 0, "反转")
    对象.reverse()
    return None


def 列表_后反转(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 0, 0, "后反转")
    return list(reversed(对象))


def 列表_查找(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "查找")
    for i, x in enumerate(对象):
        if I.相等(x, 参[0]):
            return i
    return -1


def 列表_计数(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "计数")
    return sum(1 for x in 对象 if I.相等(x, 参[0]))


def 列表_包含(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "包含")
    return any(I.相等(x, 参[0]) for x in 对象)


def 列表_清空(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 0, 0, "清空")
    对象.clear()
    return None


def 列表_复制(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 0, 0, "复制")
    return list(对象)


def 列表_连接(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 0, 1, "连接")
    分隔 = 参[0] if 参 else ""
    return 分隔.join(I.转显示(x) for x in 对象)


def 列表_扩展(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "扩展")
    lst = _转列表(参[0])
    if lst is None:
        _错(I, 节点, "`扩展` 需要一个列表")
    对象.extend(lst)
    return None


def 列表_长度(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 0, 0, "长度")
    return len(对象)


# ---------------------------------------------------------------- 文本方法

def 文本_长度(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 0, 0, "长度")
    return len(对象)


def 文本_分割(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 0, 1, "分割")
    if 参:
        return 对象.split(参[0])
    return 对象.split()


def 文本_分割行(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 0, 0, "分割行")
    return 对象.splitlines()


def 文本_替换(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 2, 2, "替换")
    return 对象.replace(参[0], 参[1])


def 文本_去空白(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 0, 1, "去空白")
    if 参:
        return 对象.strip(参[0])
    return 对象.strip()


def 文本_去左空白(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 0, 0, "去左空白")
    return 对象.lstrip()


def 文本_去右空白(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 0, 0, "去右空白")
    return 对象.rstrip()


def 文本_查找(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "查找")
    return 对象.find(参[0])


def 文本_包含(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "包含")
    return 参[0] in 对象


def 文本_开头(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "开头")
    return 对象.startswith(参[0])


def 文本_结尾(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "结尾")
    return 对象.endswith(参[0])


def 文本_重复(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "重复")
    return 对象 * 参[0]


def 文本_补齐(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 2, 3, "补齐")
    宽 = 参[0]
    填 = 参[1] if len(参) > 1 else " "
    方向 = 参[2] if len(参) > 2 else "右"
    if 方向 in ("右", "右对齐"):
        return 对象.rjust(宽, 填[0])
    return 对象.ljust(宽, 填[0])


def 文本_大写(I, 对象, 参, 标, 节点):
    return 对象.upper()


def 文本_小写(I, 对象, 参, 标, 节点):
    return 对象.lower()


# ---------------------------------------------------------------- 字典方法

def 字典_键(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 0, 0, "键")
    return list(对象.keys())


def 字典_值(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 0, 0, "值")
    return list(对象.values())


def 字典_条目(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 0, 0, "条目")
    return [(k, v) for k, v in 对象.items()]


def 字典_取值(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 1, 2, "取值")
    if 参[0] in 对象:
        return 对象[参[0]]
    if len(参) > 1:
        return 参[1]
    _错(I, 节点, f"字典里没有键 {检视(参[0])}",
        "要么先判断 `包含`，要么给个默认值：取值(键，默认)")


def 字典_设置(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 2, 2, "设置")
    对象[参[0]] = 参[1]
    return None


def 字典_包含(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "包含")
    return 参[0] in 对象


def 字典_移除(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 1, 2, "移除")
    if 参[0] in 对象:
        return 对象.pop(参[0])
    if len(参) > 1:
        return 参[1]
    _错(I, 节点, f"字典里没有键 {检视(参[0])}")


def 字典_清空(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 0, 0, "清空")
    对象.clear()
    return None


def 字典_复制(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 0, 0, "复制")
    return dict(对象)


def 字典_长度(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 0, 0, "长度")
    return len(对象)


def 字典_遍历键(I, 对象, 参, 标, 节点):
    return list(对象.keys())


# ---------------------------------------------------------------- 方法注册表

列表方法 = {
    "追加": 列表_追加, "后追加": 列表_后追加, "弹出": 列表_弹出,
    "插入": 列表_插入, "移除": 列表_移除, "排序": 列表_排序,
    "后排序": 列表_后排序, "反转": 列表_反转, "后反转": 列表_后反转,
    "查找": 列表_查找, "计数": 列表_计数, "包含": 列表_包含,
    "清空": 列表_清空, "复制": 列表_复制, "连接": 列表_连接,
    "扩展": 列表_扩展, "长度": 列表_长度,
}

文本方法 = {
    "长度": 文本_长度, "分割": 文本_分割, "分割行": 文本_分割行,
    "替换": 文本_替换, "去空白": 文本_去空白, "去左空白": 文本_去左空白,
    "去右空白": 文本_去右空白, "查找": 文本_查找, "包含": 文本_包含,
    "开头": 文本_开头, "结尾": 文本_结尾, "重复": 文本_重复,
    "补齐": 文本_补齐, "大写": 文本_大写, "小写": 文本_小写,
}

def 集合_增(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "增")
    对象.add(参[0])
    return None


def 集合_含(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "含")
    return any(I.相等(x, 参[0]) for x in 对象)


def 集合_移除(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 1, 1, "移除")
    for x in list(对象):
        if I.相等(x, 参[0]):
            对象.discard(x)
            break
    return None


def 集合_清空(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 0, 0, "清空")
    对象.clear()
    return None


def 集合_复制(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 0, 0, "复制")
    return set(对象)


def 集合_长度(I, 对象, 参, 标, 节点):
    _个(I, 节点, 参, 0, 0, "长度")
    return len(对象)


集合方法 = {
    "增": 集合_增, "添加": 集合_增, "加": 集合_增, "加入": 集合_增, "add": 集合_增,
    "含": 集合_含, "包含": 集合_含, "has": 集合_含,
    "移除": 集合_移除, "删": 集合_移除, "删除": 集合_移除, "remove": 集合_移除,
    "清空": 集合_清空, "清除": 集合_清空, "clear": 集合_清空,
    "复制": 集合_复制, "copy": 集合_复制,
    "长度": 集合_长度, "len": 集合_长度,
}

字典方法 = {
    "键": 字典_键, "值": 字典_值, "条目": 字典_条目, "取值": 字典_取值,
    "设置": 字典_设置, "包含": 字典_包含, "移除": 字典_移除,
    "清空": 字典_清空, "复制": 字典_复制, "长度": 字典_长度,
}

# Python 方法名 → 幼雅方法名（编译期改名建议的实现）
Python别名 = {
    "append": "追加", "extend": "扩展", "pop": "弹出", "insert": "插入",
    "remove": "移除", "sort": "排序", "reverse": "反转", "count": "计数",
    "clear": "清空", "copy": "复制", "keys": "键", "values": "值",
    "items": "条目", "get": "取值", "update": "设置", "split": "分割",
    "replace": "替换", "strip": "去空白", "lstrip": "去左空白",
    "rstrip": "去右空白", "find": "查找", "index": "查找",
    "startswith": "开头", "endswith": "结尾", "join": "连接",
    "upper": "大写", "lower": "小写", "len": "长度", "splitlines": "分割行",
    "ljust": "补齐", "rjust": "补齐",
}


def 取方法(名, 对象=None):
    """按对象类型选方法表：列表/文本/字典里同名的 `移除` `包含` 各归各的。"""
    if isinstance(对象, list):
        return 列表方法.get(名)
    if isinstance(对象, str):
        return 文本方法.get(名)
    if isinstance(对象, dict):
        return 字典方法.get(名)
    if isinstance(对象, set):
        return 集合方法.get(名)
    return (列表方法.get(名) or 文本方法.get(名)
            or 字典方法.get(名) or 集合方法.get(名))


# ---------------------------------------------------------------- 标准库

def _模块时间(I):
    def 现在(I2, 参, 标, 节点):
        return _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def 时间戳(I2, 参, 标, 节点):
        return _time.time()

    def 延时(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "延时")
        # 睡之前先把自己已经写出去的内容刷干净：
        # 否则「显示 → 时间.延时(5)」在管道 / IDE 下看着像卡死，
        # 五秒之后才一起冒出来。
        for 流 in (getattr(I2, "输出流", None), getattr(I2, "错误流", None)):
            try:
                if 流 is not None:
                    流.flush()
            except Exception:            # noqa: BLE001
                pass
        _time.sleep(参[0])
        return None

    def 格式化(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 2, "格式化")
        格式 = 参[1] if len(参) > 1 else "%Y-%m-%d %H:%M:%S"
        if not isinstance(格式, str):
            _错(I2, 节点, f"`时间.格式化` 的格式要文本，这里是「{类型名(格式)}」")
        戳 = 参[0]
        if isinstance(戳, bool) or not isinstance(戳, (int, float)):
            _错(I2, 节点,
                f"`时间.格式化` 要一个时间戳（数字），这里是「{类型名(戳)}」",
                '时间.现在() 给的是文本；要时间戳请用 时间.时间戳() 或 时间.解析("2026-12-23")')
        return _dt.datetime.fromtimestamp(float(戳)).strftime(格式)

    def 今天(I2, 参, 标, 节点):
        return _dt.date.today().strftime("%Y-%m-%d")

    def 计时(I2, 参, 标, 节点):
        return _time.perf_counter()

    def 解析(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "解析")
        v = 参[0]
        if not isinstance(v, str):
            _错(I2, 节点,
                f"`时间.解析` 要一段文本，这里是「{类型名(v)}」",
                '比如 时间.解析("2026-12-23 09:30:00")')
        文 = v.strip().replace("T", " ")
        模式 = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d")
        for 一 in 模式:
            try:
                return _dt.datetime.strptime(文, 一).timestamp()
            except ValueError:
                continue
        _错(I2, 节点,
            f"看不懂这个时间：`{v}`",
            "认识的写法：2026-12-23 / 2026-12-23 09:30 / 2026-12-23 09:30:00"
            "（带 T 的 ISO 写法也认）")

    def 加减(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 2, "加减")
        时, 秒 = 参
        for x, 名 in ((时, "时间戳"), (秒, "秒数")):
            if isinstance(x, bool) or not isinstance(x, (int, float)):
                _错(I2, 节点, f"`时间.加减` 的{名}要数字，这里是「{类型名(x)}」")
        return float(时) + float(秒)

    def 差值(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 2, "差值")
        甲, 乙 = 参
        for x, 名 in ((甲, "甲"), (乙, "乙")):
            if isinstance(x, bool) or not isinstance(x, (int, float)):
                _错(I2, 节点, f"`时间.差值` 的{名}要时间戳，这里是「{类型名(x)}」")
        return float(甲) - float(乙)

    def 星期(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "星期")
        x = 参[0]
        if isinstance(x, bool) or not isinstance(x, (int, float)):
            _错(I2, 节点, f"`时间.星期` 要时间戳，这里是「{类型名(x)}」")
        名 = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")
        return 名[_dt.datetime.fromtimestamp(float(x)).weekday()]

    return 模块("时间", {
        "现在": 内置函数("现在", 现在),
        "时间戳": 内置函数("时间戳", 时间戳),
        "延时": 内置函数("延时", 延时),
        "格式化": 内置函数("格式化", 格式化),
        "今天": 内置函数("今天", 今天),
        "计时": 内置函数("计时", 计时),
        "解析": 内置函数("解析", 解析),
        "加减": 内置函数("加减", 加减),
        "差值": 内置函数("差值", 差值),
        "星期": 内置函数("星期", 星期),
    })


def _模块文件(I):
    def 读(路径):
        with open(路径, "r", encoding="utf-8-sig") as f:
            return f.read()

    def 读取文件(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "读取文件")
        try:
            return 读(参[0])
        except FileNotFoundError:
            _错(I2, 节点, f"文件不存在：{参[0]}", "先用 文件.存在(路径) 判断一下")
        except OSError as e:
            _错(I2, 节点, f"读取失败：{e}")

    def 读取行列表(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "读取行列表")
        try:
            return 读(参[0]).splitlines()
        except FileNotFoundError:
            _错(I2, 节点, f"文件不存在：{参[0]}")

    def 写入文件(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 2, "写入文件")
        try:
            with open(参[0], "w", encoding="utf-8", newline="\n") as f:
                f.write(I2.转显示(参[1]))
        except OSError as e:
            _错(I2, 节点, f"写入失败：{e}")
        return None

    def 追加文件(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 2, "追加文件")
        try:
            with open(参[0], "a", encoding="utf-8", newline="\n") as f:
                f.write(I2.转显示(参[1]))
        except OSError as e:
            _错(I2, 节点, f"追加失败：{e}")
        return None

    def 打开读取(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "打开读取")
        路径 = 参[0]
        if not os.path.exists(路径):
            _错(I2, 节点, f"文件不存在：{路径}",
                "先用 `文件.存在(路径)` 探一下，或者换个路径")
        return 读流对象(路径)

    def 打开写入(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "打开写入")
        try:
            return 写流对象(参[0], "w")
        except OSError as e:
            _错(I2, 节点, f"写不了这个文件：{e}")

    def 打开追加(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "打开追加")
        try:
            return 写流对象(参[0], "a")
        except OSError as e:
            _错(I2, 节点, f"追加不了这个文件：{e}")

    def 存在(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "存在")
        return os.path.exists(参[0])
    def 删除(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "删除")
        try:
            os.remove(参[0])
        except OSError as e:
            _错(I2, 节点, f"删除失败：{e}")
        return None

    def 重命名(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 2, "重命名")
        try:
            os.rename(参[0], 参[1])
        except FileNotFoundError:
            _错(I2, 节点, f"重命名失败：没有 {参[0]} 这个文件",
                "先用 文件.存在(路径) 看一眼")
        except OSError as e:
            _错(I2, 节点, f"重命名失败：{e}")
        return None

    def 列表(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 0, 1, "列表")
        路径 = 参[0] if 参 else "."
        try:
            return sorted(os.listdir(路径))
        except OSError as e:
            _错(I2, 节点, f"列出目录失败：{e}")

    def 创建目录(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "创建目录")
        os.makedirs(参[0], exist_ok=True)
        return None

    def 是文件(I2, 参, 标, 节点):
        return os.path.isfile(参[0])

    def 是目录(I2, 参, 标, 节点):
        return os.path.isdir(参[0])

    def 读取字节(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "读取字节")
        try:
            with open(参[0], "rb") as f:
                return list(f.read())
        except FileNotFoundError:
            _错(I2, 节点, f"文件不存在：{参[0]}")
        except OSError as e:
            _错(I2, 节点, f"读不了这个文件：{e}")

    def 写入字节(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 2, "写入字节")
        路径, 列 = 参
        if not isinstance(列, list):
            _错(I2, 节点,
                f"`写入字节` 的第二项要一串字节（列表<整数>），这里是「{类型名(列)}」")
        缓 = bytearray()
        for i, x in enumerate(列):
            if isinstance(x, bool) or not isinstance(x, int) or x < 0 or x > 255:
                _错(I2, 节点, f"第 {i + 1} 项不是 0~255 的字节")
            缓.append(x)
        try:
            with open(路径, "wb") as f:
                f.write(bytes(缓))
        except OSError as e:
            _错(I2, 节点, f"写不了这个文件：{e}")
        return None

    return 模块("文件", {
        "读取字节": 内置函数("读取字节", 读取字节),
        "写入字节": 内置函数("写入字节", 写入字节),
        "读取文件": 内置函数("读取文件", 读取文件),
        "读取行列表": 内置函数("读取行列表", 读取行列表),
        "写入文件": 内置函数("写入文件", 写入文件),
        "追加文件": 内置函数("追加文件", 追加文件),
        "打开读取": 内置函数("打开读取", 打开读取),
        "打开写入": 内置函数("打开写入", 打开写入),
        "打开追加": 内置函数("打开追加", 打开追加),
        "存在": 内置函数("存在", 存在),
        "删除": 内置函数("删除", 删除),
        "重命名": 内置函数("重命名", 重命名),
        "列表": 内置函数("列表", 列表),
        "创建目录": 内置函数("创建目录", 创建目录),
        "是文件": 内置函数("是文件", 是文件),
        "是目录": 内置函数("是目录", 是目录),
    })


def _模块数学(I):
    def _一元(名, f):
        def 包装(I2, 参, 标, 节点):
            _个(I2, 节点, 参, 1, 1, 名)
            return f(参[0])
        return 内置函数(名, 包装)

    def _幂(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 2, "幂")
        return math.pow(参[0], 参[1])

    return 模块("数学", {
        "圆周率": math.pi,
        "自然底数": math.e,
        "平方根": _一元("平方根", math.sqrt),
        "幂": 内置函数("幂", _幂),
        "正弦": _一元("正弦", math.sin),
        "余弦": _一元("余弦", math.cos),
        "正切": _一元("正切", math.tan),
        "对数": _一元("对数", math.log),
        "绝对值": _一元("绝对值", abs),
        "向上取整": _一元("向上取整", math.ceil),
        "向下取整": _一元("向下取整", math.floor),
    })


# ---------------------------------------------------------------- 随机数
# xorshift64*：C 后端用的是同一套，所以 `随机.设定种子(1)` 之后两边序列完全一致。
_随机掩码 = 0xFFFFFFFFFFFFFFFF
_随机初值 = 0x9E3779B97F4A7C15
_随机态 = [_随机初值]


def _随机下():
    x = _随机态[0]
    x ^= (x >> 12)
    x = (x ^ (x << 25)) & _随机掩码
    x ^= (x >> 27)
    _随机态[0] = x
    return (x * 0x2545F4914F6CDD1D) & _随机掩码


def _设定种子(种):
    s = int(种) & _随机掩码
    if s == 0:
        s = _随机初值
    _随机态[0] = s
    _随机下()
    _随机下()


def _随机初始化():
    import time as _时间
    _设定种子(_时间.time_ns() ^ id(_随机态))


def _模块随机(I):
    def 设定种子(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "设定种子")
        种 = 参[0]
        if isinstance(种, bool) or not isinstance(种, int):
            _错(I2, 节点, f"`设定种子()` 要整数，这里是「{I2.型名(种)}」")
        _设定种子(种)
        return None

    def 随机整数(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 2, "随机整数")
        下, 上 = 参[0], 参[1]
        if 上 < 下:
            _错(I2, 节点, "随机整数：上界比下界还小")
        return 下 + _随机下() % (上 - 下 + 1)

    def 随机小数(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 0, 2, "随机小数")
        抽 = (_随机下() >> 11) * (1.0 / 9007199254740992.0)
        if len(参) == 2:
            return 参[0] + (参[1] - 参[0]) * 抽
        return 抽

    def 选择(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "选择")
        lst = _转列表(参[0])
        if not lst:
            _错(I2, 节点, "空列表不能 `选择`")
        return lst[_随机下() % len(lst)]

    def 打乱(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "打乱")
        lst = _转列表(参[0])
        for i in range(len(lst) - 1, 0, -1):
            j = _随机下() % (i + 1)
            lst[i], lst[j] = lst[j], lst[i]
        return None

    return 模块("随机", {
        "设定种子": 内置函数("设定种子", 设定种子),
        "随机整数": 内置函数("随机整数", 随机整数),
        "随机小数": 内置函数("随机小数", 随机小数),
        "选择": 内置函数("选择", 选择),
        "打乱": 内置函数("打乱", 打乱),
    })


_随机初始化()


def _模块系统(I):
    def 参数(I2, 参, 标, 节点):
        return list(I2.程序参数)

    def 环境变量(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 2, "环境变量")
        return os.environ.get(参[0], 参[1] if len(参) > 1 else None)

    def 当前目录(I2, 参, 标, 节点):
        return os.getcwd()

    def 平台(I2, 参, 标, 节点):
        if sys.platform.startswith("win"):
            return "windows"
        if sys.platform == "darwin":
            return "macos"
        return "linux"

    def 执行(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 2, "执行")
        命令 = 参[0]
        if not isinstance(命令, str):
            _错(I2, 节点,
                f"`执行` 要一条文本命令，这里是「{类型名(命令)}」",
                "比如 系统.执行(\"echo hi\")")
        目录 = 参[1] if len(参) > 1 else None
        if 目录 is not None and not isinstance(目录, str):
            _错(I2, 节点, "`执行` 的第二个参数是「在哪个目录跑」，要文本")
        try:
            r = subprocess.run(命令, shell=True, cwd=目录,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as e:
            _错(I2, 节点, f"命令没跑起来：{e}")
        return {
            "退出码": r.returncode,
            "输出": r.stdout.decode("utf-8", "replace"),
            "错误": r.stderr.decode("utf-8", "replace"),
        }

    return 模块("系统", {
        "参数": 内置函数("参数", 参数),
        "环境变量": 内置函数("环境变量", 环境变量),
        "当前目录": 内置函数("当前目录", 当前目录),
        "平台": 内置函数("平台", 平台),
        "执行": 内置函数("执行", 执行),
    })



# ---------------------------------------------------------------- 裸内存（解释器版）
# `构建工程` 里给的是真的 malloc/memcpy；解释器这边用 bytearray 池模拟，
# 同一个程序两边都能跑，行为一致（只是解释器慢）。
import struct as _struct

_内存池 = {}
_下一个址 = [0x10000]


def _内存找(址, 长):
    for 基 in list(_内存池):
        缓 = _内存池[基]
        if 基 <= 址 and 址 + 长 <= 基 + len(缓):
            return 缓, 址 - 基
    return None, 0


def _模块内存(I):
    def 分配(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "分配")
        n = 参[0]
        if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
            _错(I2, 节点, "`分配` 要一个正整数字节数")
        址 = _下一个址[0]
        _下一个址[0] += ((n + 15) // 16 + 1) * 16
        _内存池[址] = bytearray(n)
        return 址

    def 释放(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "释放")
        _内存池.pop(参[0], None)
        return None

    def 读(I2, 节点, 参, 格式, 名):
        _个(I2, 节点, 参, 2, 2, 名)
        长 = _struct.calcsize(格式)
        缓, 偏 = _内存找(参[0] + 参[1], 长)
        if 缓 is None:
            _错(I2, 节点, f"`{名}` 的地址 {参[0]} 不在已分配的内存里",
                "地址要用 内存.分配(n) 拿到的那个整数")
        return _struct.unpack_from(格式, 缓, 偏)[0]

    def 写(I2, 节点, 参, 格式, 名, 整=True):
        _个(I2, 节点, 参, 3, 3, 名)
        长 = _struct.calcsize(格式)
        缓, 偏 = _内存找(参[0] + 参[1], 长)
        if 缓 is None:
            _错(I2, 节点, f"`{名}` 的地址 {参[0] + 参[1]} 不在已分配的内存里")
        值 = 参[2]
        if 整:
            if not isinstance(值, int) or isinstance(值, bool):
                _错(I2, 节点, f"`{名}` 要写整数")
            if 格式.endswith("B"):
                值 &= 0xFF
            elif 格式.endswith("i"):
                值 = ((值 + 2**31) % 2**32) - 2**31
            elif 格式.endswith("q"):
                值 = ((值 + 2**63) % 2**64) - 2**63
        else:
            if not isinstance(值, float) and not isinstance(值, int):
                _错(I2, 节点, f"`{名}` 要写小数")
            值 = float(值)
        _struct.pack_into(格式, 缓, 偏, 值)
        return None

    def 复制(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 3, 3, "复制")
        到, 从, n = 参
        if n <= 0:
            return None
        源, 源偏 = _内存找(从, n)
        目, 目偏 = _内存找(到, n)
        if 源 is None or 目 is None:
            _错(I2, 节点, "`复制` 的地址不在已分配的内存里")
        目[目偏:目偏 + n] = 源[源偏:源偏 + n]
        return None

    def 填(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 3, 3, "填")
        址, 字节, n = 参
        if n <= 0:
            return None
        缓, 偏 = _内存找(址, n)
        if 缓 is None:
            _错(I2, 节点, "`填` 的地址不在已分配的内存里")
        缓[偏:偏 + n] = bytes([字节 & 0xFF]) * n
        return None

    def 比较(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 3, 3, "比较")
        a, b, n = 参
        if n <= 0:
            return 0
        甲, 甲偏 = _内存找(a, n)
        乙, 乙偏 = _内存找(b, n)
        if 甲 is None or 乙 is None:
            _错(I2, 节点, "`比较` 的地址不在已分配的内存里")
        x = bytes(甲[甲偏:甲偏 + n])
        y = bytes(乙[乙偏:乙偏 + n])
        return 0 if x == y else (-1 if x < y else 1)

    return 模块("内存", {
        "分配": 内置函数("分配", 分配),
        "释放": 内置函数("释放", 释放),
        "读1": 内置函数("读1", lambda I2, 参, 标, n:
                        读(I2, n, 参, "<B", "读1")),
        "写1": 内置函数("写1", lambda I2, 参, 标, n:
                        写(I2, n, 参, "<B", "写1")),
        "读4": 内置函数("读4", lambda I2, 参, 标, n:
                        读(I2, n, 参, "<i", "读4")),
        "写4": 内置函数("写4", lambda I2, 参, 标, n:
                        写(I2, n, 参, "<i", "写4")),
        "读8": 内置函数("读8", lambda I2, 参, 标, n:
                        读(I2, n, 参, "<q", "读8")),
        "写8": 内置函数("写8", lambda I2, 参, 标, n:
                        写(I2, n, 参, "<q", "写8")),
        "读双": 内置函数("读双", lambda I2, 参, 标, n:
                         读(I2, n, 参, "<d", "读双")),
        "写双": 内置函数("写双", lambda I2, 参, 标, n:
                         写(I2, n, 参, "<d", "写双", 整=False)),
        "复制": 内置函数("复制", 复制),
        "填": 内置函数("填", 填),
        "比较": 内置函数("比较", 比较),
        "地址差": 内置函数("地址差", lambda I2, 参, 标, n:
                          (参[0] - 参[1])),
    })


def _模块编码(I):
    def 转JSON(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 2, "转JSON")
        美化 = 参[1] if len(参) > 1 else True
        return json.dumps(参[0], ensure_ascii=False,
                          indent=2 if 美化 else None)

    def 解析JSON(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "解析JSON")
        try:
            return json.loads(参[0])
        except json.JSONDecodeError as e:
            _错(I2, 节点, f"JSON 格式有误：{e}")

    def _按型解析(节点, 文, 型名, 要什么):
        try:
            v = json.loads(文)
        except json.JSONDecodeError as e:
            _错(型名, 节点, f"JSON 格式有误：{e}")
        return v

    def 解析为字典(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "解析为字典")
        try:
            v = json.loads(参[0])
        except json.JSONDecodeError as e:
            _错(I2, 节点, f"JSON 格式有误：{e}")
        if not isinstance(v, dict):
            _错(I2, 节点, "JSON 里这一层不是字典")
        return v

    def 解析为列表(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "解析为列表")
        try:
            v = json.loads(参[0])
        except json.JSONDecodeError as e:
            _错(I2, 节点, f"JSON 格式有误：{e}")
        if not isinstance(v, list):
            _错(I2, 节点, "JSON 里这一层不是列表")
        return v

    def 解析为文本(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "解析为文本")
        v = json.loads(参[0])
        if not isinstance(v, str):
            _错(I2, 节点, "JSON 里这一层不是文本")
        return v

    def 解析为整数(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "解析为整数")
        v = json.loads(参[0])
        if isinstance(v, bool) or not isinstance(v, int):
            _错(I2, 节点, "JSON 里这一层不是整数")
        return v

    def 解析为小数(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "解析为小数")
        v = json.loads(参[0])
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            _错(I2, 节点, "JSON 里这一层不是小数")
        return float(v)

    def 解析为布尔(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "解析为布尔")
        v = json.loads(参[0])
        if not isinstance(v, bool):
            _错(I2, 节点, "JSON 里这一层不是布尔")
        return v

    def Base64编码(I2, 参, 标, 节点):
        import base64
        return base64.b64encode(参[0].encode("utf-8")).decode("ascii")

    def Base64解码(I2, 参, 标, 节点):
        import base64
        return base64.b64decode(参[0].encode("ascii")).decode("utf-8")

    def 转字节(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 2, "转字节")
        文 = 参[0]
        if not isinstance(文, str):
            _错(I2, 节点, f"`转字节` 要文本，这里是「{类型名(文)}」")
        编码名 = 参[1] if len(参) > 1 else "utf-8"
        try:
            return list(文.encode(编码名))
        except LookupError:
            _错(I2, 节点, f"没有这个编码：`{编码名}`",
                "常见的有 utf-8 / gbk / ascii")

    def 从字节(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 2, "从字节")
        列 = 参[0]
        if not isinstance(列, list):
            _错(I2, 节点,
                f"`从字节` 要一串字节（列表<整数>），这里是「{类型名(列)}」",
                "字节就是 0~255 的整数组成的列表，比如 [104, 105]")
        缓 = bytearray()
        for i, x in enumerate(列):
            if isinstance(x, bool) or not isinstance(x, int):
                _错(I2, 节点,
                    f"第 {i + 1} 个字节不是整数，是「{类型名(x)}」")
            if x < 0 or x > 255:
                _错(I2, 节点, f"第 {i + 1} 个字节是 {x}，一个字节只能 0~255")
            缓.append(x)
        编码名 = 参[1] if len(参) > 1 else "utf-8"
        try:
            return 缓.decode(编码名)
        except LookupError:
            _错(I2, 节点, f"没有这个编码：`{编码名}`")
        except UnicodeDecodeError:
            _错(I2, 节点, f"这串字节按 `{编码名}` 解不出文本",
                "可能是别的编码，试试 从字节(字节, \"gbk\")")

    def 转十六进制(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "转十六进制")
        if not isinstance(参[0], str):
            _错(I2, 节点, f"`转十六进制` 要文本，这里是「{类型名(参[0])}」")
        return 参[0].encode("utf-8").hex()

    return 模块("编码", {
        "转字节": 内置函数("转字节", 转字节),
        "从字节": 内置函数("从字节", 从字节),
        "转十六进制": 内置函数("转十六进制", 转十六进制),
        "转JSON": 内置函数("转JSON", 转JSON),
        "解析JSON": 内置函数("解析JSON", 解析JSON),
        "解析为字典": 内置函数("解析为字典", 解析为字典),
        "解析为列表": 内置函数("解析为列表", 解析为列表),
        "解析为文本": 内置函数("解析为文本", 解析为文本),
        "解析为整数": 内置函数("解析为整数", 解析为整数),
        "解析为小数": 内置函数("解析为小数", 解析为小数),
        "解析为布尔": 内置函数("解析为布尔", 解析为布尔),
        "Base64编码": 内置函数("Base64编码", Base64编码),
        "Base64解码": 内置函数("Base64解码", Base64解码),
    })


def _模块正则(I):
    def 查找(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 2, "查找")
        m = re.search(参[0], 参[1])
        return m.group(0) if m else ""

    def 查找全部(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 2, "查找全部")
        # 一律给「整段匹配」：和原生后端一致（re.findall 有分组时会只给分组，太坑）
        return [m.group(0) for m in re.finditer(参[0], 参[1])]

    def 替换(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 3, 3, "替换")
        return re.sub(参[0], 参[1], 参[2])

    def 分割(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 2, "分割")
        return re.split(参[0], 参[1])

    def 匹配(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 2, "匹配")
        return re.fullmatch(参[0], 参[1]) is not None

    return 模块("正则", {
        "查找": 内置函数("查找", 查找),
        "查找全部": 内置函数("查找全部", 查找全部),
        "替换": 内置函数("替换", 替换),
        "分割": 内置函数("分割", 分割),
        "匹配": 内置函数("匹配", 匹配),
    })


def _模块界面(I):
    from .界面 import _模块界面 as 造
    return 造(I)


def _模块网络(I):
    from .网络 import _模块网络 as 造
    return 造(I)




def _模块智能(I):
    from .智能 import _模块智能 as 造
    return 造(I)


def _模块并发(I):
    from .并发 import _模块并发 as 造
    return 造(I)


def _模块数据库(I):
    from .数据库 import _模块数据库 as 造
    return 造(I)


def _模块服务(I):
    from .服务 import _模块服务 as 造
    return 造(I)


def _模块图像(I):
    from .媒体 import _模块图像 as 造
    return 造(I)


def _模块游戏(I):
    from .游戏 import _模块游戏 as 造
    return 造(I)


def _模块声音(I):
    from .媒体 import _模块声音 as 造
    return 造(I)


标准库 = {
    "时间": _模块时间,
    "文件": _模块文件,
    "数学": _模块数学,
    "随机": _模块随机,
    "系统": _模块系统,
    "编码": _模块编码,
    "正则": _模块正则,
    "界面": _模块界面,
    "网络": _模块网络,
    "并发": _模块并发,
    "数据库": _模块数据库,
    "服务": _模块服务,
    "内存": _模块内存,
    "图像": _模块图像,
    "游戏": _模块游戏,
    "声音": _模块声音,
    "智能": _模块智能,
}


# ---------------------------------------------------------------- 全局环境

def 建立全局(解释器):
    表 = {
        "显示": _显示, "输出": _显示, "打印": _显示,
        "输入": _输入, "输入整数": _输入整数, "输入小数": _输入小数,
        "输入是否": _输入是否,
        "长度": _长度, "类型": _类型,
        "整数": _整数, "小数": _小数, "文本": _文本, "布尔": _布尔,
        "试转整数": _试转整数, "试转小数": _试转小数,
        "绝对值": _绝对值, "取整": _取整,
        "向下取整": _向下取整, "向上取整": _向上取整, "四舍五入": _四舍五入,
        "最小": _最小, "最大": _最大, "求和": _求和, "平均": _平均,
        "位与": _位与, "位或": _位或, "位异或": _位异或,
        "左移": _左移, "右移": _右移, "取反": _取反,
        "位计数": _位计数, "前导零": _前导零, "尾零": _尾零,
        "字节翻转": _字节翻转,
        "周期计数": _周期计数, "厂商串": _厂商串,
        "并行求和": _并行求和, "并行最大": _并行最大, "并行最小": _并行最小,
        "列表": _列表, "元组": _元组, "字典": _字典, "集合": _集合,
        "区间": _区间, "带序号": _带序号,
        "映射": _映射, "筛选": _筛选, "归约": _归约,
        "排序": _排序, "反转": _反转, "连接": _连接,
        "是否空": _是否空, "同一": _同一, "兜底": _兜底, "检视": _检视,
        "断言": _断言, "退出": _退出, "完成": _完成,
    }
    环境表 = {}
    for 名, f in 表.items():
        环境表[名] = 内置函数(名, f)
    return 环境表
