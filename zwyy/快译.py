"""幼雅 · 快译（把常走的语句块编成一串闭包）

解释器逐节点 `if 种 == "…"` 分派，深循环里每转一圈都要比十几次字符串。
这里把这些语句块一次性编成闭包：以后每圈只调几个函数，不再做字符串比较。

只编「最常见的骨架」：赋值、表达式语句、显示、如果、循环、跳出/继续/返回，
以及常量 / 名字 / 一元 / 二元 这几类表达式。碰到没编过的种类就整块放弃，
交回原来的 执行语句 —— 宁可慢，不改语义。
"""

from . import 运行时 as _R

继续信号 = _R.继续信号
跳出信号 = _R.跳出信号
返回信号 = _R.返回信号
_只读 = _R._只读
环境类 = _R.环境


def 编译块(解释器, 语句列表, 允许降级=False):
    """返回闭包列表。

    `允许降级=False`（默认）：有一条编不了就返回 None，整块交回逐节点执行 ——
    循环体、如果体这些要反复跑的块用这个口径，宁可全慢也别混着慢。

    `允许降级=True`：编不了的语句包成一个「慢闭包」照样执行。
    顶层整块用得上 —— 一开头那几条 `导入` 谁都编不了，但它们只跑一次，
    不该把后面紧跟着的 200 万次循环一起拖下水。
    """
    出 = []
    for s in 语句列表:
        f = _语句(解释器, s)
        if f is None:
            if not 允许降级:
                return None
            f = _慢闭包(解释器, s)
        出.append(f)
    return 出


def _慢闭包(解释器, s):
    """把一条没编过的语句包成闭包：跑起来还是走原来的 执行语句，语义一模一样。"""
    def 慢(环境_):
        解释器.执行语句(s, 环境_)

    return 慢


def _语句(解释器, s):
    种 = s.种类

    if 种 == "赋值" and s.目标.种类 == "标识符" and s.运算符 == "=":
        名 = s.目标.名
        值 = _值(解释器, s.值)
        if 值 is None:
            return None
        节点 = s

        def 赋值(环境_):
            v = 值(环境_)
            # 快路径：名字就在链上某层，且不是常量 —— 最常见的情况，少一次方法调用
            env = 环境_
            while env is not None:
                d = env.变量
                if 名 in d:
                    集 = env.常量集
                    if not 集 or 名 not in 集:
                        d[名] = v
                        return
                    break
                if env.是函数 or env.自身实例 is not None:
                    break
                env = env.父
            # 慢路径：要在本层新开变量 / 遇到常量 / 得写自身字段
            try:
                环境_.赋值(名, v)
            except _只读 as e:
                解释器.运行错(f"`{e.名}` 是常量，不能改", 节点,
                              "常量用 `常` 或 `常量` 声明，只读")

        return 赋值

    if 种 == "表达式语句":
        值 = _值(解释器, s.值)
        if 值 is None:
            return None
        return lambda 环境_: 值(环境_)

    if 种 == "显示":
        if s.值 is None:
            return lambda 环境_: 解释器.输出("")
        值 = _值(解释器, s.值)
        if 值 is None:
            return None
        转 = 解释器.转显示
        输出 = 解释器.输出

        def 显示(环境_):
            输出(转(值(环境_)))

        return 显示

    if 种 == "如果":
        分支 = []
        for 条件, 体 in s.分支:
            条f = _值(解释器, 条件)
            体闭包 = 编译块(解释器, 体)
            if 条f is None or 体闭包 is None:
                return None
            分支.append((条f, 体闭包, 条件))
        否则 = None
        if s.否则 is not None:
            否则 = 编译块(解释器, s.否则)
            if 否则 is None:
                return None
        要布尔 = 解释器.要布尔

        def 如果(环境_):
            for 条f, 体闭包, 条件节点 in 分支:
                if 要布尔(条f(环境_), 条件节点):
                    for f in 体闭包:
                        f(环境_)
                    return
            if 否则 is not None:
                for f in 否则:
                    f(环境_)

        return 如果

    if 种 == "循环":
        条件 = s.条件
        条f = _值(解释器, 条件) if 条件 is not None else None
        if 条件 is not None and 条f is None:
            return None
        体闭包 = 编译块(解释器, s.体)
        if 体闭包 is None:
            return None
        要布尔 = 解释器.要布尔

        def 循环(环境_):
            if 条f is None:
                while True:
                    子 = 环境类(父=环境_)
                    try:
                        for f in 体闭包:
                            f(子)
                    except 继续信号:
                        continue
                    except 跳出信号:
                        return
            while True:
                if not 要布尔(条f(环境_), 条件):
                    return
                子 = 环境类(父=环境_)
                try:
                    for f in 体闭包:
                        f(子)
                except 继续信号:
                    continue
                except 跳出信号:
                    return

        return 循环

    if 种 == "跳出":
        def 跳出(环境_):
            raise 跳出信号()

        return 跳出

    if 种 == "继续":
        def 继续(环境_):
            raise 继续信号()

        return 继续

    if 种 == "返回":
        if s.值 is None:
            def 返回空(环境_):
                raise 返回信号(None)

            return 返回空
        值 = _值(解释器, s.值)
        if 值 is None:
            return None

        def 返回有(环境_):
            raise 返回信号(值(环境_))

        return 返回有

    return None


