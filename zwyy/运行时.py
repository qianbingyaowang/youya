# -*- coding: utf-8 -*-
"""幼雅 解释器（树遍历）

结构：
  环境        —— 变量作用域链，支持「隐式自身」（方法内直接访问字段）
  解释器      —— 语句/表达式求值、函数与类的调用、错误定位

性能说明：这是**主解释器**（随版本持续优化，0.12 起做了槽位化，
语句分派走预编译的处理表），设计上仍优先「跑得对 + 错误信息好看」；
要速度就用 C 后端：`幼雅 构建 文件.zwyy`（`构建工程` 文件默认 -O3）。
"""

import contextlib
import sys
import types

from . import 内置 as B
from .错误 import 幼雅错误, 运行错误, 名称错误, 类型错误, 断言失败
from .词法 import 内嵌语言
from .值 import (内置函数, 幼雅函数, 幼雅类, 实例, 模块, 缓冲,
                 幼雅异常对象, 用户抛出, 返回信号, 跳出信号, 继续信号,
                 类型名, 检视, 枚举类型, 枚举值, 外部对象, 槽池, 新元素)


# ------------------------------------------------- `py` 块的值桥（双向）

def _py转值(值):
    """Python 值 -> 幼雅值：容器递归转，剩下的包成外部对象。"""
    if 值 is None or isinstance(值, (bool, int, float, str)):
        return 值
    if isinstance(值, list):
        return [_py转值(x) for x in 值]
    if isinstance(值, tuple):
        return tuple(_py转值(x) for x in 值)
    if isinstance(值, set):
        return {_py转值(x) for x in 值}
    if isinstance(值, dict):
        return {_py转值(k): _py转值(v) for k, v in 值.items()}
    if isinstance(值, (实例, 幼雅函数, 内置函数, 模块, 枚举值, 外部对象)):
        return 值
    return 外部对象(值)


def _值转py(值):
    """幼雅值 -> Python 值：外部对象剥壳，其余原生类型直接过。"""
    if isinstance(值, 外部对象):
        return 值.值
    return 值


class _输出桥:
    """把 `py` 块里 Python 的 print 接到幼雅自己的输出流上（测试要能逐字比对）。

    关键：必须「写到就刷出来」。管道 / IDE / 重定向下真实 stdout 是块缓冲，
    如果这里只 write 不 flush，`py` 块里 print 完再 sleep 就会一条都看不到，
    最后一次性倒出来 —— 0.12.5 修的就是这个。
    """

    def __init__(self, 流):
        self.流 = 流

    def write(self, 文本):
        self.流.write(文本)
        if "\n" in 文本:
            try:
                self.流.flush()
            except Exception:            # noqa: BLE001 —— 流已关就别拦着程序
                pass
        return len(文本)

    def flush(self):
        try:
            self.流.flush()
        except Exception:                # noqa: BLE001
            pass

    def isatty(self):
        return getattr(self.流, "isatty", lambda: False)()

    @property
    def encoding(self):
        return getattr(self.流, "encoding", "utf-8")

    @property
    def buffer(self):
        return getattr(self.流, "buffer", None)




# ---------------------------------------------------------------- 环境

class 环境:
    """一层作用域。

    `是函数` 区分「函数体」和「块体（循环/如果/匹配的子环境）」：
    块体只是为了让遍历变量、解构的名字不污染外层，赋值仍应穿透到外层；
    函数体是硬边界，赋值落在这里就是局部变量，绝不改别人的同名变量。
    """

    __slots__ = ("变量", "常量集", "父", "自身实例", "是函数")

    def __init__(self, 父=None, 自身实例=None, 是函数=False):
        self.变量 = {}
        self.常量集 = set()
        self.父 = 父
        self.自身实例 = 自身实例
        self.是函数 = 是函数

    def 定义(self, 名, 值, 只读=False):
        self.变量[名] = 值
        if 只读:
            self.常量集.add(名)

    def 找(self, 名):
        env = self
        while env is not None:
            if 名 in env.变量:
                return env.变量[名]
            env = env.父
        # 隐式自身：方法里可以直接写字段名，也能直接写 `自身`
        if 名 == "自身":
            自身 = self.找自身()
            if 自身 is not None:
                return 自身
        env = self
        while env is not None:
            if env.自身实例 is not None and 名 in env.自身实例.字段:
                return env.自身实例.字段[名]
            env = env.父
        return _未找到

    def 找环境(self, 名):
        env = self
        while env is not None:
            if 名 in env.变量:
                return env
            env = env.父
        return None

    def 可见(self):
        """本作用域链上目前看得到的变量（近的覆盖远的）。"""
        出 = {}
        env = self
        while env is not None:
            for 名, 值 in env.变量.items():
                出.setdefault(名, 值)
            env = env.父
        return 出

    def 找自身(self):
        env = self
        while env is not None:
            if env.自身实例 is not None:
                return env.自身实例
            env = env.父
        return None

    def 赋值(self, 名, 值):
        """赋值即声明，但**绝不跨函数边界**往上写。

        规则的准确说法（0.12.19 起）：

        - 顺着作用域链往上找，找到已有这个变量的**最近**一层就写它；
        - 一路上碰到「函数体」这层边界还没找到 → 就在这层新开一个局部变量；
        - 走到链尾（全局）还是没有 → 声明在全局。

        这么定是因为块体（循环/如果）也在链上：顶层的
        `循环 i ＜ 3： i += 1` 必须改到顶层那个 `i`，不能另起一个；
        而函数里的 `i = 0` 必须是局部，哪怕顶层正好也有个 `i`。
        0.12.19 之前这里一路往上改到底，于是模块里一句局部 `配 = 假`
        把调用方的全局 `配` 改成了布尔——那是个真漏洞，这里是修复点。
        """
        env = self
        while env is not None:
            if 名 in env.变量:
                if 名 in env.常量集:
                    raise _只读(名)
                env.变量[名] = 值
                return
            if env.自身实例 is not None and 名 in env.自身实例.字段:
                env.自身实例.字段[名] = 值
                return
            if env.是函数:
                break
            env = env.父
        if env is None:
            # 链上没有函数边界也没找到：写最外层（全局）——顶层赋值即声明
            env = self
            顶 = self
            while 顶.父 is not None:
                顶 = 顶.父
            env = 顶
        env.变量[名] = 值


import os as _os
不快译 = bool(_os.environ.get("ZWYY_NO_FAST"))
# 快译结果缓存的上限：条目强引用语句列表，不封顶就会在常驻服务里一直长。
快译表上限 = 4096


class _未找到哨兵:
    pass


_未找到 = _未找到哨兵()


class _只读(Exception):
    def __init__(self, 名):
        self.名 = 名


# ---------------------------------------------------------------- 构造器

class 构造器:
    __slots__ = ("类", "已有实例")

    def __init__(self, 类, 已有实例=None):
        self.类 = 类
        self.已有实例 = 已有实例


# ---------------------------------------------------------------- 解释器