def _值(解释器, e):
    """把一个表达式编成 f(环境_) -> 值；编不了返回 None。"""
    if e is None:
        return None
    种 = e.种类

    if 种 == "常量":
        常量 = e.值
        return lambda 环境_: 常量

    if 种 == "标识符":
        名 = e.名
        取值快 = 解释器.取值快
        _未找到 = _R._未找到

        def 名字(环境_):
            # 内联一层：命中最多的是「就在最近这层」，省掉一次方法调用
            env = 环境_
            while env is not None:
                d = env.变量
                if 名 in d:
                    return d[名]
                env = env.父
            return 取值快(名, e, 环境_)

        return 名字

    if 种 == "二元":
        op = e.op
        # 这些运算符有自己的短路 / 类型判断逻辑，交给解释器本体，不在这里编
        if op in ("是", "与", "且", "或", "或者", "&", "|", "^", "<<", ">>", "在"):
            return None
        左f = _值(解释器, e.左)
        右f = _值(解释器, e.右)
        if 左f is None or 右f is None:
            return None
        二元 = 解释器._二元运算
        节点 = e

        if op in ("+", "-", "*"):
            def 算(环境_):
                L = 左f(环境_)
                R = 右f(环境_)
                类左 = type(L)
                if (类左 is int or 类左 is float) and type(R) is 类左:
                    if 类左 is float:
                        return L + R if op == "+" else (L - R if op == "-" else L * R)
                    值 = L + R if op == "+" else (L - R if op == "-" else L * R)
                    if -9223372036854775808 <= 值 <= 9223372036854775807:
                        return 值
                    return 解释器._收整(值, 节点)
                return 二元(op, L, R, 节点)

            return 算

        if op in ("<", ">", "<=", ">=", "==", "!="):
            def 比(环境_):
                L = 左f(环境_)
                R = 右f(环境_)
                if type(L) is int and type(R) is int:
                    if op == "<":
                        return L < R
                    if op == ">":
                        return L > R
                    if op == "<=":
                        return L <= R
                    if op == ">=":
                        return L >= R
                    if op == "==":
                        return L == R
                    return L != R
                return 二元(op, L, R, 节点)

            return 比

        def 其它(环境_):
            return 二元(op, 左f(环境_), 右f(环境_), 节点)

        return 其它

    if 种 == "调用":
        目标f = _值(解释器, e.目标)
        if 目标f is None:
            return None
        参们 = []
        for x in e.参数:
            f = _值(解释器, x)
            if f is None:
                return None
            参们.append(f)
        标签们 = []
        for k, v in e.标签.items():
            f = _值(解释器, v)
            if f is None:
                return None
            标签们.append((k, f))
        调用值 = 解释器.调用值
        节点 = e
        无标签 = not 标签们

        if 无标签:
            def 调用(环境_):
                return 调用值(目标f(环境_), [f(环境_) for f in 参们], {}, 节点)
        else:
            def 调用(环境_):
                return 调用值(目标f(环境_), [f(环境_) for f in 参们],
                            {k: f(环境_) for k, f in 标签们}, 节点)

        return 调用

    if 种 == "一元" and e.op == "-":
        vf = _值(解释器, e.操作数)
        if vf is None:
            return None

        def 负(环境_):
            v = vf(环境_)
            类 = type(v)
            if 类 is int or 类 is float:
                return -v
            return 解释器._二元运算("-", 0, v, e)

        return 负

    return None