class 解释器:
    def __init__(self, 文件="", 输出流=None, 错误流=None, 程序参数=None):
        self.文件 = 文件
        self.行列表 = []
        self.全局 = 环境()
        for 名, f in B.建立全局(self).items():
            self.全局.定义(名, f)
        self.输出流 = 输出流 or sys.stdout
        self.错误流 = 错误流 or sys.stderr
        self.程序参数 = 程序参数 or []
        self.调用栈 = []
        self.延迟栈 = [[]]
        self.缓冲栈 = []
        self.提示 = []
        self.调试器 = None
        self.快译表 = {}          # id(语句列表) -> (语句列表, 闭包们 | None)
        self.结构表 = {}          # 结构名 -> 幼雅类（是结构=True）

    # ------------------------------------------------------------ 工具

    def 取行(self, 行, 文件=None):
        文件 = 文件 or self.文件
        if 文件 != self.文件:              # 模块里的代码：去模块源码里找
            from .模块合并 import 取模块行
            return 取模块行(文件, 行)
        if 1 <= 行 <= len(self.行列表):
            return self.行列表[行 - 1]
        return ""

    def 运行错(self, 消息, 节点=None, 提示="", 类别=运行错误):
        行 = getattr(节点, "行", 0) if 节点 else 0
        列 = getattr(节点, "列", 0) if 节点 else 0
        文件 = getattr(节点, "文件", None) or self.文件
        if self.调用栈:
            段 = []
            for 名, 起行 in reversed(self.调用栈):
                段.append(f"{名}()" + (f"第{起行}行调用" if 起行 else ""))
            提示 = (提示 + "\n" if 提示 else "") + "调用链：" + " ← ".join(段)
        raise 类别(消息, 行, 列, 文件, self.取行(行, 文件), 提示)

    def 抛出(self, _I, 节点, 消息):
        """供内置 断言 使用。"""
        raise 用户抛出(幼雅异常对象(
            消息, "断言错误",
            f"{getattr(节点, '文件', None) or self.文件}:{节点.行}:{节点.列}"
            if 节点 else "",
        ))

    def 输出(self, 文本):
        # 逐条显示：控制台本来行缓冲，走管道/IDE 捕获时必须自己刷，
        # 否则「显示 + 时间.延时」会攒到最后一起冒出来。
        self.输出流.write(文本 + "\n")
        if not getattr(self.输出流, "line_buffering", False):
            try:
                self.输出流.flush()
            except Exception:            # noqa: BLE001
                pass

    def 输出_raw(self, 文本):
        self.输出流.write(文本)
        self.输出流.flush()

    def 转显示(self, v):
        if isinstance(v, str):
            return v
        if isinstance(v, bool):
            return "真" if v else "假"
        if v is None:
            return "空"
        if isinstance(v, float):
            # 这里原来先算 int(v) 再比：inf 会抛 OverflowError，nan 会抛 ValueError，
            # 两个都不在任何 try 里，于是 `显示 小数("inf")` 直接吐一段 Python traceback——
            # 恰好击穿「报错必须说人话」这条最紧的承诺。先把两种非有限值挑出来。
            if v != v:                                  # NaN：自己不等于自己
                return "非数"
            if v == float("inf"):
                return "无穷大"
            if v == float("-inf"):
                return "负无穷大"
            if v == int(v) and abs(v) < 1e16:
                return f"{v:.1f}"
            return repr(v)
        return 检视(v)

    def 型名(self, v):
        """给原生模块（`界面` / `网络`）用的类型名，报错时说人话。"""
        return 类型名(v)

    def 转列表(self, v):
        """把列表 / 元组 / 缓冲取成 Python 列表；别的返回 None（当空用）。"""
        if isinstance(v, list):
            return list(v)
        if isinstance(v, tuple):
            return list(v)
        if isinstance(v, 缓冲):
            return [v.完成()]
        return None

    def 要布尔(self, v, 节点=None):
        if isinstance(v, bool):
            return v
        self.运行错(
            f"条件必须是「布尔」，这里是「{类型名(v)}」（{检视(v)}）",
            节点,
            "幼雅不接受真值判断：不要写 `循环 列表：`，要写 `循环 长度(列表) > 0：`",
            类型错误,
        )

    def 相等(self, a, b):
        if isinstance(a, bool) != isinstance(b, bool):
            if isinstance(a, (int, float)) and isinstance(b, (int, float)):
                return a == b
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return a == b
        if type(a) is not type(b):
            return False
        return a == b

    def 格式(self, 值, 格式, 节点):
        文本 = self.转显示(值)
        if not 格式:
            return 文本
        格式 = 格式.strip()
        小 = 格式.replace(" ", "")
        try:
            if 小 in ("整数", "无小数"):
                return str(int(值))
            if 小 in ("两位小数", "两位"):
                return f"{float(值):.2f}"
            if 小 in ("三位小数", "三位"):
                return f"{float(值):.3f}"
            if 小 in ("四位小数", "四位"):
                return f"{float(值):.4f}"
            if 小 == "千分位":
                return f"{值:,}" if not isinstance(值, float) else f"{值:,.2f}"
            if 小 in ("百分比", "百分之"):
                return f"{float(值):.0%}"
            if 小.startswith("右对齐") or 小.startswith("右"):
                宽 = int("".join(ch for ch in 小 if ch.isdigit()) or "0")
                return 文本.rjust(宽)
            if 小.startswith("左对齐") or 小.startswith("左"):
                宽 = int("".join(ch for ch in 小 if ch.isdigit()) or "0")
                return 文本.ljust(宽)
        except (ValueError, TypeError):
            self.运行错(f"值 {检视(值)} 无法按「{格式}」格式化", 节点,
                        "可用格式：整数 / 两位小数 / 三位小数 / 千分位 / 百分比 / 右对齐N / 左对齐N")
        self.运行错(f"不认识的格式词「{格式}」", 节点,
                    "可用格式：整数 / 两位小数 / 三位小数 / 千分位 / 百分比 / 右对齐N / 左对齐N")

    # ------------------------------------------------------------ 程序

    def 执行程序(self, 树):
        try:
            self.执行块(树.语句, self.全局)
        finally:
            self._跑延迟(self.延迟栈[-1])
            self.延迟栈[-1] = []

    def 执行块(self, 语句列表, 环境_):
        # 快路：同一块语句被反复执行（循环体）时，走编好的闭包，不再逐节点分派
        if self.调试器 is None and len(语句列表) > 1:
            快 = self._快块(语句列表, True)
            if 快 is not None:
                for f in 快:
                    f(环境_)
                return
        for s in 语句列表:
            self.执行语句(s, 环境_)

    def _快块(self, 语句列表, 允许降级=False):
        if 不快译:
            return None
        键 = (id(语句列表), 允许降级)
        记 = self.快译表.get(键)
        if 记 is not None and 记[0] is 语句列表:
            return 记[1]
        from .快译 import 编译块
        try:
            出 = 编译块(self, 语句列表, 允许降级)
        except Exception as 错:          # noqa: BLE001 —— 快译编不出来就退回树遍历
            # 降级本身是设计内的，但一声不响会让人以为快译在生效。ZY_DEBUG=1 时说出来。
            import os
            if os.environ.get("ZY_DEBUG"):
                print(f"[幼雅·快译] 这段退回解释：{type(错).__name__}: {错}",
                      file=sys.stderr)
            出 = None
        # 每个条目都强引用着语句列表，所以这些列表永远不会被回收；常驻服务里跑到
        # 几十万次请求，表就只增不减。给个上限：满了整张清掉——下一次进来重新编译一遍
        # 只是慢一点，结果不会错。
        if len(self.快译表) >= 快译表上限:
            self.快译表.clear()
        self.快译表[键] = (语句列表, 出)
        return 出

    def 取值快(self, 名, e, 环境_):
        """标识符求值的常走路径：先在作用域链上直接找，找不到再走完整逻辑。"""
        v = 环境_.找(名)
        if v is not _未找到:
            return v
        return self.求值(e, 环境_)

    # 收尾阶段的错不能凭空消失（0.12.41）：以前 `延迟` 块里出错、`使用` 关闭资源
    # 出错都是一句 `except Exception: pass`，程序看着正常，其实有事没做完。
    # 现在延迟块的错一律报到 stderr（带 `[幼雅·延迟]` 前缀，不影响退出码）；
    # 关闭资源时的错只在 ZY_DEBUG=1 时打，避免「重复关闭」这类无害异常刷屏。
    def _跑延迟(self, 列表):
        for 体, 环境_ in reversed(列表):
            try:
                self.执行块(体, 环境_)
            except Exception as 错:      # noqa: BLE001
                if isinstance(错, (返回信号, 跳出信号, 继续信号)):
                    continue
                print(f"[幼雅·延迟] 延迟块里的错误：{错}", file=sys.stderr)
        列表.clear()

    # ------------------------------------------------------------ 语句

    def 执行语句(self, s, 环境_):
        种 = s.种类
        if self.调试器 is not None:
            self.调试器.到语句(self, s, 环境_)

        if 种 == "表达式语句":
            self.求值(s.值, 环境_)
            return

        if 种 == "显示":
            值 = s.值
            if 值 is None:
                self.输出("")
            else:
                self.输出(self.转显示(self.求值(值, 环境_)))
            return

        if 种 == "产出":
            from . import 并发 as _并发
            值 = self.求值(s.值, 环境_) if s.值 is not None else None
            _并发.执行产出(self, s, 值)
            return

        if 种 == "帮助":
            from . import 帮助 as _帮助
            if s.目标 is None:
                self.输出(_帮助.总览.rstrip("\n"))
            else:
                self.输出(_帮助.渲染全部(s.目标))
            return

        if 种 == "赋值标注":
            类型 = getattr(s, "类型", "") or ""
            v = (self._默认值(类型)
                 if s.值 is None else self.求值(s.值, 环境_))
            if (类型.startswith("数组<") or 类型.startswith("数组〈")) \
                    and isinstance(v, list):
                # `数组<整数, 5> 表 = [1, 2, 3]`：不够的格子按零值补齐，
                # 免得同一个数组在解释器里 3 长、在原生里 5 长。
                零 = self._默认值(类型)
                if len(v) < len(零):
                    v = list(v) + 零[len(v):]
            环境_.赋值(s.名, self._值化(v))
            return

        if 种 == "赋值":
            return self._赋值(s, 环境_)

        if 种 == "解构赋值":
            值 = self.求值(s.值, 环境_)
            if isinstance(值, (list, tuple)):
                项 = list(值)
            else:
                self.运行错("解构赋值的右边必须是列表或元组", s,
                            "写法：甲, 乙 = 〈1，2〉")
            if len(项) != len(s.目标):
                self.运行错(
                    f"左边有 {len(s.目标)} 个名字，右边有 {len(项)} 个值", s)
            for 目标, v in zip(s.目标, 项):
                if 目标.种类 != "标识符":
                    self.运行错("解构赋值左边只能是名字", s)
                环境_.赋值(目标.名, v)
            return

        if 种 == "自增":
            目标 = s.目标
            if 目标.种类 != "标识符":
                self.运行错("`++` / `--` 只能用在变量上", s)
            旧 = 环境_.找(目标.名)
            if 旧 is _未找到:
                self.运行错(f"未定义的变量 `{目标.名}`", s, 类别=名称错误)
            if not isinstance(旧, (int, float)) or isinstance(旧, bool):
                self.运行错(f"`{目标.名}` 是「{类型名(旧)}」，不能自增", s)
            环境_.赋值(目标.名, 旧 + s.增量)
            return

        if 种 == "常量定义":
            值 = self.求值(s.值, 环境_)
            环境_.定义(s.名, 值, 只读=True)
            return

        if 种 == "预声明":
            # 文件级承诺，只在语法层起作用；跑到这里什么都不用做
            return

        if 种 == "构建工程":
            # 文件级口径：管的是编译目标（类型要严、禁 py 块），运行行为不变
            return

        if 种 == "特殊声明":
            # 只是把报错口径切成「教小孩」，运行行为一点不变
            return

        if 种 == "如果":
            for 条件, 体 in s.分支:
                if self.要布尔(self.求值(条件, 环境_), 条件):
                    self.执行块(体, 环境_)
                    return
            if s.否则 is not None:
                self.执行块(s.否则, 环境_)
            return

        if 种 == "循环":
            条件 = s.条件
            while True:
                if 条件 is not None:
                    if not self.要布尔(self.求值(条件, 环境_), 条件):
                        break
                子 = 环境(父=环境_)
                try:
                    self.执行块(s.体, 子)
                except 继续信号:
                    continue
                except 跳出信号:
                    break
            return

        if 种 == "py块":
            self._跑py块(s, 环境_)
            return

        if 种 == "c块":
            self.运行错(
                "`c` 块只能构建（Ctrl+B / `幼雅 构建`）后运行",
                s,
                "解释器跑不了 C；要快就在 `c` 块里写 C 再构建，"
                "只想马上看效果就改用幼雅写法或 `py` 块")
            return

        if 种 in ("遍历", "并行遍历"):
            # `并行 遍历` 在解释器里按普通遍历顺序跑一遍：
            # 结果必须和原生多核版一致，所以不能改语义（累加顺序都不动）。
            序列 = self.求值(s.可迭代, 环境_)
            项列表 = self._可遍历(序列, s)
            for 项 in 项列表:
                子 = 环境(父=环境_)
                子.定义(s.变量, 项)
                try:
                    self.执行块(s.体, 子)
                except 继续信号:
                    continue
                except 跳出信号:
                    break
            return

        if 种 == "定义":
            f = 幼雅函数(s.名, s.参数, s.体, 环境_, self.文件, s.行,
                        s.返回类型)
            环境_.定义(s.名, f)
            return

        if 种 == "返回":
            值 = self.求值(s.值, 环境_) if s.值 is not None else None
            raise 返回信号(值)

        if 种 == "跳出":
            raise 跳出信号()

        if 种 == "继续":
            raise 继续信号()

        if 种 == "类":
            return self._定义类(s, 环境_)

        if 种 == "结构":
            return self._定义结构(s, 环境_)

        if 种 == "枚举":
            return self._定义枚举(s, 环境_)

        if 种 == "匹配":
            return self._执行匹配(s, 环境_)

        if 种 == "协议":
            return      # 协议只在类型检查阶段有意义

        if 种 == "串":
            # 解析期的糖把一条语句拆成几条时用（例如 使用）
            self.执行块(s.语句, 环境_)
            return

        if 种 == "试错":
            return self._试错(s, 环境_)

        if 种 == "抛出":
            值 = self.求值(s.值, 环境_)
            if isinstance(值, 幼雅异常对象):
                raise 用户抛出(值)
            raise 用户抛出(幼雅异常对象(
                self.转显示(值), "用户错误",
                f"{self.文件}:{s.行}:{s.列}"))

        if 种 == "重抛":
            当前 = getattr(self, "_当前异常", None)
            if 当前 is None:
                self.运行错("`重抛` 只能写在 `错误返回` 块里", s)
            raise 用户抛出(当前)

        if 种 == "断言":
            if not self.要布尔(self.求值(s.条件, 环境_), s.条件):
                消息 = "断言失败" if s.消息 is None else \
                    self.转显示(self.求值(s.消息, 环境_))
                raise 断言失败(消息, s.行, s.列, self.文件, self.取行(s.行),
                              "这一行上的条件本应成立")
            return

        if 种 == "导入":
            模块 = self._取模块(s.模块, s)
            环境_.定义(s.别名 or s.模块, 模块)
            return

        if 种 == "从导入":
            模块 = self._取模块(s.模块, s)
            for 名, 别 in s.名字:
                if 名 not in 模块.成员:
                    self.运行错(
                        f"模块 `{s.模块}` 里没有 `{名}`", s,
                        "可用成员：" + "、".join(sorted(模块.成员)))
                环境_.定义(别 or 名, 模块.成员[名])
            return

        if 种 == "构建":
            缓 = 缓冲()
            环境_.定义(s.名, 缓)
            self.缓冲栈.append(缓)
            try:
                self.执行块(s.体, 环境_)
            finally:
                self.缓冲栈.pop()
                # 构建块结束后，这个名字本身就变成拼好的文本
                环境_.赋值(s.名, 缓.完成())
            return

        if 种 == "写入":
            值 = self.求值(s.值, 环境_)
            if not self.缓冲栈:
                self.运行错("`写入` 只能写在 `构建` 块里面", s,
                            "写法：构建 文本： … 写入 … ")
            self.缓冲栈[-1].写入(self.转显示(值))
            return

        if 种 == "完成":
            if not self.缓冲栈:
                self.运行错("`完成` 只能写在 `构建` 块里面", s)
            值 = self.缓冲栈[-1].完成()
            if 环境_ is not None:
                pass
            return 值

        if 种 == "延迟":
            self.延迟栈[-1].append((s.体, 环境_))
            return

        if 种 == "使用":
            资源 = self.求值(s.值, 环境_)
            环境_.定义(s.变量, 资源)
            try:
                self.执行块(s.体, 环境_)
            finally:
                self._关闭(资源, s)
            return

        if 种 == "汇编块":
            # 内联汇编只对原生版有意义（原样塞进 C，交给 gcc 汇编器）。
            # 解释器里没有 CPU 寄存器这回事，直接跳过——同一份程序两边都能跑。
            return

        self.运行错(f"未知语句类型 {种}", s)

    def _关闭(self, 资源, 节点):
        关闭 = None
        if hasattr(资源, "关闭"):
            关闭 = 资源.关闭
        elif hasattr(资源, "close"):
            关闭 = 资源.close
        if 关闭 is None:
            return
        try:
            if isinstance(关闭, 内置函数):
                关闭.函数(self, [], {}, 节点)
            else:
                关闭()
        except Exception as 错:          # noqa: BLE001
            import os
            if os.environ.get("ZY_DEBUG"):
                print(f"[幼雅·关闭] {错}", file=sys.stderr)

    def _跑py块(self, s, 环境_):
        """`声明` + `py … end`：整段交给 Python 跑，变量按桥指令双向搬。

        桥指令（写在块里，执行前已被摘掉）：
            导入幼雅 a, b      只把这些名字带进块里
            导入幼雅 全局      全部可见变量都带进来（不写也是这个行为）
            导出幼雅 x         只把 x 带回幼雅（不写就是「块里新建的全带回来」）
        """
        语言 = getattr(s, "语言", "py")
        # 儿童模式加固（用户要求，2026-12-29）：`py … end` 是「整段交给 Python 跑」，
        # 等于把所有拦截都绕过去（读文件、开套接字、调系统命令都行）。幼儿档（8–12）
        # 一律不放开；少年档保留（13–17 自己要接 Python 是正常需求，且是文档写过的
        # 行为），要写 py 段也可以先写 `特殊声明 少年`。
        from .错误 import 教学模式 as _档
        from .教学 import 允许py段 as _放行
        if (_档 or "") == "幼儿" and not _放行():
            self.运行错(
                f"`{语言}` 段在幼儿档里先不开放",
                s,
                "幼儿档写自己的话就好：显示、如果、循环、定义，够用。"
                "`py` 段是整段交给另一门语言跑，能做的事比这一档允许的多，"
                "所以先收着。两条路：把第 1 行改成 `特殊声明 少年`；或者大人陪着，"
                "在命令后面加 `--允许py`（只这一次放行，不加就一直收着）。")
        if 语言 != "py":
            self.运行错(
                f"内嵌语言 `{语言}` 还没有接上引擎", s,
                "现在只有 `py`。桥指令（导入幼雅 / 导出幼雅）是通用的，"
                "等接上新引擎，同一套写法照样能用")

        缓存 = getattr(self, "_py缓存", None)
        if 缓存 is None:
            缓存 = self._py缓存 = {}
        # 0.12.44：缓存键从 id(s) 换成「语言 + 块内容」。id() 是对象地址，
        # 节点被回收后新对象可能复用同一个地址，旧码会被错认成新块的编译结果。
        键 = (语言, s.源)
        码 = 缓存.get(键)
        if 码 is None:
            位置 = f"{self.文件} 第{s.行}行的 {语言} 块"
            try:
                码 = compile(s.源, 位置, "exec")
            except SyntaxError as e:
                行内 = (e.text or "").strip()
                self.运行错(
                    f"`{语言}` 块里的 {内嵌语言.get(语言, 语言)} 语法错了：{e.msg}", s,
                    f"块内第 {e.lineno} 行：{行内}" if 行内 else
                    "整段必须是能直接喂给目标的代码")
            缓存[键] = 码

        导入 = getattr(s, "导入", None)
        导出 = getattr(s, "导出", None)

        全局 = {"__name__": "__幼雅_py__", "__builtins__": __builtins__}
        旧 = 环境_.可见()
        if 导入 is None or 导入 == "全部":
            要导 = list(旧.keys())
        else:
            要导 = list(导入)
            缺 = [名 for 名 in 要导 if 名 not in 旧]
            if 缺:
                self.运行错(
                    f"`导入幼雅` 里写了 `{缺[0]}`，可幼雅这边没有这个名字", s,
                    "先在上面用普通幼雅代码定义它；或者写 `导入幼雅 全局`，"
                    "把当前看得见的变量全部带进来")
        for 名 in 要导:
            全局[名] = _值转py(旧[名])

        try:
            with contextlib.redirect_stdout(_输出桥(self.输出流)):
                exec(码, 全局)
        except 幼雅错误:
            raise
        except SystemExit:
            raise
        except KeyboardInterrupt:
            raise                     # Ctrl+C 是用户按的，不能包装成「程序出错」
        except BaseException as e:
            self.运行错(
                f"`{语言}` 块里抛出了 {type(e).__name__}：{e}", s,
                "这是目标语言那边的报错；把这段先单独拿出去跑一遍，"
                "或者只看这段内部的逻辑")

        def 搬不动(值):
            return isinstance(值, (types.ModuleType, types.FunctionType,
                                   types.BuiltinFunctionType, types.MethodType,
                                   type))

        if 导出 is None or 导出 == "全部":
            候选 = [名 for 名, 值 in 全局.items()
                    if not 名.startswith("_") and 名 not in ("__name__", "__builtins__")
                    and not 搬不动(值)]
        else:
            候选 = list(导出)
            for 名 in 候选:
                if 名 not in 全局:
                    self.运行错(
                        f"`导出幼雅` 要带 `{名}` 回来，可块里没有这个名字", s,
                        "`导出幼雅` 列的是块里跑出来的名字；检查拼写，"
                        "或者写 `导出幼雅 全局` 把块里新建的全部带回来")
                if 搬不动(全局[名]):
                    self.运行错(
                        f"`{名}` 是 {type(全局[名]).__name__}，搬不回幼雅", s,
                        "模块 / 函数 / 类不能过桥；要带回来就只带数据（数字、文本、"
                        "列表、字典这些）")

        for 名 in 候选:
            新值 = _py转值(全局[名])
            所属 = 环境_.找环境(名)
            if 所属 is not None:
                try:
                    所属.赋值(名, 新值)
                except _只读:
                    # 0.12.57：块里**没动**这个名字（值还是原来那个），就不算改常量。
                    # 以前一律报「是常量，改不了」：`导入 九九表` 这种把模块成员摊平成
                    # 常量的库，一写 py 段就被这句话拦住，明明块里只用了别的名字。
                    try:
                        原值 = 旧.get(名)
                    except Exception:              # noqa: BLE001
                        原值 = None
                    if 名 in 旧 and 原值 == 新值:
                        continue
                    self.运行错(f"`{名}` 是常量，`{语言}` 块改不了它", s,
                                "常量用 `常` / `常量` 声明，只读")
            else:
                环境_.定义(名, 新值)

    def _可遍历(self, 值, 节点, 深=0):
        if isinstance(值, (list, tuple, str, set)):
            return 值
        if isinstance(值, dict):
            return list(值.keys())
        if isinstance(值, 模块):
            return list(值.成员.keys())
        from .并发 import 协程对象, 取下一个
        if isinstance(值, 协程对象):
            # 遍历 协 中 值 —— 边推边取，协程产一个这边收一个
            def _迭代():
                while True:
                    v, 完 = 取下一个(值)
                    if 完:
                        return
                    yield v
            return _迭代()
        if isinstance(值, 实例):
            if 深 > 8:
                self.运行错(f"「{值.类.名}.每个」返回的东西又能遍历、"
                            "一直循环下去了", 节点,
                            "`每个()` 要返回真正的容器，别返回自己")
            for 名 in ("每个", "迭代"):
                方法, 定义类 = 值.类.找方法(名)
                if 方法 is not None:
                    内 = self._绑定方法(值, 方法, 定义类)
                    结果 = self.调用值(内, [], {}, 节点)
                    return self._可遍历(结果, 节点, 深 + 1)
            self.运行错(f"「{值.类.名}」不能用来遍历", 节点,
                        f"给类加一个 `每个()` 方法，返回列表/元组/集合/"
                        f"字典/文本；这样 `遍历 {值.类.名} 中 x` 就能用")
        # 标准库句柄（文件流、数据库游标这类 Python 侧对象）：
        # 只要它自己带 `每个()`，就当成容器用
        每个 = getattr(值, "每个", None)
        if callable(每个):
            if 深 > 8:
                self.运行错(f"「{类型名(值)}.每个」返回的东西又能遍历、"
                            "一直循环下去了", 节点,
                            "`每个()` 要返回真正的容器，别返回自己")
            return self._可遍历(每个(), 节点, 深 + 1)
        self.运行错(f"「{类型名(值)}」不能用来遍历", 节点,
                    "能遍历的：列表、元组、文本、字典（遍历键）、集合")

    def _默认值(self, 类型名):
        """没写初值时按类型给零值。数组就是定长、全零。"""
        名 = (类型名 or "").strip()
        if 名.startswith("池<") or 名.startswith("池〈"):
            内 = 名[2:-1]
            段 = 内.split("，") if "，" in 内 else 内.split(",")
            if len(段) == 2:
                try:
                    容 = int(段[1].strip())
                except ValueError:
                    容 = 0
                元素名 = 段[0].strip()
                模板 = self._默认值(元素名)
                if 容 > 0 and isinstance(模板, 实例):
                    return 槽池(容, 元素名, 模板)
            return 0
        结构 = getattr(self, "结构表", {}).get(名)
        if 结构 is not None:
            新 = 实例(结构)
            新.字段 = {k: self._值化(v) for k, v in 结构.默认值.items()}
            return 新
        if 名.startswith("数组<") or 名.startswith("数组〈"):
            内 = 名[3:-1]
            段 = 内.split("，") if "，" in 内 else 内.split(",")
            try:
                长 = int(段[1].strip()) if len(段) == 2 else 0
            except ValueError:
                长 = 0
            元素 = 段[0] if 段 else "整数"
            # 每个格子都要单独一份：值类型不能共享同一个实例
            return [self._默认值(元素) for _ in range(长)] if 长 > 0 else []
        if 名.startswith("列表<") or 名.startswith("列表〈"):
            return []
        if 名.startswith("字典<") or 名.startswith("字典〈"):
            return {}
        if 名.startswith("集合<") or 名.startswith("集合〈"):
            return set()
        if 名.startswith("元组"):
            return ()
        if 名.startswith("小数"):
            return 0.0
        if 名.startswith("文本"):
            return ""
        if 名.startswith("布尔"):
            return False
        return 0

    def _赋值(self, s, 环境_):
        目标 = s.目标
        op = s.运算符
        右 = self.求值(s.值, 环境_)

        if op != "=":
            现 = self.求值(目标, 环境_)
            右 = self._二元运算(op[0], 现, 右, s)
        右 = self._值化(右)

        if 目标.种类 == "标识符":
            try:
                环境_.赋值(目标.名, 右)
            except _只读 as e:
                self.运行错(f"`{e.名}` 是常量，不能改", s,
                            "常量用 `常` 或 `常量` 声明，只读")
            return

        if 目标.种类 == "取索引":
            容器 = self.求值(目标.对象, 环境_)
            索引 = self.求值(目标.索引, 环境_)
            if isinstance(容器, list):
                if not isinstance(索引, int):
                    self.运行错("列表索引必须是整数", s)
                if not (-len(容器) <= 索引 < len(容器)):
                    self.运行错(
                        f"索引 {索引} 超出范围（列表长度 {len(容器)}）", s,
                        "幼雅不做静默越界，先判断 长度")
                容器[索引] = 右
                return
            if isinstance(容器, dict):
                容器[索引] = 右
                return
            self.运行错(f"「{类型名(容器)}」不支持用下标赋值", s)
            return

        if 目标.种类 == "取成员":
            对象 = self.求值(目标.对象, 环境_)
            self._设成员(对象, 目标.名, 右, s)
            return

        self.运行错("赋值号左边必须是一个变量、下标或成员", s)

    def _设成员(self, 对象, 名, 值, 节点):
        if isinstance(对象, 实例):
            属性, _类 = 对象.类.找属性(名)
            if 属性:
                if 属性["设"] is None:
                    self.运行错(f"属性 `{名}` 是只读的", 节点,
                                "没有定义 `设(值)：`，所以不能改")
                临 = 环境(父=self.全局, 自身实例=对象, 是函数=True)
                临.定义(属性["设参"] or "值", 值)
                self._跑方法体(属性["设"], 临, 节点)
                return
            if 名 in 对象.字段:
                定 = 对象.类.找字段定义(名)
                if 定 and "只读" in 定.get("修饰", set()):
                    self.运行错(f"字段 `{名}` 是只读的", 节点)
                对象.字段[名] = 值
                return
            对象.字段[名] = 值
            return
        self.运行错(f"不能给「{类型名(对象)}」的成员 `{名}` 赋值", 节点)

    def _定义枚举(self, s, 环境_):
        类 = 枚举类型(s.名, s.行, self.文件)
        for m in s.成员:
            if m.名 in 类.成员:
                self.运行错(f"枚举 `{s.名}` 里成员 `{m.名}` 重复了", m)
            类.加成员(m.名, m.字段)
        环境_.定义(s.名, 类)
        return None

    def _执行匹配(self, s, 环境_):
        目标值 = self.求值(s.目标, 环境_)
        已覆盖 = []
        for 模式, 体 in s.分支:
            绑定 = self._试模式(目标值, 模式, 环境_, s)
            if 绑定 is None:
                if 模式.种类 == "枚举模式":
                    已覆盖.append(模式.成员)
                continue
            子 = 环境(父=环境_) if 绑定 else 环境_
            for 名字, 值 in 绑定.items():
                子.定义(名字, 值)
            self.执行块(体, 子)
            return None

        if s.否则 is not None:
            self.执行块(s.否则, 环境_)
            return None

        self.运行错(
            f"匹配没有覆盖这个值：{检视(目标值)}", s,
            self._穷尽提示(目标值, 已覆盖))

    def _穷尽提示(self, 目标值, 已覆盖):
        if not isinstance(目标值, 枚举值):
            return "加一个 `否则：` 分支，或者补上漏掉的情形"
        所属 = 目标值.定义.所属
        漏 = [m for m in 所属.成员 if m not in 已覆盖]
        if not 漏:
            return "所有成员都写了却仍未命中，检查是不是载荷参数写错了"
        return (f"枚举 `{所属.名}` 还有这些情形没写："
                + "、".join(漏)
                + "。要么补齐，要么加一个 `否则：`")

    def _试模式(self, 目标值, 模式, 环境_, 语句):
        if 模式.种类 == "枚举模式":
            if not isinstance(目标值, 枚举值):
                return None
            定义 = 目标值.定义
            if 定义.所属.名 != 模式.枚举 or 定义.名 != 模式.成员:
                return None
            if len(模式.绑定) != len(定义.字段):
                self.运行错(
                    f"`{模式.枚举}.{模式.成员}` 有 {len(定义.字段)} 个载荷，"
                    f"但模式里写了 {len(模式.绑定)} 个名字", 模式,
                    "个数要对上：" + "、".join(
                        f"{n}" for n, _ in 定义.字段) if 定义.字段 else "这个成员没有载荷")
            结果 = {}
            for 绑名, 值 in zip(模式.绑定, 目标值.载荷):
                结果[绑名] = 值
            return 结果

        if 模式.种类 == "字面模式":
            右 = self.求值(模式.值, 环境_)
            return {} if self.相等(目标值, 右) else None

        self.运行错(f"未知的模式类型 {模式.种类}", 模式)

    def _定义类(self, s, 环境_):
        父 = None
        if s.父类:
            父 = 环境_.找(s.父类)
            if 父 is _未找到:
                self.运行错(f"找不到父类 `{s.父类}`", s, 类别=名称错误)
            if not isinstance(父, 幼雅类):
                self.运行错(f"`{s.父类}` 不是类", s)
        类 = 幼雅类(s.名, 父, s.行, self.文件)
        for m in s.成员:
            if m.种类 == "方法":
                类.方法[m.名] = 幼雅函数(
                    f"{s.名}.{m.名}", m.参数, m.体, 环境_, self.文件, m.行,
                    m.返回类型)
            elif m.种类 == "字段":
                类.字段定义[m.名] = {
                    "类型": m.类型, "默认": m.默认, "修饰": m.修饰,
                }
            elif m.种类 == "属性":
                类.属性[m.名] = {
                    "取": m.取, "设": m.设, "设参": m.设参, "类型": m.类型,
                }
        环境_.定义(s.名, 类)
        return None

    def _定义结构(self, s, 环境_):
        """`结构 粒子`：纯数据。字段默认值在定义时就定好，之后每次新建都照它铺一份。"""
        类 = 幼雅类(s.名, None, s.行, self.文件)
        类.是结构 = True
        for m in s.成员:
            类.字段定义[m.名] = {"类型": m.类型, "默认": m.值, "修饰": set()}
            类.默认值[m.名] = (self._默认值(m.类型) if m.值 is None
                              else self.求值(m.值, 环境_))
        self.结构表[s.名] = 类
        环境_.定义(s.名, 类)
        return None

    def _值化(self, 值):
        """结构是值类型：赋值、传参、返回都要复制一份，改副本不影响原件。"""
        if isinstance(值, 实例) and getattr(值.类, "是结构", False):
            新 = 实例(值.类)
            新.字段 = {k: self._值化(v) for k, v in 值.字段.items()}
            return 新
        return 值

    def _跑方法体(self, 语句列表, 临, 节点):
        try:
            self.执行块(语句列表, 临)
        except 返回信号 as r:
            return r.值
        return None

    def _试错(self, s, 环境_):
        try:
            异常 = None
            try:
                self.执行块(s.体, 环境_)
            except 用户抛出 as e:
                异常 = e.对象
            except _只读 as e:
                self.运行错(f"`{e.名}` 是常量，不能改", s)
            except 幼雅错误 as e:
                异常 = 幼雅异常对象(
                    e.消息, e.类别,
                    f"{e.文件}:{e.行}:{e.列}" if e.行 else "",
                )
            except RecursionError:
                self.运行错("递归太深了（超过调用栈上限）", s,
                            "检查递归的终止条件，或者改成循环")

            if 异常 is None:
                return

            命中 = None
            for 类型名_, 变量名, 体 in s.处理:
                if 类型名_ is None or self._错误匹配(异常, 类型名_):
                    命中 = (变量名, 体)
                    break
            if 命中 is None:
                raise 用户抛出(异常)

            旧 = getattr(self, "_当前异常", None)
            self._当前异常 = 异常
            临 = 环境(父=环境_)
            if 命中[0]:
                临.定义(命中[0], 异常)
            try:
                self.执行块(命中[1], 临)
            finally:
                self._当前异常 = 旧
        finally:
            self._跑最终(s, 环境_)

    def _错误匹配(self, 异常, 类型名_):
        if 类型名_ in ("错误", "任意错误", "异常"):
            return True
        return 异常.类型名 == 类型名_ or 异常.类型名.endswith(类型名_)

    def _跑最终(self, s, 环境_):
        if s.最终 is not None:
            self.执行块(s.最终, 环境_)

    # ------------------------------------------------------------ 表达式

    def 求值(self, e, 环境_):
        种 = e.种类

        if 种 == "常量":
            # 字面量也要守 64 位：`显示 9223372036854775808` 以前会安静地打印出来，
            # 而算术一旦越界就报错——同一个承诺两种执行结果，是用户最难猜到的差别。
            return self._收整(e.值, e)

        if 种 == "标识符":
            v = 环境_.找(e.名)
            if v is _未找到:
                自身 = 环境_.找自身()
                if 自身 is not None:
                    方法, 定义类 = 自身.类.找方法(e.名)
                    if 方法 is not None:
                        return self._绑定方法(自身, 方法, 定义类)
                self.运行错(f"未定义的变量 `{e.名}`", e,
                            "检查拼写；幼雅的变量必须先赋值才能使用", 名称错误)
            return v

        if 种 == "文本":
            片段 = []
            for 片 in e.片段:
                if 片[0] == "字面":
                    片段.append(片[1])
                else:
                    值 = self.求值(片[1], 环境_)
                    片段.append(self.格式(值, 片[2], e))
            return "".join(片段)

        if 种 == "列表":
            return [self.求值(x, 环境_) for x in e.元素]

        if 种 == "元组":
            return tuple(self.求值(x, 环境_) for x in e.元素)

        if 种 == "字典":
            出 = {}
            for k, v in e.对:
                键 = self.求值(k, 环境_)
                if isinstance(键, (list, dict, set)):
                    self.运行错(
                        f"「{类型名(键)}」是引用语义、可变，不能当字典键", e,
                        "字典键只能是 整数 / 小数 / 文本 / 布尔 / 元组")
                出[键] = self.求值(v, 环境_)
            return 出

        if 种 == "二元":
            op = e.op
            快算 = ("+", "-", "*", "/", "%", "<", ">", "<=", ">=", "==", "!=", "<>")
            if op in 快算:
                左 = self.求值(e.左, 环境_)
                右 = self.求值(e.右, 环境_)
                类左 = type(左)
                if op in ("+", "-", "*") and (类左 is int or 类左 is float) \
                        and type(右) is 类左:
                    值 = 左 + 右 if op == "+" else (左 - 右 if op == "-" else 左 * 右)
                    if 类左 is float:
                        return 值
                    if -9223372036854775808 <= 值 <= 9223372036854775807:
                        return 值
                    return self._收整(值, e)
                return self._二元运算(op, 左, 右, e)

            if op in ("与", "且"):
                左 = self.要布尔(self.求值(e.左, 环境_), e.左)
                if not 左:
                    return False
                return self.要布尔(self.求值(e.右, 环境_), e.右)
            if op in ("或", "或者"):
                左 = self.要布尔(self.求值(e.左, 环境_), e.左)
                if 左:
                    return True
                return self.要布尔(self.求值(e.右, 环境_), e.右)
            if op in ("&", "|"):
                # 双面手：整数当位运算，布尔当逻辑（短路）
                左原 = self.求值(e.左, 环境_)
                if isinstance(左原, bool):
                    if op == "&":
                        if not 左原:
                            return False
                        return self.要布尔(self.求值(e.右, 环境_), e.右)
                    if 左原:
                        return True
                    return self.要布尔(self.求值(e.右, 环境_), e.右)
                右原 = self.求值(e.右, 环境_)
                return self._二元运算(op, 左原, 右原, e)
            if op == "是":
                return self._是(e, 环境_)
            左 = self.求值(e.左, 环境_)
            右 = self.求值(e.右, 环境_)
            return self._二元运算(op, 左, 右, e)

        if 种 == "一元":
            op = e.op
            子 = e.操作数
            if (op == "-" and getattr(子, "种类", None) == "常量"
                    and type(getattr(子, "值", None)) is int and 子.值 == 2 ** 63):
                # -9223372036854775808 是合法的 INT64_MIN：把负号并进字面量再检查，
                # 否则「写出最小整数」这件正当的事会被溢出检查拦住
                return self._收整(-子.值, e)
            v = self.求值(子, 环境_)
            if op in ("非", "!"):
                return not self.要布尔(v, e)
            if op == "-":
                if isinstance(v, bool) or not isinstance(v, (int, float)):
                    self.运行错(f"「{类型名(v)}」不能取负", e)
                return self._收整(-v, e)
            if op == "+":
                return v
            if op == "~":
                if isinstance(v, bool) or not isinstance(v, int):
                    self.运行错(f"「{类型名(v)}」不能按位取反", e, "`~` 只接受整数")
                return self._收整(~v, e)
            self.运行错(f"未知一元运算符 {op}", e)

        if 种 == "取成员":
            对象 = self.求值(e.对象, 环境_)
            return self._取成员(对象, e.名, e)

        if 种 == "空成员":
            对象 = self.求值(e.对象, 环境_)
            if 对象 is None:
                return None
            return self._取成员(对象, e.名, e)

        if 种 == "取索引":
            对象 = self.求值(e.对象, 环境_)
            索引 = self.求值(e.索引, 环境_)
            return self._取索引(对象, 索引, e)

        if 种 == "切片":
            对象 = self.求值(e.对象, 环境_)
            起 = self.求值(e.起, 环境_) if e.起 else None
            止 = self.求值(e.止, 环境_) if e.止 else None
            步 = self.求值(e.步, 环境_) if e.步 else None
            if not isinstance(对象, (list, tuple, str)):
                self.运行错(f"「{类型名(对象)}」不支持切片", e)
            try:
                return 对象[起:止:步]
            except ValueError:
                self.运行错("切片的步长不能是 0", e)

        if 种 == "条件表达式":
            if self.要布尔(self.求值(e.条件, 环境_), e.条件):
                return self.求值(e.真, 环境_)
            return self.求值(e.假, 环境_)

        if 种 == "调用":
            目标 = self.求值(e.目标, 环境_)
            参 = [self.求值(x, 环境_) for x in e.参数]
            标 = {}
            for k, v in e.标签.items():
                标[k] = self.求值(v, 环境_)
            return self.调用值(目标, 参, 标, e)

        if 种 == "匿名函数":
            return 幼雅函数("<匿名>", e.参数, e.体, 环境_, self.文件, e.行,
                          是表达式体=True)

        if 种 == "非空":
            值 = self.求值(e.值, 环境_)
            if 值 is None:
                self.运行错("非空断言 `!` 失败：值是「空」", e,
                            "先用 `如果 值 是 空：` 判断一下")
            return 值

        self.运行错(f"未知表达式类型 {种}", e)

    def _是(self, e, 环境_):
        左 = self.求值(e.左, 环境_)
        右 = e.右
        名 = None
        if 右.种类 == "标识符":
            名 = 右.名
        elif 右.种类 == "常量" and isinstance(右.值, str):
            名 = 右.值
        elif 右.种类 == "取成员":
            try:
                名 = self.转显示(self.求值(右, 环境_))
            except 幼雅错误:
                名 = None
        if 名 is None:
            self.运行错("`是` 右边要写类型名，例如 `x 是 整数`", e)
        实际 = 类型名(左)
        if 名 == "任意":
            return True
        if 名 == "数字":
            return 实际 in ("整数", "小数")
        if 名 == "空":
            return 左 is None
        return 实际 == 名

    _整上限 = 2 ** 63 - 1
    _整下限 = -2 ** 63

    def _收整(self, 值, 节点):
        """整数是 64 位有符号；越界就报错，不悄悄绕回（和 C 后端一致）。"""
        if type(值) is int:
            if 值 > 9223372036854775807 or 值 < -9223372036854775808:
                self.运行错("整数溢出：超出 64 位整数的范围", 节点,
                            "构建成原生程序时加 `--允许溢出` 可以按 C 的绕回语义走")
        return 值

    def _二元运算(self, op, 左, 右, 节点):
        L, R = 左, 右
        数是数 = (isinstance(L, (int, float)) and not isinstance(L, bool)
                  and isinstance(R, (int, float)) and not isinstance(R, bool))

        if op == "+":
            if 数是数:
                return self._收整(L + R, 节点)
            if isinstance(L, str) and isinstance(R, str):
                return L + R
            if isinstance(L, list) and isinstance(R, list):
                return L + R
            if isinstance(L, tuple) and isinstance(R, tuple):
                return L + R
            self.运行错(
                f"「{类型名(L)}」和「{类型名(R)}」不能相加", 节点,
                self._加法提示(L, R))

        if op in ("&", "|", "^", "<<", ">>"):
            整 = (isinstance(L, int) and not isinstance(L, bool)
                  and isinstance(R, int) and not isinstance(R, bool))
            if not 整:
                self.运行错(
                    f"位运算只吃整数：「{类型名(L)}」{op}「{类型名(R)}」不行", 节点,
                    "`&` `|` 对布尔是逻辑运算，对整数才是位运算")
            if op in ("<<", ">>") and (R < 0 or R > 62):
                self.运行错(f"移位数要在 0~62 之间，这里是 {R}", 节点)
            if op == "&":
                return L & R
            if op == "|":
                return L | R
            if op == "^":
                return L ^ R
            if op == "<<":
                return self._收整(L << R, 节点)
            return L >> R

        if op == "-":
            if 数是数:
                return self._收整(L - R, 节点)
            if isinstance(L, set) and isinstance(R, set):
                return L - R
            self.运行错(f"「{类型名(L)}」和「{类型名(R)}」不能相减", 节点)

        if op == "*":
            if 数是数:
                return self._收整(L * R, 节点)
            if isinstance(L, str) and isinstance(R, int):
                return L * R
            if isinstance(L, list) and isinstance(R, int):
                return L * R
            if isinstance(L, tuple) and isinstance(R, int):
                return L * R
            self.运行错(f"「{类型名(L)}」和「{类型名(R)}」不能相乘", 节点)

        if op == "/":
            if 数是数:
                if R == 0:
                    self.运行错("除数为 0", 节点, "先判断除数不为 0")
                return L / R
            self.运行错(f"「{类型名(L)}」和「{类型名(R)}」不能相除", 节点)

        if op == "//":
            if 数是数:
                if R == 0:
                    self.运行错("除数为 0（整除）", 节点)
                return self._收整(L // R, 节点)
            self.运行错(f"「{类型名(L)}」不支持 `//`", 节点)

        if op == "%":
            if 数是数:
                if R == 0:
                    self.运行错("取模的除数为 0", 节点,
                              "取模（`%`）就是「除完剩多少」，除数同样不能是 0；先判断再算")
                return self._收整(L % R, 节点)
            if isinstance(L, str):
                return L % R
            self.运行错(f"「{类型名(L)}」不支持 `%`", 节点)

        if op == "**":
            if 数是数:
                return self._收整(L ** R, 节点)
            self.运行错(f"「{类型名(L)}」不支持 `**`", 节点)

        if op in ("==", "!=", "<", ">", "<=", ">="):
            return self._比较(op, L, R, 节点)

        if op == "属于":
            if isinstance(R, dict):
                return L in R
            if isinstance(R, (list, tuple, str, set)):
                if isinstance(L, (list, dict, set)) or \
                        isinstance(R, (list, tuple, set)):
                    return any(self.相等(x, L) for x in R) \
                        if isinstance(R, (list, tuple, set)) else L in R
                return L in R
            self.运行错(f"「{类型名(R)}」不支持 `属于`", 节点)

        self.运行错(f"未知运算符 `{op}`", 节点)

    def _加法提示(self, L, R):
        if isinstance(L, str) or isinstance(R, str):
            return "文本之间只能拼文本：用 文本(数值) 显式转换，幼雅不做隐式转换"
        return ""

    def _比较(self, op, L, R, 节点):
        if op == "==":
            return self.相等(L, R)
        if op == "!=":
            return not self.相等(L, R)
        可比较 = (isinstance(L, (int, float, str)) and
                  isinstance(R, (int, float, str)) and
                  not isinstance(L, bool) and not isinstance(R, bool))
        if not 可比较:
            self.运行错(
                f"「{类型名(L)}」和「{类型名(R)}」不能比大小", 节点,
                "只有 数字 之间、文本 之间可以比大小")
        if op == "<":
            return L < R
        if op == ">":
            return L > R
        if op == "<=":
            return L <= R
        return L >= R

    def _取索引(self, 对象, 索引, 节点):
        if isinstance(对象, 槽池):
            try:
                return 对象.格子(索引)
            except (TypeError, IndexError):
                self.运行错(
                    f"池的下标 {索引!r} 不合法（容量 {对象.容量}）", 节点,
                    "下标要写成 0 到 容量-1 的整数")
        if isinstance(对象, (list, tuple, str)):
            if not isinstance(索引, int) or isinstance(索引, bool):
                self.运行错(
                    f"索引必须是整数，这里是「{类型名(索引)}」", 节点)
            长 = len(对象)
            if not (-长 <= 索引 < 长):
                self.运行错(
                    f"索引 {索引} 超出范围（长度 {长}）", 节点,
                    "幼雅会让越界报错，而不是静默返回空；切片才会自动夹取")
            return 对象[索引]
        if isinstance(对象, dict):
            if 索引 not in 对象:
                self.运行错(f"字典里没有键 {检视(索引)}", 节点,
                            "用 取值(键，默认) 可以给默认值")
            return 对象[索引]
        self.运行错(f"「{类型名(对象)}」不支持下标访问", 节点)

    def _取成员(self, 对象, 名, 节点):
        if isinstance(对象, 枚举类型):
            定义 = 对象.成员.get(名)
            if 定义 is None:
                self.运行错(
                    f"枚举 `{对象.名}` 里没有成员 `{名}`", 节点,
                    "可用成员：" + "、".join(对象.成员))
            if not 定义.有载荷:
                return 枚举值(定义)

            def 造(I, 参, 标, n, 定义=定义, 枚举名=对象.名):
                需要 = len(定义.字段)
                if len(参) != 需要:
                    I.运行错(
                        f"`{枚举名}.{定义.名}` 需要 {需要} 个载荷，"
                        f"给了 {len(参)} 个", n,
                        "载荷依次是：" + "、".join(x for x, _ in 定义.字段))
                return 枚举值(定义, 参)

            return 内置函数(定义.名, 造)

        if isinstance(对象, 构造器):
            # 父类.构造(…) / 父类.方法(…)
            if 名 == "构造":
                return 对象
            方法, 定义类 = 对象.类.找方法(名)
            if 方法 is not None:
                return self._绑定方法(对象.已有实例, 方法, 定义类)
            self.运行错(f"父类 `{对象.类.名}` 没有成员 `{名}`", 节点)

        if isinstance(对象, 槽池):
            if 名 == "取":
                return 内置函数("取", lambda I, 参, 标, n: 对象.取())
            if 名 == "回收":
                def 回收(I, 参, 标, n, 对象=对象):
                    if len(参) != 1:
                        I.运行错("`回收` 要一个下标参数：`回收(槽)`", n)
                    对象.回收(参[0])
                    return None
                return 内置函数("回收", 回收)
            if 名 == "清空":
                def 清空(I, 参, 标, n, 对象=对象):
                    对象.清空()
                    return None
                return 内置函数("清空", 清空)
            if 名 == "用量":
                return 对象.用量
            if 名 == "容量":
                return 对象.容量
            self.运行错(
                f"池没有 `{名}`", 节点,
                "能用的是 取() / 回收(i) / 清空() / 用量 / 容量，元素用 `池[i]`")

        if isinstance(对象, 实例):
            属性, _类 = 对象.类.找属性(名)
            if 属性 is not None:
                if 属性["取"] is None:
                    self.运行错(f"属性 `{名}` 没有定义 `取：`", 节点)
                临 = 环境(父=self.全局, 自身实例=对象, 是函数=True)
                return self._跑方法体(属性["取"], 临, 节点)
            if 名 in 对象.字段:
                return 对象.字段[名]
            方法, 定义类 = 对象.类.找方法(名)
            if 方法 is not None:
                return self._绑定方法(对象, 方法, 定义类)
            self.运行错(
                f"「{对象.类.名}」没有成员 `{名}`", 节点,
                "可用成员：" + "、".join(
                    sorted(set(对象.字段) |
                           {m for c in 对象.类.链() for m in c.方法} |
                           {a for c in 对象.类.链() for a in c.属性})))

        if isinstance(对象, 幼雅类):
            if 名 == "构造":
                return 构造器(对象)
            方法, 定义类 = 对象.找方法(名)
            if 方法 is not None:
                return self._绑定方法(None, 方法, 定义类)
            定 = 对象.找字段定义(名)
            if 定 is not None:
                return None
            if 名 == "名":
                return 对象.名
            self.运行错(f"类 `{对象.名}` 没有成员 `{名}`", 节点)

        if isinstance(对象, 模块):
            if 名 in 对象.成员:
                return 对象.成员[名]
            self.运行错(
                f"模块 `{对象.名}` 里没有 `{名}`", 节点,
                "可用：" + "、".join(sorted(对象.成员)))

        if isinstance(对象, 缓冲):
            if 名 == "写入":
                return 内置函数("写入", lambda I, 参, 标, n:
                               (对象.写入(I.转显示(参[0])), None)[1])
            if 名 == "完成":
                return 内置函数("完成", lambda I, 参, 标, n: 对象.完成())
            if 名 == "长度":
                return 内置函数("长度", lambda I, 参, 标, n: len(对象.完成()))
            self.运行错(f"缓冲没有成员 `{名}`", 节点,
                        "可用：写入 / 完成 / 长度")

        if isinstance(对象, 幼雅异常对象):
            表 = {
                "描述": 对象.描述, "类型名": 对象.类型名,
                "位置": 对象.位置, "原因": 对象.原因,
            }
            if 名 in 表:
                return 表[名]
            self.运行错(f"错误对象没有成员 `{名}`", 节点,
                        "可用：描述 / 类型名 / 位置 / 原因")

        # 普通 Python 对象（请求、监听、连接、图像…）自己带的属性与方法：
        # 直接取出来用，别一刀切报「没有成员」。
        if not isinstance(对象, (list, dict, tuple, str, set, bytes)):
            属 = getattr(对象, 名, None)
            if 属 is not None:
                if isinstance(属, 内置函数):
                    return 属
                if callable(属):
                    return 内置函数(
                        名, lambda I, 参, 标, n, 属=属: 属(*参), 是方法=True)
                return 属

        f = self._查集合方法(对象, 名)
        if f is not None:
            return 内置函数(名, lambda I, 参, 标, n:
                           f(I, 对象, 参, 标, n), 是方法=True)

        if 名 in B.Python别名:
            正名 = B.Python别名[名]

            def 改名提示(I, 参, 标, n, 正名=正名, 名=名):
                I.运行错(
                    f"`{名}` 是 Python 的写法，幼雅里叫 `{正名}`", n,
                    f"请写成 `.{正名}(…)`")
            正 = self._查集合方法(对象, 正名)
            if 正 is not None:
                return 内置函数(名, 改名提示)

        if isinstance(对象, dict):
            # 0.12.43：字典没有「点取键」。这句提示以前只列方法，孩子会以为字典坏了。
            self.运行错(
                f"「字典」没有成员 `{名}`", 节点,
                f"取键用下标：`记录[\"{名}\"]`；要带默认值用 `记录.取值(\"{名}\", 默认)`")
        self.运行错(
            f"「{类型名(对象)}」没有成员 `{名}`", 节点,
            self._成员提示(对象, 名))

    def _最近成员(self, 名, 候选):
        """成员名敲错时先给一句「是不是想写 X」，比刷一整张表有用。

        中文两字词改一个字，difflib 的相似度只有 0.5，按字符重合自己算更准。
        """
        if not 名 or not 候选:
            return ""
        打分 = []
        for c in set(候选):
            共有 = len(set(名) & set(c))
            分 = 共有 * 2 - abs(len(c) - len(名))
            if 名[:1] == c[:1] and 名[:1]:
                分 += 1
            if 分 >= 2:
                打分.append((分, c))
        if not 打分:
            return ""
        打分.sort(reverse=True)
        像 = [c for _, c in 打分[:2]]
        return "是不是想写 `" + "` 或 `".join(像) + "`？\n"

    def _成员提示(self, 对象, 名=None):
        if isinstance(对象, list):
            return (self._最近成员(名, B.列表方法)
                    + "列表可用：" + "、".join(sorted(B.列表方法)))
        if isinstance(对象, str):
            return (self._最近成员(名, B.文本方法)
                    + "文本可用：" + "、".join(sorted(B.文本方法)))
        if isinstance(对象, dict):
            return (self._最近成员(名, B.字典方法)
                    + "字典可用：" + "、".join(sorted(B.字典方法)))
        if isinstance(对象, tuple):
            return "元组可用：长度、检视"
        if isinstance(对象, set):
            return (self._最近成员(名, B.集合方法)
                    + "集合可用：" + "、".join(sorted(B.集合方法)))
        if isinstance(对象, bool):
            return "布尔值身上没有方法；要变成可读文本用 `文本(它)`，要参与判断直接写 `如果 它：`"
        if isinstance(对象, (int, float)):
            return ("数字身上没有方法：转文本用 `文本(数)`，取整用 `整数(数)`，"
                    "四舍五入用 `取整(数)`，绝对值用 `绝对值(数)`；比较和算术直接写运算符")
        if isinstance(对象, 幼雅类):
            return "可用成员：" + "、".join(sorted(set(对象.字段)))
        return "先 `显示 类型(它)` 看它到底是什么，再写 `帮助` 查它有什么；`?.` 可以安全取成员"

    def _查集合方法(self, 对象, 名):
        if 名 == "检视":
            return lambda I, 对, 参, 标, n: 检视(对)
        if isinstance(对象, 缓冲):
            return None
        f = B.取方法(名, 对象)
        if f is None:
            return None
        if isinstance(对象, (list,)) and 名 in B.列表方法:
            return f
        if isinstance(对象, (str,)) and 名 in B.文本方法:
            return f
        if isinstance(对象, (dict,)) and 名 in B.字典方法:
            return f
        if isinstance(对象, (tuple,)) and 名 == "长度":
            return lambda I, 对, 参, 标, n: len(对)
        if isinstance(对象, (tuple,)) and 名 == "包含":
            return lambda I, 对, 参, 标, n: any(
                I.相等(x, 参[0]) for x in 对)
        if isinstance(对象, set) and 名 in B.集合方法:
            return f
        return None

    def _绑定方法(self, 实例_, 函数, 定义类):
        def 调用(I, 参, 标, 节点2):
            新环境 = 环境(父=函数.闭包, 自身实例=实例_, 是函数=True)
            if 实例_ is not None and 定义类 is not None and \
                    定义类.父类 is not None:
                新环境.定义("父类", 构造器(定义类.父类, 实例_))
            return self._执行用户函数(函数, 参, 标, 节点2,
                                     自身=实例_, 预建环境=新环境)
        return 内置函数(函数.名, 调用, 是方法=True)

    # ------------------------------------------------------------ 调用

    def 调用值(self, f, 参, 标, 节点):
        if isinstance(f, 内置函数):
            return f.函数(self, 参, 标, 节点)
        if isinstance(f, 幼雅函数):
            return self._执行用户函数(f, 参, 标, 节点)
        if isinstance(f, 构造器):
            return self._构造(f, 参, 标, 节点)
        if isinstance(f, 幼雅类):
            return self._构造(构造器(f), 参, 标, 节点)
        if isinstance(f, 实例):
            方法, 定义类 = f.类.找方法("调用")
            if 方法:
                return self._执行用户函数(
                    方法, [f] + 参, 标, 节点, 自身=f,
                    预建环境=环境(父=方法.闭包, 自身实例=f, 是函数=True))
        self.运行错(f"「{类型名(f)}」不能被调用（不是函数）", 节点,
                    "检查名字是否写错；类要用 `新 类名(…)` 创建")

    def _执行用户函数(self, f, 参, 标, 节点, 自身=None, 预建环境=None):
        环境_ = 预建环境 or 环境(父=f.闭包, 自身实例=自身, 是函数=True)
        形参 = f.参数

        if len(参) > len(形参):
            self.运行错(
                f"`{f.名}` 最多接收 {len(形参)} 个参数，给了 {len(参)} 个",
                节点)

        for i, p in enumerate(形参):
            名 = p["名"]
            if 名 in 标:
                值 = 标.pop(名)
            elif i < len(参):
                值 = 参[i]
            elif p["默认"] is not None:
                值 = self.求值(p["默认"], 环境_)
            else:
                self.运行错(
                    f"`{f.名}` 缺少参数 `{名}`", 节点,
                    f"这个函数需要 {len(形参)} 个参数")
            环境_.定义(名, self._值化(值))

        if 标:
            self.运行错(
                f"`{f.名}` 没有名为 `{list(标.keys())[0]}` 的参数", 节点)

        帧 = (f.名, getattr(节点, "行", 0))
        self.调用栈.append(帧)
        self.延迟栈.append([])
        try:
            if f.是表达式体:
                return self._值化(self.求值(f.体, 环境_))
            try:
                self.执行块(f.体, 环境_)
            except 返回信号 as r:
                return self._值化(r.值)
            return None
        finally:
            延迟 = self.延迟栈.pop()
            if 延迟:
                self._跑延迟(延迟)
            self.调用栈.pop()

    def _构造(self, 构造, 参, 标, 节点):
        类 = 构造.类
        实例_ = 构造.已有实例 or 实例(类)
        # 字段默认值
        for c in reversed(list(类.链())):
            for 名, 定 in c.字段定义.items():
                if 名 in 实例_.字段:
                    continue
                默认 = 定.get("默认")
                实例_.字段[名] = self.求值(默认, self.全局) \
                    if 默认 is not None else None
        构造方法, 定义类 = 类.找方法("构造")
        if 构造方法 is not None:
            临 = 环境(父=构造方法.闭包, 自身实例=实例_, 是函数=True)
            if 定义类 is not None and 定义类.父类 is not None:
                临.定义("父类", 构造器(定义类.父类, 实例_))
            self._执行用户函数(构造方法, 参, 标, 节点, 自身=实例_,
                              预建环境=临)
        elif 参:
            self.运行错(
                f"类 `{类.名}` 没有 `构造`，不能带参数创建", 节点,
                f"写成 `新 {类.名}()`，或者定义一个 构造(…)")
        return 实例_

    # ------------------------------------------------------------ 模块

    def _取模块(self, 名, 节点):
        if 名 in B.标准库:
            from .错误 import 教学模式 as _档
            档 = _档 or ""
            if 档.startswith(("幼儿", "少年")) and 名 in {"文件", "系统", "网络", "服务", "数据库"}:
                self.运行错(
                    f"`{名}` 这几样，教学练习里先不开放",
                    节点,
                    "这一档的代码只在自己这台电脑上跑跑看 —— 读写文件、联网、"
                    "调系统命令都先收着。真要用，写 `特殊声明 青年` 另开一个文件。")
            # 儿童模式加固（用户要求，2026-12-29）：`智能` 是唯一一个「默认就往外发
            # 东西」的内置库，儿童档单独挡。在此之前它不在拦截表里，孩子在幼儿档写
            # `导入 智能` 就能看到各家接口、配了键就能把话发出去 —— 这是实测出来的洞，
            # 记录见 文档/儿童模式.md 的「验证记录」第 4 组。
            if 档.startswith(("幼儿", "少年")) and 名 == "智能":
                self.运行错(
                    "`智能`（联网问 AI）在教学练习里先不开放",
                    节点,
                    "这一档只学语言本身，不出网。要试 AI 功能，写 `特殊声明 青年` "
                    "另开一个文件，并且先让大人看过、把密钥和外发开关都设好。")
            return B.标准库[名](self)
        已载 = getattr(self, "_模块缓存", None)
        if 已载 is None:
            已载 = {}
            self._模块缓存 = 已载
        if 名 in 已载:
            return 已载[名]
        self.运行错(
            f"找不到模块 `{名}`", 节点,
            "内置模块：" + "、".join(sorted(B.标准库)))


# 幼雅 一层函数调用要占好几个 Python 栈帧（求值、调用、执行块各一层），
# 默认 1000 帧大约只够 120 层幼雅递归——`累(500)` 就会崩成「内部错误」。
# 这里把上限抬到 10000（约 5000 层幼雅递归），再深的话给出中文报错，
# 而不是一条 RecursionError traceback。
递归上限 = 40000


def 跑树(树, 文件="", 输出流=None, 错误流=None, 程序参数=None,
         源码="", 提示=None, 调试器=None):
    """执行一棵已经解析好（并且合并过模块）的语法树。"""
    I = 解释器(文件, 输出流, 错误流, 程序参数)
    I.行列表 = 源码.replace("\r\n", "\n").split("\n")
    I.提示 = list(提示 or [])
    I.调试器 = 调试器
    if sys.getrecursionlimit() < 递归上限:
        sys.setrecursionlimit(递归上限)
    try:
        I.执行程序(树)
    except RecursionError:
        # 递归爆栈是最容易「看起来像解释器坏了」的一类错误：必须是中文、必须带提示。
        # 栈已经满了，先退几帧再报，否则 运行错 自己也会被挤爆。
        sys.setrecursionlimit(递归上限 + 500)
        I.调用栈 = I.调用栈[-8:]
        I.运行错("递归太深了（超过调用栈上限）", None,
                  f"幼雅 的每层调用要占约 6 个 Python 栈帧，当前上限 {递归上限} 帧、约 "\
                  f"{递归上限 // 6} 层；递归要有终止条件，太深的话改成循环或显式栈")
    return I


def 跑源(源码, 文件="", 输出流=None, 错误流=None, 程序参数=None):
    """执行一份幼雅源码，返回解释器（方便测试取输出）。"""
    from .语法 import 解析

    树, 提示 = 解析(源码, 文件)
    return 跑树(树, 文件, 输出流, 错误流, 程序参数, 源码=源码, 提示=提示)

