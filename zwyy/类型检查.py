# -*- coding: utf-8 -*-
"""幼雅 静态类型检查

这是「雅」的兑现处：`zwyy 检查` 会在这里把类型全部推一遍，不执行任何用户代码。

设计取舍（重要）：
1. **不产生假报错**优先于「查得全」。任何不确定的地方一律退成 `任意`，
   `任意` 与所有类型相容，宁漏不误。
2. **类型自动推断**：赋值即定型，函数体推返回类型，集合元素推合并类型。
3. **整数可以升成小数**（1 → 1.0 无损），反过来不行。这与运行期行为一致。
4. 报错不中断：一条语句出错就标记成 `未知` 继续往下走，一次把问题全列出来。

关键类型的写法：列表<整数>、字典<文本，整数>、函数(整数，整数)->整数、颜色
"""

import ast
import difflib

from .错误 import 类型错误, 名称错误

# ================================================================ 类型模型


class 类型:
    """类型。参数只有四种形态：None / 类型 / tuple / frozenset。"""

    __slots__ = ("名", "参数")

    def __init__(self, 名, 参数=None):
        self.名 = 名
        self.参数 = 参数

    def __eq__(self, 其它):
        return isinstance(其它, 类型) and self.名 == 其它.名 and _键(self) == _键(其它)

    def __hash__(self):
        return hash(repr(_键(self)))

    def __repr__(self):
        return _描述(self)


def _类型名文本(t):
    """把类型对象写成可以回填到语法里的类型名字符串；写不出来就返回 None。"""
    if t.名 in ("整数", "小数", "布尔", "文本", "列表", "字典", "元组",
                "整数32", "整数64", "无符号32", "无符号64", "小数32", "小数64",
                "数组"):
        return t.名
    if t.名 in ("实例", "枚举") and isinstance(t.参数, str):
        return t.参数
    return None


def _键(x):
    if isinstance(x, 类型):
        return (x.名, _键(x.参数))
    if isinstance(x, tuple):
        return tuple(_键(i) for i in x)
    if isinstance(x, frozenset):
        return tuple(sorted((_键(i) for i in x), key=repr))
    return x


def 数组型(元素, 长度):
    return 类型("数组", (元素, int(长度)))


def 池型(元素, 容量):
    return 类型("池", (元素, int(容量)))


def _描述(t):
    名 = t.名
    if 名 == "数组" and t.参数 is not None:
        return f"数组<{_描述(t.参数[0])}，{t.参数[1]}>"
    if 名 == "池" and t.参数 is not None:
        return f"池<{_描述(t.参数[0])}，{t.参数[1]}>"
    p = t.参数
    if 名 == "列表" and p is not None:
        return f"列表<{_描述(p)}>"
    if 名 == "集合" and p is not None:
        return f"集合<{_描述(p)}>"
    if 名 == "字典" and p is not None:
        return f"字典<{_描述(p[0])}，{_描述(p[1])}>"
    if 名 == "元组" and p is not None:
        return "元组<" + "，".join(_描述(i) for i in p) + ">"
    if 名 == "函数" and p is not None:
        参 = "，".join(_描述(i[1]) for i in p[0])
        return f"函数({参})->{_描述(p[1])}"
    if 名 == "或" and p is not None:
        return " 或 ".join(sorted(_描述(i) for i in p))
    return 名


整数 = 类型("整数")
小数 = 类型("小数")
文本 = 类型("文本")
布尔 = 类型("布尔")
空 = 类型("空")
任意 = 类型("任意")
未知 = 类型("未知")
整数32 = 类型("整数32")
整数64 = 类型("整数64")
无符号32 = 类型("无符号32")
无符号64 = 类型("无符号64")
小数32 = 类型("小数32")
小数64 = 类型("小数64")

_原子 = {"整数": 整数, "小数": 小数, "文本": 文本, "布尔": 布尔, "空": 空,
       "整数32": 整数32, "整数64": 整数64,
       "无符号32": 无符号32, "无符号64": 无符号64,
       "小数32": 小数32, "小数64": 小数64,
       "任意": 任意, "未知": 未知, "数字": 类型("数字"), "函数": 类型("函数")}


def 列表型(元素=任意):
    return 类型("列表", 元素)


def 集合型(元素=任意):
    return 类型("集合", 元素)


def 字典型(键=任意, 值=任意):
    return 类型("字典", (键, 值))


def 元组型(元素):
    return 类型("元组", tuple(元素))


def 函数型(参数, 返回=未知):
    """参数：[（名，类型，有默认）]；也接受纯类型列表。"""
    规范 = []
    for p in 参数:
        if isinstance(p, tuple) and len(p) == 3:
            规范.append(p)
        else:
            规范.append(("", p, True))
    return 类型("函数", (tuple(规范), 返回))


错误对象 = 类型("错误")     # `错误返回` 抓到的那个东西


def 实例型(类名):
    return 类型("实例", 类名)


def 枚举型(名):
    return 类型("枚举", 名)


def 类值型(名):
    return 类型("类", 名)


def 模块型(名):
    return 类型("模块", 名)


# 协议是结构性的：只看「有没有这些方法」，不看继承关系。
# 这张表由 检查器 每次检查时接手（同一进程里只检查一个文件）。
当前协议表 = {}


def 协议型(名):
    return 类型("协议", 名)


def 任意调用型(返回=任意):
    """参数不查、只关心返回类型的可调用（容器方法、标准库函数都用它）。"""
    return 类型("调用任意", 返回)


def 或型(*们):
    平 = []
    for t in 们:
        if t.名 == "任意":
            return 任意
        if t.名 == "或":
            平.extend(t.参数)
        else:
            平.append(t)
    去重 = []
    for t in 平:
        if _键(t) not in [_键(x) for x in 去重]:
            去重.append(t)
    if len(去重) == 1:
        return 去重[0]
    return 类型("或", frozenset(去重))


def 是任意(t):
    return t.名 in ("任意", "未知")


def 含空(t):
    if t.名 == "空":
        return True
    if t.名 == "或":
        return any(i.名 == "空" for i in t.参数)
    return False


def 去空(t):
    if t.名 == "空":
        return 未知
    if t.名 == "或":
        余 = [i for i in t.参数 if i.名 != "空"]
        if not 余:
            return 未知
        return 或型(*余)
    return t


# 数值宽度：`整数` 本身就是 64 位，`小数` 本身就是 f64。
# 想要更省的布局（或者要和 C 的 int32/uint32 对上）就写宽度名。
_整数族 = {
    "整数": 64, "整数32": 32, "整数64": 64,
    "无符号32": 32, "无符号64": 64,
}
_小数族 = {"小数": 64, "小数32": 32, "小数64": 64}
_无符号 = {"无符号32", "无符号64"}


def 是整数(t):
    return t.名 in _整数族


def 是小数型(t):
    return t.名 in _小数族


def 是数字(t):
    return 是整数(t) or 是小数型(t)


def 数值宽度(t):
    """位宽；不是数值返回 0。"""
    return _整数族.get(t.名) or _小数族.get(t.名) or 0


def 可赋(目标, 源, 类表=None):
    """源能不能放到目标是位置里。宽进严出：整数→小数可以。"""
    if 是任意(目标) or 是任意(源):
        return True
    if 目标.名 == 源.名 and _键(目标) == _键(源):
        return True
    if 目标.名 == "数字":
        return 是数字(源)
    if 源.名 == "数字":
        return 是数字(目标)
    if 目标.名 == "或":
        return any(可赋(i, 源, 类表) for i in 目标.参数)
    if 源.名 == "或":
        return all(可赋(目标, i, 类表) for i in 源.参数)
    # 数值宽度：只允许「装得下」的方向，反过来要显式收窄
    if 是数字(目标) and 是数字(源):
        return _宽度可赋(目标, 源)
    # 空只能给空 / 含空的联合
    if 源.名 == "空" or 目标.名 == "空":
        return False
    # 同族容器比元素
    if 目标.名 == 源.名 and 目标.参数 is not None and 源.参数 is not None:
        if 目标.名 in ("列表", "集合"):
            return 可赋(目标.参数, 源.参数, 类表)
        if 目标.名 == "字典":
            return (可赋(目标.参数[0], 源.参数[0], 类表)
                    and 可赋(目标.参数[1], 源.参数[1], 类表))
        if 目标.名 == "元组":
            if len(目标.参数) != len(源.参数):
                return False
            return all(可赋(a, b, 类表) for a, b in zip(目标.参数, 源.参数))
        if 目标.名 == "函数":
            甲, 乙 = 目标.参数[0], 源.参数[0]
            if len(甲) != len(乙):
                return False
            return all(可赋(x[1], y[1], 类表) for x, y in zip(甲, 乙))
    # 协议：只要求「方法对得上」
    if 目标.名 == "协议":
        签名 = 当前协议表.get(目标.参数) or {}
        if 源.名 == "协议":
            别的 = 当前协议表.get(源.参数) or {}
            return all(名 in 别的 and 可赋(t, 别的[名], 类表)
                       for 名, t in 签名.items())
        if 源.名 != "实例" or not 类表:
            return False
        定义 = 类表.get(源.参数)
        if 定义 is None:
            return False
        for 名, t in 签名.items():
            实际 = None
            当前 = 定义
            见过 = set()
            while 当前 is not None and 当前.名 not in 见过:
                见过.add(当前.名)
                if 名 in 当前.方法:
                    实际 = 当前.方法[名][0]
                    break
                当前 = 类表.get(当前.父类) if 当前.父类 else None
            if 实际 is None or not 可赋(t, 实际, 类表):
                return False
        return True
    if 源.名 == "协议":
        return False

    # 类继承
    if 目标.名 == "实例" and 源.名 == "实例" and 类表:
        名 = 源.参数
        见过 = set()
        while 名 and 名 not in 见过:
            if 名 == 目标.参数:
                return True
            见过.add(名)
            定义 = 类表.get(名)
            名 = 定义.父类 if 定义 else None
    return False


def _宽度可赋(目标, 源):
    """数值宽度之间能不能直接放进去（宽进严出）。

    整数32 → 整数64 ✓        整数64 → 整数32 ✗
    无符号32 → 整数64 ✓       无符号64 → 整数64 ✗
    整数32 → 无符号32 ✗       整数64 → 小数32 ✗（尾数装不下）
    小数32 → 小数64 ✓         小数64 → 小数32 ✗
    """
    目整, 源整 = 是整数(目标), 是整数(源)
    # `整数` / `小数` 是不写宽度的默认名（字面量推出来的就是它）：
    # 在同族里它跟着目标宽度走，但整数和小数之间仍然不许隐式互塞。
    if 源.名 == "整数" and 目整:
        return True
    if 源.名 == "小数" and not 目整:
        return True
    if 目标.名 == "整数" and 源整:
        return True
    if 目标.名 == "小数" and 是数字(源):
        return True
    if 目整 and 源整:
        目宽, 源宽 = 数值宽度(目标), 数值宽度(源)
        if 目标.名 in _无符号:
            return 源.名 in _无符号 and 源宽 <= 目宽
        # 目标是有符号整数：无符号源只有在目宽更大时才装得下
        if 源.名 in _无符号:
            return 源宽 < 目宽
        return 源宽 <= 目宽
    if 目整 and not 源整:
        return False                      # 小数给整数要显式取整
    if (not 目整) and 源整:
        # 整数进小数：f32 只有 24 位尾数，只收 32 位有符号以下的整数
        if 目标.名 == "小数32":
            return 源.名 == "整数32"
        return 源.名 not in ("无符号64",) or True
    # 小数进小数
    return 数值宽度(源) <= 数值宽度(目标)


def 容器元素(*们):
    """集合字面量的元素类型：能互相容纳就合并，容纳不了就退成「任意」。"""
    有效 = [t for t in 们 if t is not None and t.名 != "未知"]
    if not 有效:
        return 任意
    for i, a in enumerate(有效):
        if a.名 == "或":
            return 任意
        for b in 有效[i + 1:]:
            if _键(a) != _键(b):
                return 任意
    return 合并(*有效)


def 合并(*们):
    """多个分支的值汇合成一个类型。"""
    有效 = [t for t in 们 if t is not None and t.名 != "未知"]
    if not 有效:
        return 未知
    出 = 有效[0]
    for t in 有效[1:]:
        if 可赋(出, t):
            if 是整数(出) and 可赋(t, 出) and not 是整数(t):
                出 = t
            continue
        if 可赋(t, 出):
            出 = t
            continue
        出 = 或型(出, t)
    return 出


# ================================================================ 内置签名

# 名 -> (最少参数, 最多参数, 返回类型)
_内置签名 = {
    "显示": (0, 2, 空), "输出": (0, 2, 空), "打印": (0, 2, 空),
    "输入": (0, 1, 文本),
    "输入整数": (0, 1, 整数), "输入小数": (0, 1, 小数), "输入是否": (0, 1, 布尔),
    "长度": (1, 1, 整数),
    "类型": (1, 1, 文本),
    "整数": (1, 1, 整数), "小数": (1, 1, 小数),
    "文本": (1, 1, 文本), "布尔": (1, 1, 布尔),
    "试转整数": (1, 1, 任意), "试转小数": (1, 1, 任意),
    "绝对值": (1, 1, 任意),
    "取整": (1, 1, 整数), "向下取整": (1, 1, 整数),
    "向上取整": (1, 1, 整数), "四舍五入": (1, 2, 小数),
    "最小": (1, 99, 任意), "最大": (1, 99, 任意),
    "求和": (1, 1, 任意), "平均": (1, 1, 小数),
    "位与": (2, 2, 整数), "位或": (2, 2, 整数), "位异或": (2, 2, 整数),
    "左移": (2, 2, 整数), "右移": (2, 2, 整数), "取反": (1, 1, 整数),
    "位计数": (1, 1, 整数), "前导零": (1, 1, 整数), "尾零": (1, 1, 整数),
    "字节翻转": (1, 1, 整数),
    "周期计数": (0, 0, 整数), "CPU周期": (0, 0, 整数),
    "并行求和": (1, 1, 整数), "并行最大": (1, 1, 整数), "并行最小": (1, 1, 整数),
    "厂商串": (0, 0, 文本), "CPU厂商": (0, 0, 文本),
    "列表": (0, 1, 列表型()), "元组": (0, 1, 元组型([任意])),
    "字典": (0, 1, 字典型()), "集合": (0, 1, 集合型()),
    "区间": (1, 3, 列表型(整数)),
    "带序号": (1, 1, 列表型(元组型([整数, 任意]))),
    "映射": (2, 2, 列表型()), "筛选": (2, 2, 列表型()),
    "归约": (2, 3, 任意), "排序": (1, 2, 列表型()),
    "反转": (1, 1, 列表型()), "连接": (1, 2, 文本),
    "是否空": (1, 1, 布尔), "同一": (2, 2, 布尔),
    "兜底": (2, 2, 任意), "检视": (1, 1, 文本),
    "断言": (1, 2, 空), "退出": (0, 1, 空), "完成": (0, 0, 空),
}


# `服务` 模块在原生版有真实现，所以这里给得出确切类型，
# 别让它退化成「任意」——构建工程下退化就等于慢。
_服务端型 = 类型("对象", "服务端")
_请求型 = 类型("对象", "请求")

服务成员型 = {
    "开服务": (1, 2, _服务端型), "开服务器": (1, 2, _服务端型),
    "监听": (1, 2, _服务端型), "等请求": (1, 1, _请求型),
    "后台HTTP": (1, 3, _服务端型),
    "停": (1, 1, 空), "关闭": (1, 1, 空),
    "解码": (1, 1, 文本), "本机地址": (0, 0, 文本),
}

_内存成员型 = {
    "分配": (1, 1, 整数), "申请": (1, 1, 整数), "释放": (1, 1, 空),
    "读1": (2, 2, 整数), "读4": (2, 2, 整数), "读8": (2, 2, 整数),
    "写1": (3, 3, 空), "写4": (3, 3, 空), "写8": (3, 3, 空),
    "读双": (2, 2, 小数), "写双": (3, 3, 空),
    "复制": (3, 3, 空), "填": (3, 3, 空), "比较": (3, 3, 整数),
    "地址差": (2, 2, 整数),
}

_并发成员型 = {
    "核数": (0, 0, 整数),
    "新建锁": (0, 0, 类型("对象", "锁")),
    "加锁": (1, 1, 空),
    "解锁": (1, 1, 空),
    "释放锁": (1, 1, 空),
    "试锁": (1, 1, 布尔),
}

请求方法型 = {
    "路径": (0, 0, 文本), "方法": (0, 0, 文本), "查询": (1, 1, 文本),
    "头": (1, 1, 文本), "正文": (0, 0, 文本), "体": (0, 0, 文本),
    "体长": (0, 0, 整数), "回": (2, 3, 空), "回文本": (1, 1, 空),
    "回页面": (1, 1, 空), "回JSON": (1, 1, 空), "回文件": (1, 1, 空),
    "关闭": (0, 0, 空),
}

# 服务句柄（监听 / 连接 / 后台服务）身上只有这几个成员。
# 有了它，`使用 服 = 服务.开服务(…)：` 能静态过、写错名字也会当场报。
服务端方法型 = {
    "关闭": (0, 0, 空),
}

# 标准库模块里的函数一律当作 任意（模块内部实现不在检查范围）
标准库 = {"时间", "文件", "数学", "随机", "系统", "编码", "正则",
          "界面", "网络", "并发", "数据库", "服务", "内存",
          "图像", "游戏", "声音", "智能"}


def _像标准库名(名):
    """`网洛` → `网络`：名字不像自己起的变量，倒像个打错的标准库。

    只在「同一个位置上的字相同」时才算像，免得 `总数` 被指去 `数学`。
    """
    打分 = []
    for c in 标准库:
        if len(c) != len(名):
            continue
        同 = sum(1 for a, b in zip(名, c) if a == b)
        if 同 >= len(名) - 1 and len(名) >= 2:
            打分.append((同, c))
    if not 打分:
        return None
    打分.sort(reverse=True)
    return 打分[0][1]


def _是标准库名(名):
    return 名 in 标准库


def _是自己装的库名(名):
    try:
        from .帮助_库 import 库 as 库表
    except Exception:                 # noqa: BLE001
        return False
    return 名 in 库表


def _标准库提示(名):
    """模块名敲错时先给候选（`网洛` → `网络`），再列全部。"""
    现 = sorted(标准库)
    打分 = []
    for c in 现:
        共有 = len(set(名) & set(c))
        分 = 共有 * 2 - abs(len(c) - len(名))
        if 名[:1] == c[:1] and 名[:1]:
            分 += 1
        if 分 >= 2:
            打分.append((分, c))
    打分.sort(reverse=True)
    前 = ""
    if 打分:
        前 = "是不是想写 `" + "` 或 `".join(c for _, c in 打分[:2]) + "`？\n"
    return 前 + "现有模块：" + "、".join(现)

# 容器方法：只记「返回什么」，参数不查
_方法返回 = {
    "长度": 整数, "计数": 整数, "查找": 整数, "包含": 布尔,
    "追加": 空, "后追加": 空, "插入": 空, "移除": 空, "清空": 空,
    "排序": 空, "后排序": 空, "反转": 空, "后反转": 空,
    "复制": 任意, "弹出": 任意, "键": 列表型(), "值": 列表型(),
    "条目": 列表型(), "连接": 文本, "分割": 列表型(文本),
    "替换": 文本, "去空白": 文本, "大写": 文本, "小写": 文本,
    "开始于": 布尔, "结束于": 布尔, "取值": 任意, "设置": 空,
    "扩展": 空, "更新": 空, "合并": 空,
}


# ================================================================ 检查器


class 类信息:
    __slots__ = ("名", "父类", "字段", "方法", "属性", "构造", "是结构")

    def __init__(self, 名, 父类=None):
        self.名 = 名
        self.父类 = 父类
        self.字段 = {}
        self.方法 = {}
        self.属性 = {}
        self.构造 = None
        self.是结构 = False


class 检查器:
    def __init__(self, 文件="", 行列表=None):
        self.文件 = 文件
        self.行列表 = 行列表 or []
        self.错误 = []
        self.类表 = {}
        self.枚举表 = {}
        self.协议表 = {}
        self.作用域 = [{}]          # 每层：名 -> {"类型":, "常量":}
        self.当前类 = None          # 正在检查的 类信息
        self.函数栈 = []            # [{"名":, "返回":}]
        self.循环深度 = 0
        self.缓冲 = []              # 构建 块的名字栈
        self.已检查函数 = set()
        self.构建工程 = False        # 这份文件是 `构建工程`
        self.性能提示 = []           # 构建工程下「哪里会退化成动态」的记录

    # ------------------------------------------------------------ 工具

    def 报错(self, 消息, 节点_, 提示="", 类=类型错误):
        if 节点_ is None:
            行 = 列 = 0
        else:
            行 = getattr(节点_, "行", 0)
            列 = getattr(节点_, "列", 0)
        文件 = getattr(节点_, "文件", None) or self.文件
        if 文件 == self.文件:
            源码行 = self.行列表[行 - 1] if 0 < 行 <= len(self.行列表) else ""
        else:                                  # 模块里的代码
            from .模块合并 import 取模块行
            源码行 = 取模块行(文件, 行)
        self.错误.append(类(消息, 行, 列, 文件, 源码行, 提示))

    def 查(self, 名):
        for 层 in reversed(self.作用域):
            if 名 in 层:
                return 层[名]["类型"]
        if self.当前类 is not None:
            定义 = self.类表.get(self.当前类.名)
            if 定义 is not None:
                找 = self._找字段(定义, 名)
                if 找 is not None:
                    return 找[0]
                方法 = self._找方法(定义, 名)
                if 方法 is not None:
                    return 方法[0]
        if 名 == "自身" and self.当前类 is not None:
            return 实例型(self.当前类.名)
        if 名 == "父类" and self.当前类 is not None and self.当前类.父类:
            return 实例型(self.当前类.父类)
        if 名 in _内置签名:
            return 类型("内置", 名)
        return None

    def 是常量(self, 名):
        for 层 in reversed(self.作用域):
            if 名 in 层:
                return 层[名]["常量"]
        return False

    def 定义(self, 名, t, 常量=False):
        self.作用域[-1][名] = {"类型": t, "常量": 常量}
        if self.构建工程 and (是任意(t) or t.名 == "未知"):
            self._记退化(名, t)

    def _记退化(self, 名, t):
        行 = getattr(self, "当前行", 0)
        for 条 in self.性能提示:
            if 条[0] == 名:
                return
        self.性能提示.append((名, 行, _描述(t)))

    def 更新类型(self, 名, t):
        for 层 in reversed(self.作用域):
            if 名 in 层:
                层[名]["类型"] = t
                return True
        return False

    def _找字段(self, 定义, 名):
        """沿继承链找字段，返回 (类型, 只读) 或 None。"""
        见 = set()
        当前 = 定义
        while 当前 is not None and 当前.名 not in 见:
            见.add(当前.名)
            if 名 in 当前.字段:
                return 当前.字段[名]
            当前 = self.类表.get(当前.父类) if 当前.父类 else None
        return None

    def _找属性(self, 定义, 名):
        见 = set()
        当前 = 定义
        while 当前 is not None and 当前.名 not in 见:
            见.add(当前.名)
            if 名 in 当前.属性:
                return 当前.属性[名]
            当前 = self.类表.get(当前.父类) if 当前.父类 else None
        return None

    def _找方法(self, 定义, 名):
        见 = set()
        当前 = 定义
        while 当前 is not None and 当前.名 not in 见:
            见.add(当前.名)
            if 名 in 当前.方法:
                return 当前.方法[名]
            当前 = self.类表.get(当前.父类) if 当前.父类 else None
        return None

    def _实例定义(self, t):
        if t.名 == "实例":
            return self.类表.get(t.参数)
        return None

    def _找构造(self, 定义):
        """子类没写构造时，用父类的（与运行期一致）。"""
        见 = set()
        当前 = 定义
        while 当前 is not None and 当前.名 not in 见:
            见.add(当前.名)
            if 当前.构造 is not None:
                return 当前.构造
            当前 = self.类表.get(当前.父类) if 当前.父类 else None
        return None

    def _参数类型(self, 声明, 节点_, 说明="参数"):
        t = _解析类型名(声明, self.类表, self.枚举表, self.协议表)
        return t

    def _检查参数表(self, 参数):
        """返回 [(名, 类型, 有默认)]，并把默认值的类型校验一遍。"""
        出 = []
        见过默认 = False
        for p in 参数:
            声明 = p.get("类型")
            t = _解析类型名(声明, self.类表, self.枚举表, self.协议表) if 声明 else 任意
            有默认 = p.get("默认") is not None
            if 有默认:
                见过默认 = True
                实际 = self.求值(p["默认"])
                n = type("x", (), {"行": p["行"], "列": p["列"]})()
                if not 可赋(t, 实际, self.类表):
                    self.报错(
                        f"参数 `{p['名']}` 的默认值是「{_描述(实际)}」，"
                        f"和声明的「{_描述(t)}」不符", n,
                        "默认值必须符合参数声明的类型")
            elif 见过默认:
                n = type("x", (), {"行": p["行"], "列": p["列"]})()
                self.报错(f"参数 `{p['名']}` 没默认值，却排在带默认值的参数后面",
                          n, "把带默认值的参数放最后，否则调用时对不上号")
            出.append((p["名"], t, 有默认))
        return 出

    # ------------------------------------------------------------ 程序

    def 检查程序(self, 树):
        self.构建工程 = bool(getattr(树, "构建工程", False))
        global 当前协议表
        当前协议表 = self.协议表
        for n in 树.语句:
            if n.种类 == "协议":
                self._登记协议(n)
        self._预扫描(树.语句)
        for 语句 in 树.语句:
            self.语句(语句)
        return self.错误

    def _预扫描(self, 语句列表):
        """先把所有声明的名字登记好，这样函数可以互相调用、可以递归。"""
        for n in 语句列表:
            种 = n.种类
            if 种 == "定义":
                参 = []
                for p in n.参数:
                    t = _解析类型名(p.get("类型"), self.类表, self.枚举表, self.协议表) \
                        if p.get("类型") else 任意
                    参.append((p["名"], t, p.get("默认") is not None))
                返回 = _解析类型名(n.返回类型, self.类表, self.枚举表, self.协议表) \
                    if n.返回类型 else 未知
                self.定义(n.名, 函数型(参, 返回))
            elif 种 == "类":
                self._登记类(n)
            elif 种 == "结构":
                self._登记结构(n)
            elif 种 == "枚举":
                成员 = {}
                for m in n.成员:
                    载荷 = [_解析类型名(f[1], self.类表, self.枚举表, self.协议表)
                            if f[1] else 任意 for f in m.字段]
                    成员[m.名] = 载荷
                self.枚举表[n.名] = 成员
                self.定义(n.名, 枚举型(n.名))
            elif 种 == "常量定义":
                t = _解析类型名(n.类型, self.类表, self.枚举表, self.协议表) \
                    if n.类型 else 未知
                self.定义(n.名, t, 常量=True)
            elif 种 == "导入":
                别名 = n.别名 or n.模块
                if n.模块 not in 标准库:
                    self.报错(f"没有叫 `{n.模块}` 的标准库模块", n,
                              _标准库提示(n.模块))
                self.定义(别名, 模块型(n.模块))
            elif 种 == "从导入":
                if n.模块 not in 标准库:
                    self.报错(f"没有叫 `{n.模块}` 的标准库模块", n,
                              _标准库提示(n.模块))
                for 名, 别 in n.名字:
                    self.定义(别 or 名, 任意)
            elif 种 == "c块":
                for 项 in (getattr(n, "导出", None) or []):
                    if getattr(项, "函数", False):
                        参 = []
                        for p in 项.参数:
                            t = _解析类型名(p.get("类型"), self.类表, self.枚举表,
                                          self.协议表) if p.get("类型") else 任意
                            参.append((p["名"], t, False))
                        返回 = _解析类型名(项.返回类型, self.类表, self.枚举表,
                                        self.协议表) if 项.返回类型 else 未知
                        self.定义(项.名, 函数型(参, 返回))
                    else:
                        t = _解析类型名(项.类型, self.类表, self.枚举表,
                                      self.协议表) if 项.类型 else 任意
                        self.定义(项.名, t, 常量=True)

    def _登记协议(self, n):
        """协议只记签名：方法名 -> 函数类型。"""
        签名 = {}
        for m in n.成员:
            参 = []
            for p in m.参数:
                t = _解析类型名(p.get("类型"), self.类表, self.枚举表,
                                self.协议表) if p.get("类型") else 任意
                参.append((p["名"], t, p.get("默认") is not None))
            返回 = _解析类型名(m.返回类型, self.类表, self.枚举表,
                              self.协议表) if m.返回类型 else 任意
            签名[m.名] = 函数型(参, 返回)
        self.协议表[n.名] = 签名

    def _登记结构(self, n):
        """`结构 粒子`：纯数据，只有字段，没有父类/方法/属性。

        它和「类」共用 `类表` 和 `类信息`，只在 `是结构` 上分开 ——
        这样字段查找、赋值检查、进容器这些逻辑全都白拿一份。
        """
        定义 = 类信息(n.名)
        定义.是结构 = True
        if n.名 in self.类表:
            self.报错(f"`{n.名}` 这个名字已经定义过了（结构会和同名类/结构撞车）", n,
                      "结构名换一个；一个名字只能是一样东西")
            return
        self.类表[n.名] = 定义
        self.定义(n.名, 类值型(n.名))
        for 成员 in n.成员:
            if 成员.名 in 定义.字段:
                self.报错(f"结构 `{n.名}` 里有两个叫 `{成员.名}` 的字段", 成员)
                continue
            t = (_解析类型名(成员.类型, self.类表, self.枚举表, self.协议表)
                 if 成员.类型 else 任意)
            # 值类型装不下自己（大小会无限大）。指针/列表可以，结构不行。
            if t.名 == "实例" and t.参数 == n.名:
                self.报错(
                    f"结构 `{n.名}` 里不能直接放一个自己（值类型会无限大）", 成员,
                    "要串起来就用 `列表<" + n.名 + ">`，或者用「类」+ 引用")
                continue
            定义.字段[成员.名] = (t, False)

    def _句_结构(self, n):
        定义 = self.类表.get(n.名)
        if 定义 is None:
            return
        for 成员 in n.成员:
            if 成员.值 is None:
                continue
            值型 = self.求值(成员.值)
            声明型 = 定义.字段.get(成员.名, (任意, False))[0]
            if not 可赋(声明型, 值型, self.类表):
                self.报错(
                    f"字段 `{成员.名}` 声明为「{_描述(声明型)}」，"
                    f"默认值是「{_描述(值型)}」",
                    _位置(成员.行, 成员.列),
                    self._赋值提示(声明型, 值型))

    def _登记类(self, n):
        定义 = 类信息(n.名, n.父类)
        if n.父类 and n.父类 not in self.类表:
            self.报错(f"父类 `{n.父类}` 还没定义", n,
                      "先定义父类，再写 `继承`")
        self.定义(n.名, 类值型(n.名))
        新建 = n.名 not in self.类表
        if 新建:
            self.类表[n.名] = 定义
        else:
            定义 = self.类表[n.名]
            定义.父类 = n.父类
        for 成员 in n.成员:
            if 成员.种类 == "字段":
                t = _解析类型名(成员.类型, self.类表, self.枚举表, self.协议表) \
                    if 成员.类型 else None
                if t is None and 成员.默认 is not None:
                    t = 未知
                定义.字段[成员.名] = (t if t is not None else 任意,
                                  "只读" in 成员.修饰)
            elif 成员.种类 == "方法":
                if 成员.是构造:
                    定义.构造 = 成员
                    continue
                参 = []
                for p in 成员.参数:
                    t = _解析类型名(p.get("类型"), self.类表, self.枚举表, self.协议表) \
                        if p.get("类型") else 任意
                    参.append((p["名"], t, p.get("默认") is not None))
                返回 = _解析类型名(成员.返回类型, self.类表, self.枚举表, self.协议表) \
                    if 成员.返回类型 else 未知
                定义.方法[成员.名] = (函数型(参, 返回), 成员)
            elif 成员.种类 == "属性":
                t = _解析类型名(成员.类型, self.类表, self.枚举表, self.协议表) \
                    if 成员.类型 else 任意
                定义.属性[成员.名] = t
        self._查符合(n, 定义)

    def _查符合(self, n, 定义):
        """`类 配置 符合 可保存：` —— 编译期把方法对着协议核一遍。

        协议本身是结构性的（方法对得上就自动符合），所以 `符合` 只是一个
        「请帮我提前核一遍」的标注：不写也能用，写了就当场告诉你少谁。
        规范里这条叫 `符合声明`，类头和类体里都能写。
        """
        协议们 = getattr(n, "符合表", None) or []
        for 协议名 in 协议们:
            签名表 = self.协议表.get(协议名)
            if 签名表 is None:
                self.报错(f"没有叫 `{协议名}` 的协议", n,
                          "先把协议定义出来（`协议 名：` + 每行一个 `定义 方法名（参数）-> 返回类型`）")
                continue
            缺 = []
            不符 = []
            for 方法名, 要求 in 签名表.items():
                实 = self._找方法(定义, 方法名)
                if 实 is None:
                    缺.append(方法名)
                    continue
                实际签名 = 实[0]
                实参 = 实际签名.参数[0]
                求参 = 要求.参数[0]
                实返 = 实际签名.参数[1]
                求返 = 要求.参数[1]
                if len(实参) != len(求参):
                    不符.append(f"`{方法名}` 参数个数是 {len(实参)}，"
                              f"协议要 {len(求参)}")
                elif not 可赋(求返, 实返, self.类表):
                    不符.append(f"`{方法名}` 返回「{_描述(实返)}」，"
                              f"协议要「{_描述(求返)}」")
            if 缺:
                self.报错(
                    f"类 `{n.名}` 写着符合协议 `{协议名}`，但少了方法 "
                    + "、".join(f"`{m}`" for m in 缺), n,
                    f"把缺的方法补上；或者把 `符合 {协议名}` 去掉（协议是结构性的，不写也能用）")
            for 一条 in 不符:
                self.报错(f"类 `{n.名}` 的 {一条}，和协议 `{协议名}` 对不上", n,
                          "签名要和协议一字不差，否则用协议变量调用时会出错")

    # ------------------------------------------------------------ 语句

    def 语句(self, n):
        种 = n.种类
        self.当前行 = getattr(n, "行", 0)
        处理 = getattr(self, "_句_" + 种, None)
        if 处理 is not None:
            处理(n)
            return
        self.报错(f"类型检查器还不认识语句 `{种}`", n,
                  "这是检查器的缺口，不是你的代码写错了")

    def _句_构建工程(self, n):
        """`构建工程`：文件级口径，类型检查这一层没有语句要查。

        它打开的严格规则在 `检查程序` 里生效（未标注就记一条性能提示）。
        """
        self.构建工程 = True

    def _句_预声明(self, n):
        """`预声明 非 py / 非 全部`：纯声明，没有类型可查。

        违反规矩的情况在语法层就拦掉了（`声明 py` 直接报错），
        所以这里什么都不用做 —— 这也是它带来的那点提速的原因。
        """
        return

    def _句_特殊声明(self, n):
        """`特殊声明 幼儿`：只改报错怎么说，不产生任何类型约束。"""
        return

    def _句_帮助(self, n):
        """`帮助 名`：名字必须是内置函数 / 标准库函数 / 容器方法之一。"""
        if n.目标 is None:
            return
        from . import 帮助 as _帮助
        if _帮助.找(n.目标) is not None:
            return
        近 = _帮助.相似(n.目标)
        提示 = ("是不是想写：" + "、".join(f"`{x}`" for x in 近)
                if 近 else "写 `帮助` 看总览")
        if str(n.目标).strip().upper().startswith("ZY"):
            提示 = ("错误码分段：ZY1xxx 词法 · ZY2xxx 语法 · ZY3xxx 类型（ZY31xx 名称）"
                    " · ZY4xxx 导入与包 · ZY5xxx 运行 · ZY6xxx 还没做到。"
                    "拿不准就直接写 `帮助` 看总览。")
        self.报错(f"没有叫 `{n.目标}` 的内置函数或库函数", n, 提示)

    def _句_表达式语句(self, n):
        self.求值(n.值)

    def _句_显示(self, n):
        if n.值 is not None:
            self.求值(n.值)

    def _句_产出(self, n):
        """`产出 值`：只在协程里用，值什么类型都行（调用方按 任意 收）。"""
        if n.值 is not None:
            self.求值(n.值)

    def _句_写入(self, n):
        if not self.缓冲:
            self.报错("`写入` 只能写在 `构建 …：` 块里面", n,
                      "构建器写法：构建 文本： / 写入 “片段” / 显示 文本")
        self._必须是文本(self.求值(n.值), n.值, "写入")

    def _必须是文本(self, t, n, 场景):
        if 是任意(t) or t.名 == "文本":
            return
        self.报错(f"`{场景}` 只收「文本」，这里是「{_描述(t)}」", n,
                  "用 文本(值) 显式转换，幼雅不做隐式转换")

    def _句_赋值标注(self, n):
        声明型 = _解析类型名(n.类型, self.类表, self.枚举表, self.协议表)
        # 没写初值：按类型零值处理（数组最常这么写）
        值型 = 声明型 if getattr(n, "值", None) is None else self.求值(n.值)
        # `数组<整数, 8> 表 = [1, 2, 3]`：初值就是一串数字，按元素型收
        if (声明型.名 == "数组" and 声明型.参数
                and 值型.名 == "列表" and not 是任意(声明型.参数[0])):
            长 = 声明型.参数[1]
            if getattr(n.值, "元素", None) and len(n.值.元素) > 长:
                self.报错(
                    f"`{n.名}` 只开 {长} 个格子，初值却给了 "
                    f"{len(n.值.元素)} 个", n.值,
                    f"要么把长度改成 {len(n.值.元素)}，要么去掉多余的初值")
            值型 = 数组型(声明型.参数[0], 长)
        限制 = getattr(n, "限制", None) or []
        不可变 = self._校验限制(n, 声明型, 限制)
        if not 可赋(声明型, 值型, self.类表):
            self.报错(
                f"`{n.名}` 标的是「{_描述(声明型)}」，给的是「{_描述(值型)}」",
                n, self._赋值提示(声明型, 值型))
        旧 = self.查(n.名)
        if 旧 is None or 是任意(旧):
            self.定义(n.名, 声明型, 常量=不可变)

    def _校验限制(self, n, 声明型, 限制):
        """校验限制词，返回是否「不可变」。写在这儿的东西都必须真的产生效果。"""
        if not 限制:
            return False
        if not self.构建工程:
            self.报错("限制词只能写在 `构建工程` 文件里", n,
                      "去掉限制词，或者在第 1 行写 `构建工程`")
            return False
        常量值 = _数值常量(n.值)
        不可变 = False
        for 词, 参 in 限制:
            if 词 in ("非负", "正", "值域"):
                if not 是整数(声明型):
                    self.报错(f"`{词}` 只能用在整数上，这里是「{_描述(声明型)}」", n)
                    continue
            if 词 == "非负":
                if 常量值 is not None and 常量值 < 0:
                    self.报错(f"`{n.名}` 标了 `非负`，却赋了负数 {常量值}", n)
            elif 词 == "正":
                if 常量值 is not None and 常量值 <= 0:
                    self.报错(f"`{n.名}` 标了 `正`，却赋了 {常量值}（要 > 0）", n)
            elif 词 == "值域":
                if len(参) != 2 or 参[0] > 参[1]:
                    self.报错("`值域(下, 上)` 要写两个数，且下 <= 上", n,
                              "例如 `值域(0, 255) 整数32 像素 = 0`")
                    continue
                下, 上 = 参
                if 常量值 is not None and not (下 <= 常量值 <= 上):
                    self.报错(f"`{n.名}` 的值域是 [{下}, {上}]，"
                              f"却赋了 {常量值}", n)
            elif 词 == "对齐":
                if len(参) != 1 or 参[0] not in (1, 2, 4, 8, 16, 32, 64):
                    self.报错("`对齐(n)` 的 n 只能是 1/2/4/8/16/32/64", n)
            elif 词 in ("不可变", "只读"):
                不可变 = True
            elif 词 == "非零":
                if not 是整数(声明型):
                    self.报错("`非零` 只能用在整数上", n)
                elif 常量值 is not None and 常量值 == 0:
                    self.报错(f"`{n.名}` 标了 `非零`，却赋了 0", n)
            elif 词 in ("偶", "奇"):
                if not 是整数(声明型):
                    self.报错(f"`{词}` 只能用在整数上", n)
                elif 常量值 is not None:
                    if 词 == "偶" and 常量值 % 2 != 0:
                        self.报错(f"`{n.名}` 标了 `偶`，却赋了奇数 {常量值}", n)
                    if 词 == "奇" and 常量值 % 2 == 0:
                        self.报错(f"`{n.名}` 标了 `奇`，却赋了偶数 {常量值}", n)
            elif 词 == "无符号":
                if not 是整数(声明型):
                    self.报错("`无符号` 只能用在整数上", n)
                elif 常量值 is not None and 常量值 < 0:
                    self.报错(f"`{n.名}` 标了 `无符号`，却赋了负数 {常量值}", n)
            elif 词 == "紧凑":
                if not 是整数(声明型):
                    self.报错("`紧凑` 只能用在整数上", n)
            elif 词 == "不重叠":
                if 声明型.名 != "数组":
                    self.报错("`不重叠` 只能用在定长数组上", n,
                              "它对应 C 的 `restrict`：承诺这块内存没有别的指针"
                              "会同时指过来，编译器才敢放开向量化")
            elif 词 == "不越界":
                if not (set(w for w, _ in 限制) & {"值域", "非负", "正"}):
                    self.报错("`不越界` 要跟 `值域(下, 上)` / `非负` / `正` 一起写", n)
            else:
                self.报错(f"不认识的限制词 `{词}`", n)
        return 不可变

    def _句_赋值(self, n):
        值型 = self.求值(n.值)
        运算 = getattr(n, "运算符", "=")
        if 运算 != "=":
            旧 = self.读目标(n.目标)
            if 旧 is not None and not 是任意(旧):
                字面 = 运算[:-1]
                结果 = self._算(字面, 旧, 值型, n.目标)
                if 结果 is 未知:
                    return
                值型 = 结果
        self.写目标(n.目标, 值型, n)

    def 读目标(self, 目标):
        种 = 目标.种类
        if 种 == "标识符":
            return self.查(目标.名)
        if 种 == "取成员":
            return self.求值(目标)
        if 种 == "取索引":
            return self.求值(目标)
        return 任意

    def 写目标(self, 目标, 值型, 上下文):
        种 = 目标.种类

        if 种 == "标识符":
            名 = 目标.名
            旧 = self.查(名)
            if 旧 is None:
                # 函数体内给字段赋值：裸名即字段
                if self.当前类 is not None:
                    字段 = self._找字段(self.当前类, 名)
                    if 字段 is not None:
                        self._查字段可写(字段, 值型, 名, 上下文)
                        return
                self.定义(名, 值型)
                return
            if self.是常量(名):
                self.报错(f"`{名}` 是常量，定义之后不能改", 目标,
                          "要改就用普通变量：`名 = 值`")
                return
            if 旧.名 == "内置":
                # 内置名字可以被子变量遮住（字典、集合 都是常用名）
                self.定义(名, 值型)
                return
            if 是任意(旧):
                self.更新类型(名, 值型)
                return
            if not 可赋(旧, 值型, self.类表):
                self.报错(
                    f"`{名}` 原本是「{_描述(旧)}」，现在给的是「{_描述(值型)}」",
                    上下文, self._赋值提示(旧, 值型))
                return
            if 旧.名 == "未知":
                self.更新类型(名, 值型)
            elif 可赋(值型, 旧) is False:
                self.更新类型(名, 值型)
            return

        if 种 == "取成员":
            对象型 = self.求值(目标.对象)
            if 是在求空(对象型):
                self.报错(
                    f"「{_描述(对象型)}」可能是「空」，直接取 `{目标.名}` 会在"
                    f"运行期炸", 目标,
                    f"先判断 `如果 x 是 空：`，或者用空安全写法 `x?.{目标.名}`")
                return
            定义 = self._实例定义(对象型)
            if 定义 is not None:
                字段 = self._找字段(定义, 目标.名)
                if 字段 is not None:
                    self._查字段可写(字段, 值型, 目标.名, 上下文)
                    return
                属性 = self._找属性(定义, 目标.名)
                if 属性 is not None:
                    if not 可赋(属性, 值型, self.类表):
                        self.报错(
                            f"属性 `{目标.名}` 是「{_描述(属性)}」，"
                            f"不能写「{_描述(值型)}」", 上下文)
                    return
                # 成员里没声明：当作动态字段，第一次赋值就定型（与运行期一致）
                定义.字段[目标.名] = (值型, False)
                return
            return

        if 种 == "取索引":
            对象型 = self.求值(目标.对象)
            键型 = self.求值(目标.索引)
            if 对象型.名 == "数组":
                元素 = 对象型.参数[0]
                self._要求整数(键型, 目标.索引, "数组下标的")
                if not 可赋(元素, 值型, self.类表):
                    self.报错(
                        f"这个数组装的是「{_描述(元素)}」，"
                        f"塞不进「{_描述(值型)}」", 上下文)
                return
            if 对象型.名 == "列表":
                self._要求整数(键型, 目标.索引, "列表下标的")
                if not 可赋(对象型.参数, 值型, self.类表):
                    self.报错(
                        f"这个列表装的是「{_描述(对象型.参数)}」，"
                        f"塞不进「{_描述(值型)}」", 上下文)
                return
            if 对象型.名 == "字典":
                self._要求键(对象型, 键型, 目标.索引)
                if not 可赋(对象型.参数[1], 值型, self.类表):
                    self.报错(
                        f"这个字典的值是「{_描述(对象型.参数[1])}」，"
                        f"塞不进「{_描述(值型)}」", 上下文)
                return
            return

        self.报错(f"不能给 `{种}` 赋值", 上下文)

    def _查字段可写(self, 字段, 值型, 名, 上下文):
        字段类型, 只读 = 字段
        if 只读:
            self.报错(f"字段 `{名}` 是只读的（`只读` 或 `常`）", 上下文,
                      "只读字段只能在声明时给默认值")
            return
        if not 可赋(字段类型, 值型, self.类表):
            self.报错(
                f"字段 `{名}` 声明为「{_描述(字段类型)}」，"
                f"不能写「{_描述(值型)}」", 上下文, self._赋值提示(字段类型, 值型))

    def _赋值提示(self, 旧, 新):
        if 旧.名 == "文本" or 新.名 == "文本":
            return "文本不跟数字混：用 文本(数值) 或 整数(文本) 显式转换"
        if 是数字(旧) and 是数字(新):
            return "整数和小数是两个类型：用 小数(值) 或 取整(值) 转换"
        if 是整数(旧) and 是小数型(新):
            return "小数转整数会丢精度，请显式写 取整(值) 或 四舍五入(值)"
        return ""

    def _成员提示(self, 定义):
        名 = list(定义.字段) + list(定义.属性) + list(定义.方法)
        if not 名:
            return ""
        return "这个类里有：" + "、".join(名)

    def _要求整数(self, t, n, 场景=""):
        if 是任意(t) or 可赋(整数, t):
            return
        self.报错(f"{场景}必须是「整数」，这里是「{_描述(t)}」", n,
                  "幼雅允许负数下标（-1 是最后一个），但必须是整数")

    def _要求键(self, 字典型_, 键型, n):
        if 是任意(键型):
            return
        键声明 = 字典型_.参数[0] if 字典型_.参数 else 任意
        if not 可赋(键声明, 键型, self.类表):
            self.报错(f"这个字典的键是「{_描述(键声明)}」，"
                      f"不能用「{_描述(键型)}」查", n)

    def _句_自增(self, n):
        旧 = self.读目标(n.目标)
        if 旧 is not None and not 是任意(旧) and not 是数字(旧):
            self.报错(f"`{_描述(旧)}` 不能自增，只有数字可以", n)
        self.写目标(n.目标, 整数 if (旧 is None or 是任意(旧)) else 旧, n)

    def _句_常量定义(self, n):
        值型 = self.求值(n.值)
        声明 = _解析类型名(n.类型, self.类表, self.枚举表, self.协议表) if n.类型 else None
        if 声明 is not None and not 可赋(声明, 值型, self.类表):
            self.报错(f"常量 `{n.名}` 声明为「{_描述(声明)}」，"
                      f"给的是「{_描述(值型)}」", n, self._赋值提示(声明, 值型))
            值型 = 声明
        self.定义(n.名, 声明 or 值型, 常量=True)

    def _句_如果(self, n):
        for 条件, 体 in n.分支:
            self._要求布尔(self.求值(条件), 条件, "如果的条件")
            self._子块(体)
        if n.否则 is not None:
            self._子块(n.否则)

    def _要求布尔(self, t, n, 场景="条件"):
        if 是任意(t) or t.名 == "布尔":
            return
        self.报错(f"{场景}必须是「布尔」，这里是「{_描述(t)}」", n,
                  "幼雅没有真值判断：空列表、0、空文本都不算假，"
                  "请写明确比较，比如 `长度(列表) > 0`")

    def _句_循环(self, n):
        if n.条件 is not None:
            self._要求布尔(self.求值(n.条件), n.条件, "循环的条件")
        self.循环深度 += 1
        self._子块(n.体)
        self.循环深度 -= 1

    def _句_c块(self, n):
        """`c` 块：C 代码不查，只核对桥指令。

        `导入幼雅` 的名字得在幼雅里真的有（且是全局，函数里的局部 C 够不着）；
        `导出幼雅` 的名字已在 _预扫描 里按手写签名登记成可调用的函数/常量。
        """
        导入 = getattr(n, "导入", None)
        for 名 in (导入 if isinstance(导入, list) else (["全部"] if 导入 else [])):
            if 名 in ("全局", "全部", "*"):
                continue
            if self.作用域 and 名 not in self.作用域[0]:
                self.报错(
                    f"`导入幼雅 {名}`：幼雅这边没有叫 `{名}` 的全局变量", n,
                    "只能导入文件最外层的变量；函数里的局部变量 C 看不到")

    def _句_汇编块(self, n):
        # 汇编片段不在类型系统里，编译器也无法替它推断。
        # 只做一件事：挡住「普通文件里写汇编」，因为普通模式不保证生成 C。
        if not self.构建工程:
            self.报错("`汇编` 只能写在 `构建工程` 文件里", n,
                      "普通文件走解释器，没有地方放机器指令；"
                      "要内联汇编就在第 1 行写 `构建工程`")

    def _句_py块(self, n):
        """`py` 块里跑到外面的名字，类型一律当「任意」——那边推不出来。

        写了 `导出幼雅 a, b` 就只认这几个；没写就是块里新建的全带回来。
        """
        try:
            树 = ast.parse(n.源)
        except SyntaxError as e:
            self.报错(
                f"`{getattr(n, '语言', 'py')}` 块里的 Python 语法错了：{e.msg}", n,
                f"块内第 {e.lineno} 行：{(e.text or '').strip()}"
                if e.text else "整段必须是能直接喂给 Python 的代码")
            return
        名们 = []
        for 结 in ast.walk(树):
            if isinstance(结, ast.Name) and isinstance(结.ctx, ast.Store):
                名们.append(结.id)
            elif isinstance(结, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                名们.append(结.name)
            elif isinstance(结, ast.alias):
                名们.append(结.asname or 结.name.split(".")[0])
            elif isinstance(结, ast.arg):
                名们.append(结.arg)
        导出 = getattr(n, "导出", None)
        if isinstance(导出, list):
            名们 = list(导出)
        for 名 in dict.fromkeys(名们):
            if not (名.isidentifier() and not 名.startswith("_")):
                continue
            if self.查(名) is None:
                self.定义(名, 任意)
            else:
                self.更新类型(名, 任意)

    def _句_遍历(self, n):
        可迭型 = self.求值(n.可迭代)
        元素 = self._元素类型(可迭型, n.可迭代)
        self.循环深度 += 1
        self.作用域.append({})
        self.定义(n.变量, 元素)
        for 语句 in n.体:
            self.语句(语句)
        self.作用域.pop()
        self.循环深度 -= 1

    def _句_并行遍历(self, n):
        """`并行 遍历 表 中 项 ：`——类型上跟普通遍历一样，只是丢给多核去跑。"""
        self._句_遍历(n)

    def _元素类型(self, t, n):
        if 是任意(t):
            return 任意
        if t.名 == "列表":
            return t.参数 or 任意
        if t.名 == "集合":
            return t.参数 or 任意
        if t.名 == "元组":
            return 合并(*t.参数) if t.参数 else 任意
        if t.名 == "字典":
            return t.参数[0] if t.参数 else 任意
        if t.名 == "文本":
            return 文本
        if t.名 == "数组" and t.参数:
            return t.参数[0]           # 定长数组按元素走
        if t.名 == "实例" and t.参数:
            定义 = self.类表.get(t.参数)
            for 名 in ("每个", "迭代"):
                方法 = self._找方法(定义, 名) if 定义 is not None else None
                if 方法 is not None:
                    签名 = 方法[0]
                    参数对 = 签名.参数 if 签名.名 == "函数" else ()
                    参表 = 参数对[0] if 参数对 else ()
                    返回 = 参数对[1] if len(参数对) > 1 else 任意
                    if 参表:
                        self.报错(f"`{名}()` 不能带参数，"
                                  "`遍历` 只调它一次拿容器", n)
                        return 未知
                    if 是任意(返回):
                        return 任意
                    return self._元素类型(返回, n)
            if 定义 is not None:
                self.报错(f"「{定义.名}」不能用 `遍历`", n,
                          "给类加一个 `每个()` 方法，返回列表/元组/"
                          "集合/字典/文本")
                return 未知
        self.报错(f"「{_描述(t)}」不能用 `遍历`", n,
                  "能遍历的：列表、元组、字典（遍历键）、集合、文本")
        return 未知

    def _句_跳出(self, n):
        if self.循环深度 == 0:
            self.报错("`跳出` 只能写在循环里", n)

    def _句_继续(self, n):
        if self.循环深度 == 0:
            self.报错("`继续` 只能写在循环里", n)

    def _句_返回(self, n):
        if not self.函数栈:
            self.报错("`返回` 只能写在函数或方法里", n,
                      "顶层要结束程序用 `完成`")
            return
        当前 = self.函数栈[-1]
        值型 = self.求值(n.值) if n.值 is not None else 空
        声明 = 当前["返回"]
        if 声明.名 == "未知":
            当前["返回"] = 值型
            return
        if 值型.名 == "空" and 声明.名 != "空" and not 是任意(声明):
            self.报错(
                f"这个函数声明返回「{_描述(声明)}」，但这里 `返回` 是空的", n,
                "要么返回值，要么把返回类型改成 `空`")
            return
        if not 可赋(声明, 值型, self.类表):
            self.报错(
                f"声明返回「{_描述(声明)}」，实际返回「{_描述(值型)}」", n,
                self._赋值提示(声明, 值型))

    def _句_定义(self, n):
        if id(n) in self.已检查函数:
            return
        self.已检查函数.add(id(n))
        签名 = self.查(n.名)
        if 签名 is None or 签名.名 != "函数":
            签名 = 函数型([])
        参数表 = 签名.参数[0] if 签名.参数 else []
        返回声明 = 签名.参数[1] if 签名.参数 else 未知

        # 参数默认值也要查
        self.作用域.append({})
        for p in n.参数:
            声明 = _解析类型名(p.get("类型"), self.类表, self.枚举表, self.协议表) \
                if p.get("类型") else 任意
            if p.get("默认") is not None:
                实际 = self.求值(p["默认"])
                if not 可赋(声明, 实际, self.类表):
                    假节点 = _位置(p["行"], p["列"])
                    self.报错(
                        f"参数 `{p['名']}` 的默认值是「{_描述(实际)}」，"
                        f"声明是「{_描述(声明)}」", 假节点)
            self.定义(p["名"], 声明)

        旧栈 = self.函数栈
        self.函数栈 = 旧栈 + [{"名": n.名, "返回": 返回声明}]
        旧类 = self.当前类
        for 语句 in n.体:
            self.语句(语句)
        实际返回 = self.函数栈[-1]["返回"]
        self.函数栈 = 旧栈
        self.当前类 = 旧类
        self.作用域.pop()

        # 返回类型没写，就用推出来的
        if n.返回类型 is None and 实际返回.名 not in ("未知",) and 签名.参数:
            参 = 签名.参数[0]
            self.更新类型(n.名, 函数型(参, 实际返回))

    def _句_类(self, n):
        定义 = self.类表.get(n.名)
        if 定义 is None:
            return
        旧类 = self.当前类
        for 成员 in n.成员:
            self.当前类 = 定义
            if 成员.种类 == "字段":
                if 成员.默认 is not None:
                    值型 = self.求值(成员.默认)
                    声明 = 定义.字段.get(成员.名, (任意, False))[0]
                    if not 可赋(声明, 值型, self.类表):
                        假节点 = _位置(成员.行, 成员.列)
                        self.报错(
                            f"字段 `{成员.名}` 声明为「{_描述(声明)}」，"
                            f"默认值是「{_描述(值型)}」", 假节点,
                            self._赋值提示(声明, 值型))
                    elif 定义.字段.get(成员.名, (None,))[0] is 任意:
                        定义.字段[成员.名] = (值型, "只读" in 成员.修饰)
            elif 成员.种类 == "方法":
                self._检查方法(定义, 成员)
            elif 成员.种类 == "属性":
                self._检查属性(定义, 成员)
        self.当前类 = 旧类

    def _检查方法(self, 定义, 成员):
        if id(成员) in self.已检查函数:
            return
        self.已检查函数.add(id(成员))
        self.作用域.append({})
        参 = []
        for p in 成员.参数:
            声明 = _解析类型名(p.get("类型"), self.类表, self.枚举表, self.协议表) \
                if p.get("类型") else 任意
            if p.get("默认") is not None:
                实际 = self.求值(p["默认"])
                if not 可赋(声明, 实际, self.类表):
                    self.报错(
                        f"参数 `{p['名']}` 默认值「{_描述(实际)}」"
                        f"不符合声明「{_描述(声明)}」",
                        _位置(p["行"], p["列"]))
            self.定义(p["名"], 声明)
            参.append((p["名"], 声明, p.get("默认") is not None))

        if 成员.是构造:
            返回声明 = 实例型(定义.名)
        elif 成员.返回类型:
            返回声明 = _解析类型名(成员.返回类型, self.类表, self.枚举表, self.协议表)
        else:
            返回声明 = 未知

        旧栈 = self.函数栈
        旧类 = self.当前类
        self.函数栈 = 旧栈 + [{"名": f"{定义.名}.{成员.名}", "返回": 返回声明}]
        self.当前类 = 定义
        for 语句 in 成员.体:
            self.语句(语句)
        实际返回 = self.函数栈[-1]["返回"]
        self.函数栈 = 旧栈
        self.当前类 = 旧类
        self.作用域.pop()

        if 成员.是构造:
            return
        if 成员.返回类型 is None and 实际返回.名 != "未知":
            定义.方法[成员.名] = (函数型(参, 实际返回), 成员)

    def _检查属性(self, 定义, 成员):
        if id(成员) in self.已检查函数:
            return
        self.已检查函数.add(id(成员))
        声明 = 定义.属性.get(成员.名, 任意)
        if 成员.取 is not None:
            self.作用域.append({})
            旧栈 = self.函数栈
            旧类 = self.当前类
            self.函数栈 = 旧栈 + [{"名": f"{定义.名}.{成员.名}", "返回": 声明}]
            self.当前类 = 定义
            for 语句 in 成员.取:
                self.语句(语句)
            self.函数栈 = 旧栈
            self.当前类 = 旧类
            self.作用域.pop()
        if 成员.设 is not None:
            self.作用域.append({})
            旧栈 = self.函数栈
            旧类 = self.当前类
            self.函数栈 = 旧栈 + [{"名": f"{定义.名}.{成员.名}", "返回": 空}]
            self.当前类 = 定义
            if 成员.设参:
                self.定义(成员.设参, 声明)
            for 语句 in 成员.设:
                self.语句(语句)
            self.函数栈 = 旧栈
            self.当前类 = 旧类
            self.作用域.pop()

    def _句_枚举(self, n):
        pass  # 预扫描已经登记

    def _句_协议(self, n):
        pass    # 协议在 _登记协议 里就办完了

    def _句_串(self, n):
        # `串` 是语法糖拼出来的一串语句（目前只有 `使用` 会用）。
        # 运行时它们和前后文在同一个环境里，所以这里也不能另起作用域 ——
        # 否则 `使用 流 = …：` 里的 `流` 出块就"消失"了。
        for 语句 in n.语句:
            self.语句(语句)

    def _句_试错(self, n):
        self._子块(n.体)
        for 类型名, 变量名, 体 in n.处理:
            self.作用域.append({})
            if 类型名 and 类型名 not in self.类表:
                pass  # 自定义错误类型暂不强制
            if 变量名:
                self.定义(变量名, 错误对象)
            for 语句 in 体:
                self.语句(语句)
            self.作用域.pop()
        if n.最终 is not None:
            self._子块(n.最终)

    def _句_抛出(self, n):
        self.求值(n.值)

    def _句_重抛(self, n):
        pass

    def _句_断言(self, n):
        self._要求布尔(self.求值(n.条件), n.条件, "断言的条件")
        if n.消息 is not None:
            self._必须是文本(self.求值(n.消息), n.消息, "断言的消息")

    def _句_延迟(self, n):
        self._子块(n.体)

    def _句_使用(self, n):
        值型 = self.求值(n.值)
        # 和运行时一致：`使用 名 = 表达式：` 就是「赋值 + 试错/最终关掉」，
        # 名字落在当前作用域里，出块之后仍然可见（只是资源已经关了）。
        self.定义(n.变量, 值型)
        self.作用域.append({})
        for 语句 in n.体:
            self.语句(语句)
        self.作用域.pop()

    def _句_完成(self, n):
        pass

    def _句_导入(self, n):
        pass  # 预扫描已登记

    def _句_从导入(self, n):
        pass

    def _句_构建(self, n):
        self.缓冲.append(n.名)
        self.作用域.append({})
        for 语句 in n.体:
            self.语句(语句)
        self.作用域.pop()
        self.缓冲.pop()
        self.定义(n.名, 文本)

    def _句_解构赋值(self, n):
        值型 = self.求值(n.值)
        目标们 = n.目标
        if 值型.名 == "元组" and len(值型.参数) == len(目标们):
            for 目标, 元素 in zip(目标们, 值型.参数):
                self.写目标(目标, 元素, n)
            return
        if 值型.名 == "列表":
            for 目标 in 目标们:
                self.写目标(目标, 值型.参数 or 任意, n)
            return
        if 是任意(值型):
            for 目标 in 目标们:
                self.写目标(目标, 任意, n)
            return
        self.报错(f"「{_描述(值型)}」不能拆成 {len(目标们)} 个变量", n)

    def _句_匹配(self, n):
        目标型 = self.求值(n.目标)
        for 模式, 体 in n.分支:
            self.作用域.append({})
            self._检查模式(模式, 目标型, n)
            for 语句 in 体:
                self.语句(语句)
            self.作用域.pop()
        if n.否则 is not None:
            self._子块(n.否则)
        elif 目标型.名 == "枚举":
            成员表 = self.枚举表.get(目标型.参数, {})
            写过 = set()
            for 模式, _ in n.分支:
                if 模式.种类 == "枚举模式" and 模式.枚举 == 目标型.参数:
                    写过.add(模式.成员)
            漏 = [m for m in 成员表 if m not in 写过]
            if 漏:
                self.报错(
                    f"`匹配` 没有覆盖 `{目标型.参数}` 的所有情形，漏了："
                    + "、".join(漏), n,
                    "补上这些 `情形`，或者加一个 `否则：` 兜底")

    def _检查模式(self, 模式, 目标型, 上下文):
        if 模式.种类 == "枚举模式":
            枚举名 = 模式.枚举
            if 枚举名 not in self.枚举表:
                self.报错(f"没有叫 `{枚举名}` 的枚举", 模式,
                          "现有枚举：" + ("、".join(self.枚举表) or "无"))
                return
            if 目标型.名 == "枚举" and 目标型.参数 != 枚举名:
                self.报错(f"正在匹配「{目标型.参数}」，"
                          f"却写了「{枚举名}」的成员", 模式)
            if 模式.成员 not in self.枚举表[枚举名]:
                self.报错(f"枚举 `{枚举名}` 里没有成员 `{模式.成员}`", 模式,
                          "可用成员：" + "、".join(self.枚举表[枚举名]))
                return
            载荷 = self.枚举表[枚举名][模式.成员]
            if len(模式.绑定) != len(载荷):
                if 载荷:
                    self.报错(
                        f"`{枚举名}.{模式.成员}` 带 {len(载荷)} 个载荷，"
                        f"这里绑定了 {len(模式.绑定)} 个", 模式,
                        "有载荷就要写括号绑定，例如 `情形 圆(半径)：`")
                elif 模式.绑定:
                    self.报错(f"`{枚举名}.{模式.成员}` 没有载荷，"
                              f"不能写括号", 模式)
                return
            for 名, t in zip(模式.绑定, 载荷):
                self.定义(名, t)
            return

        if 模式.种类 == "字面模式":
            模式型 = self.求值(模式.值)
            if not (是任意(目标型) or 是任意(模式型)) and \
                    not 可赋(目标型, 模式型, self.类表) and \
                    not 可赋(模式型, 目标型, self.类表):
                self.报错(f"用「{_描述(模式型)}」去匹配「{_描述(目标型)}」，"
                          f"永远匹配不上", 模式)
            return

    def _子块(self, 语句列表):
        self.作用域.append({})
        for 语句 in 语句列表:
            self.语句(语句)
        self.作用域.pop()

    # ------------------------------------------------------------ 表达式

    def 求值(self, n):
        种 = n.种类
        处理 = getattr(self, "_式_" + 种, None)
        if 处理 is None:
            self.报错(f"类型检查器还不认识表达式 `{种}`", n)
            return 未知
        t = 处理(n)
        # 缓存推断结果：C 后端（后端C.py）靠它拿每个表达式的类型
        n._类型 = t
        return t

    def _式_常量(self, n):
        v = n.值
        if v is None:
            return 空
        if isinstance(v, bool):
            return 布尔
        if isinstance(v, int):
            return 整数
        if isinstance(v, float):
            return 小数
        if isinstance(v, str):
            return 文本
        if isinstance(v, (list, tuple, set)):
            return 列表型()
        return 任意

    def _式_文本(self, n):
        for 片 in n.片段:
            if 片[0] == "字面":
                continue
            self.求值(片[1])
        return 文本

    def _式_标识符(self, n):
        t = self.查(n.名)
        if t is None:
            self.报错(f"`{n.名}` 没有定义", n, self._未定义提示(n.名))
            return 未知
        if t.名 == "内置":
            return t
        return t

    def _未定义提示(self, 名):
        # 名字正好是标准库 / 自己装的库：多半是忘了 `导入`
        标 = _是标准库名(名)
        if 标:
            return f"`{名}` 是标准库，先在文件最上面写一行 `导入 {名}`"
        库 = _是自己装的库名(名)
        if 库:
            return f"`{名}` 是 `库/` 里的库，先写 `导入 {名}`；看它有什么：`帮助 {名}`"
        像 = _像标准库名(名)
        if 像:
            return f"是不是想写 `{像}`？它是标准库，先写一行 `导入 {像}`"
        候选 = []
        for 层 in reversed(self.作用域):
            候选.extend(层.keys())
        if self.当前类 is not None:
            候选.extend(self.当前类.字段.keys())
        近似 = [x for x in 候选 if 名 in x or x in 名]
        if not 近似 and len(名) >= 2:
            # 只差一个字（`总树` / `总数`）也该认出来：按共同字数 + 长度差挑
            共同 = set(名)
            近似 = [x for x in 候选
                    if len(x) == len(名) and len(共同 & set(x)) >= len(名) - 1]
        if 近似:
            return "是不是想写：" + "、".join(sorted(set(近似))[:3])
        建议 = self._相近关键字(名)
        if 建议:
            return "没有这个名字。是不是想写：" + "、".join(f"`{x}`" for x in 建议)
        return "先赋值再使用；幼雅没有隐式声明"

    def _相近关键字(self, 名):
        """名字打错时，从关键字和内置函数里挑最像的几个（只在长度不悬殊时给）。"""
        from .词法 import 关键字集
        池 = set(关键字集) | set(_内置签名.keys())
        池.discard(名)
        候选 = []
        for x in 池:
            if len(x) != len(名) or len(名) < 2:
                continue
            同 = sum(1 for a, b in zip(名, x) if a == b)
            # 差一个字、而且第一个字还对得上 —— 这种才叫「敲错了」；
            # 差得远的宁可不猜，也别把人往沟里带。
            if 同 == len(名) - 1 and 名[:1] == x[:1]:
                候选.append((同, x))
        候选.sort(reverse=True)
        return [x for _, x in 候选[:3]]

    def _式_列表(self, n):
        们 = [self.求值(x) for x in n.元素]
        return 列表型(容器元素(*们))

    def _式_元组(self, n):
        return 元组型([self.求值(x) for x in n.元素])

    def _式_字典(self, n):
        键们 = []
        值们 = []
        for k, v in n.对:
            键们.append(self.求值(k))
            值们.append(self.求值(v))
        return 字典型(容器元素(*键们), 容器元素(*值们))

    def _式_二元(self, n):
        op = n.op
        左 = self.求值(n.左)
        # 逻辑运算：两边都要布尔，短路
        if op in ("与", "且", "&", "或", "或者", "|"):
            右 = self.求值(n.右)
            # `&` `|` 是双面手：两边都是整数 → 位运算；否则按布尔逻辑走
            if op in ("&", "|") and 是整数(左) and 是整数(右):
                return 整数
            self._要求布尔(左, n.左, f"`{op}` 左边")
            self._要求布尔(右, n.右, f"`{op}` 右边")
            return 布尔
        if op in ("^", "<<", ">>"):
            右 = self.求值(n.右)
            if 是整数(左) and 是整数(右):
                return 整数
            if 是任意(左) or 是任意(右):
                return 整数
            self.报错(f"位运算只吃整数：「{_描述(左)}」{op}「{_描述(右)}」不行", n,
                      "位与 & 位或 | 位异或 ^ 左移 << 右移 >> 都只接受整数")
            return 整数
        if op == "是":
            return self._是运算(n, 左)
        右 = self.求值(n.右)
        if op == "属于":
            return self._属于运算(n, 左, 右)
        return self._算(op, 左, 右, n)

    def _算(self, op, 左, 右, n):
        未知侧 = 是任意(左) or 是任意(右)

        if op == "+":
            if 是数字(左) and 是数字(右):
                if 是小数型(左) or 是小数型(右):
                    if 左.名 in ("小数32", "小数64") or 右.名 in ("小数32", "小数64"):
                        return 小数32 if "小数32" in (左.名, 右.名) else 小数
                    return 小数
                # 都是整数：结果取更宽的那个，两个都是 32 位才留在 32 位
                宽 = max(数值宽度(左), 数值宽度(右))
                if 宽 == 32:
                    return 无符号32 if (左.名 in _无符号 and 右.名 in _无符号) else 整数32
                return 整数
            if 左.名 == "文本" and 右.名 == "文本":
                return 文本
            if 左.名 == "列表" and 右.名 == "列表":
                return 列表型(合并(左.参数 or 任意, 右.参数 or 任意))
            if 左.名 == "元组" and 右.名 == "元组":
                return 元组型(list(左.参数 or ()) + list(右.参数 or ()))
            if 未知侧:
                return 任意
            self.报错(f"「{_描述(左)}」不能加「{_描述(右)}」", n,
                      "文本只能拼文本：用 文本(数值)；数字之间才能算术相加")
            return 未知

        if op in ("-", "*", "/", "//", "%", "**"):
            if 是数字(左) and 是数字(右):
                return self._数字结果(op, 左, 右)
            if op == "-" and 左.名 == "集合" and 右.名 == "集合":
                return 集合型(合并(左.参数 or 任意, 右.参数 or 任意))
            if op == "*":
                if 左.名 == "文本" and 可赋(整数, 右):
                    return 文本
                if 左.名 in ("列表",) and 可赋(整数, 右):
                    return 左
                if 左.名 == "元组" and 可赋(整数, 右):
                    return 左
            if op == "%" and 左.名 == "文本":
                return 文本
            if 未知侧:
                return 任意
            符号 = {"-": "相减", "*": "相乘", "/": "相除",
                  "//": "整除", "%": "取模", "**": "乘方"}[op]
            self.报错(f"「{_描述(左)}」不能和「{_描述(右)}」{符号}", n,
                      "这些运算只接受数字（文本用 + 拼接）")
            return 未知

        if op in ("==", "!="):
            if 未知侧:
                return 布尔
            if not (可赋(左, 右, self.类表) or 可赋(右, 左, self.类表)):
                if 左.名 not in ("整数", "小数") or 右.名 not in ("整数", "小数"):
                    self.报错(
                        f"拿「{_描述(左)}」和「{_描述(右)}」比相等，"
                        f"永远不相等", n,
                        "跨类型比较一般是笔误；真要判断类型用 `是` 或 类型()")
            return 布尔

        if op in ("<", ">", "<=", ">="):
            if 未知侧:
                return 布尔
            if 是数字(左) and 是数字(右):
                return 布尔
            if 左.名 == "文本" and 右.名 == "文本":
                return 布尔
            self.报错(f"「{_描述(左)}」和「{_描述(右)}」不能比大小", n,
                      "只有数字之间、文本之间能比大小")
            return 布尔

        return 任意

    def _数字结果(self, op, 左, 右):
        有小数 = 是小数型(左) or 是小数型(右)
        if op == "/":
            return 小数
        if op == "**":
            return 小数 if 有小数 else 整数
        if op in ("//", "%"):
            return 小数 if 有小数 else 整数
        return 小数 if 有小数 else 整数

    def _是运算(self, n, 左):
        右 = n.右
        名 = None
        if 右.种类 == "标识符":
            名 = 右.名
        elif 右.种类 == "常量" and isinstance(右.值, str):
            名 = 右.值
        elif 右.种类 == "常量" and 右.值 is None:
            名 = "空"
        elif 右.种类 == "取成员":
            名 = getattr(右, "名", None)
        if 名 is None:
            self.报错("`是` 右边要写类型名，例如 `x 是 整数`", n)
            return 布尔
        if 名 == "任意" or 是任意(左):
            return 布尔
        if 名 == "数字":
            if not 是数字(左):
                self.报错(f"「{_描述(左)}」永远不可能是「数字」", n)
            return 布尔
        if 名 == "空":
            return 布尔
        已知 = {"整数", "小数", "文本", "布尔", "空", "列表", "元组",
              "字典", "集合", "函数"}
        if 名 in 已知:
            if 左.名 == "或":
                return 布尔
            if 左.名 != 名:
                self.报错(f"「{_描述(左)}」永远不可能是「{名}」，"
                          f"这个判断恒为假", n,
                          "如果这是故意写的，删掉它；否则检查变量类型")
            return 布尔
        # 类名 / 枚举名
        if 名 in self.类表:
            if 左.名 == "实例":
                if not 可赋(实例型(名), 左, self.类表) and \
                        not 可赋(左, 实例型(名), self.类表):
                    self.报错(f"「{_描述(左)}」永远不可能是「{名}」", n)
            elif 左.名 not in ("或",):
                self.报错(f"「{_描述(左)}」不是类的实例，"
                          f"`是 {名}` 恒为假", n)
            return 布尔
        if 名 in self.枚举表:
            if 左.名 == "枚举" and 左.参数 != 名:
                self.报错(f"「{_描述(左)}」不可能是「{名}」", n)
            return 布尔
        # 用户自定义的类型名（当作 任意 处理，不报错）
        return 布尔

    def _属于运算(self, n, 左, 右):
        if 是任意(右):
            return 布尔
        if 右.名 == "字典":
            if 右.参数:
                self._要求键(右, 左, n.左)
            return 布尔
        if 右.名 in ("列表", "集合", "元组"):
            元素 = self._元素类型(右, n.右)
            if not (是任意(元素) or 可赋(元素, 左, self.类表)
                    or 可赋(左, 元素, self.类表)):
                self.报错(f"在「{_描述(右)}」里找「{_描述(左)}」，"
                          f"永远找不到", n)
            return 布尔
        if 右.名 == "文本":
            if not (是任意(左) or 左.名 == "文本"):
                self.报错(f"在文本里找「{_描述(左)}」，"
                          f"永远找不到", n)
            return 布尔
        self.报错(f"「{_描述(右)}」不支持 `属于`", n,
                  "能用的：列表、元组、集合、字典（查键）、文本（查子串）")
        return 布尔

    def _式_一元(self, n):
        op = n.op
        操作数 = self.求值(n.操作数)
        if op in ("非", "!"):
            self._要求布尔(操作数, n.操作数, "`非` 的操作数")
            return 布尔
        if 是任意(操作数):
            return 任意
        if not 是数字(操作数):
            self.报错(f"「{_描述(操作数)}」不能取{'负' if op == '-' else '正'}",
                      n)
            return 未知
        return 操作数

    def _式_取成员(self, n):
        对象型 = self.求值(n.对象)
        return self._成员类型(对象型, n.名, n, 可空=False)

    def _式_空成员(self, n):
        对象型 = self.求值(n.对象)
        内 = self._成员类型(对象型, n.名, n, 可空=True)
        if 含空(对象型):
            return 或型(内, 空)
        return 内

    def _成员类型(self, 对象型, 名, n, 可空=False):
        if 是任意(对象型):
            return 任意

        if 对象型.名 == "错误":
            if 名 in ("描述", "类型名", "位置"):
                return 文本
            if 名 == "原因":
                return 错误对象
            self.报错(f"错误对象没有 `{名}`", n,
                      "可用：描述 / 类型名 / 位置 / 原因")

        if 对象型.名 == "枚举":
            成员表 = self.枚举表.get(对象型.参数, {})
            if 名 not in 成员表:
                self.报错(f"枚举 `{对象型.参数}` 里没有成员 `{名}`", n,
                          "可用成员：" + "、".join(成员表))
                return 未知
            载荷 = 成员表[名]
            if not 载荷:
                return 枚举型(对象型.参数)
            return 函数型([(f"载荷{i}", t, False) for i, t in enumerate(载荷)],
                        枚举型(对象型.参数))

        if 对象型.名 == "类":
            定义 = self.类表.get(对象型.参数)
            if 定义 is None:
                return 任意
            if 名 == "构造":
                构造 = self._找构造(定义)
                if 构造 is None:
                    参 = []
                    return 函数型(参, 实例型(定义.名))
                参 = []
                for p in 构造.参数:
                    t = _解析类型名(p.get("类型"), self.类表, self.枚举表, self.协议表) \
                        if p.get("类型") else 任意
                    参.append((p["名"], t, p.get("默认") is not None))
                return 函数型(参, 实例型(定义.名))
            方法 = self._找方法(定义, 名)
            if 方法 is not None:
                return 方法[0]
            属性 = self._找属性(定义, 名)
            if 属性 is not None:
                return 属性
            字段 = self._找字段(定义, 名)
            if 字段 is not None:
                return 字段[0]
            self.报错(f"类 `{定义.名}` 里没有 `{名}`", n,
                      self._成员提示(定义))
            return 未知

        if 对象型.名 == "池":
            元素, 容量 = 对象型.参数 if isinstance(对象型.参数, tuple) else (任意, 0)
            if 名 == "取":
                return 函数型([], 整数)
            if 名 == "回收":
                return 函数型([("下标", 整数, False)], 空)
            if 名 == "清空":
                return 函数型([], 空)
            if 名 == "用量" or 名 == "容量":
                return 整数
            self.报错(f"池没有 `{名}`", n,
                      "能用的是 取() / 回收(i) / 清空() / 用量 / 容量，元素用 `池[i]`")
            return 未知

        if 对象型.名 == "实例":
            定义 = self._类表看(对象型.参数)
            if 定义 is None:
                return 任意
            if 定义.是结构:
                字段 = 定义.字段.get(名)
                if 字段 is None:
                    self.报错(f"结构 `{定义.名}` 里没有字段 `{名}`", n,
                              "可用字段：" + "、".join(定义.字段))
                    return 未知
                return 字段[0]
            if 名 == "构造":
                构造 = self._找构造(定义)
                if 构造 is None:
                    return 任意调用型(实例型(定义.名))
                参 = []
                for p in 构造.参数:
                    t = _解析类型名(p.get("类型"), self.类表, self.枚举表, self.协议表) \
                        if p.get("类型") else 任意
                    参.append((p["名"], t, p.get("默认") is not None))
                return 函数型(参, 实例型(定义.名))
            字段 = self._找字段(定义, 名)
            if 字段 is not None:
                return 字段[0]
            属性 = self._找属性(定义, 名)
            if 属性 is not None:
                return 属性
            方法 = self._找方法(定义, 名)
            if 方法 is not None:
                return 方法[0]
            self.报错(f"类 `{定义.名}` 里没有 `{名}`", n,
                      self._成员提示(定义))
            return 未知

        if 对象型.名 == "协议":
            签名 = 当前协议表.get(对象型.参数)
            if 签名 and 名 in 签名:
                return 签名[名]
            self.报错(f"协议 `{对象型.参数}` 里没有 `{名}`", n,
                      "协议里写了的才保证有")
            return 未知

        if 对象型.名 == "模块":
            if 对象型.参数 == "服务":
                签 = 服务成员型.get(名)
                if 签 is not None:
                    最少, 最多, 返 = 签
                    return 函数型([(f"参数{i}", 任意, i >= 最少)
                                  for i in range(最多)], 返)
            if 对象型.参数 == "并发":
                签 = _并发成员型.get(名)
                if 签 is not None:
                    最少, 最多, 返 = 签
                    return 函数型([(f"参数{i}", 任意, i >= 最少)
                                  for i in range(最多)], 返)
                return 任意      # 其它成员交给后端决定（原生版会给出指路文案）
            if 对象型.参数 == "内存":
                签 = _内存成员型.get(名)
                if 签 is not None:
                    最少, 最多, 返 = 签
                    return 函数型([(f"参数{i}", 任意, i >= 最少)
                                  for i in range(最多)], 返)
            return 任意

        if 对象型.名 == "空":
            if 可空:
                return 未知
            self.报错(f"「空」没有成员 `{名}`", n,
                      "取成员前先确认它不是空；或者用 `?.`")
            return 未知

        if 对象型.名 == "对象" and 对象型.参数 == "服务端":
            签 = 服务端方法型.get(名)
            if 签 is not None:
                最少, 最多, 返 = 签
                return 函数型([(f"参数{i}", 任意, i >= 最少)
                              for i in range(最多)], 返)
            self.报错(f"服务句柄没有 `{名}`", n,
                      "句柄上只有 `关闭（）`；停服务用 `服务.停(句柄)`")

        if 对象型.名 == "对象" and 对象型.参数 == "请求":
            签 = 请求方法型.get(名)
            if 签 is not None:
                最少, 最多, 返 = 签
                return 函数型([(f"参数{i}", 任意, i >= 最少)
                              for i in range(最多)], 返)
            self.报错(f"请求对象没有 `{名}`", n,
                      "可用：路径 方法 查询 头 正文 体长 回 回文本 回页面 "
                      "回JSON 回文件 关闭")

        # 容器/文本/函数/元组等身上的方法
        if 对象型.名 in ("列表", "字典", "集合", "元组", "文本", "函数",
                       "整数", "小数", "布尔"):
            返回 = _方法返回.get(名)
            if 返回 is not None:
                return 任意调用型(返回)
            # 没登记的方法：当作 任意，别误伤
            return 任意调用型(任意)

        return 任意

    def _类表看(self, 名):
        return self.类表.get(名)

    def _式_取索引(self, n):
        对象型 = self.求值(n.对象)
        键型 = self.求值(n.索引)
        if 是任意(对象型):
            return 任意
        if 对象型.名 == "数组":
            self._要求整数(键型, n.索引, "数组下标的")
            return 对象型.参数[0]
        if 对象型.名 == "池":
            self._要求整数(键型, n.索引, "池下标的")
            return 对象型.参数[0]
        if 对象型.名 == "列表":
            self._要求整数(键型, n.索引, "列表下标的")
            return 对象型.参数 or 任意
        if 对象型.名 == "元组":
            self._要求整数(键型, n.索引, "元组下标的")
            if 对象型.参数 and isinstance(n.索引, object) and \
                    n.索引.种类 == "常量" and isinstance(n.索引.值, int) and \
                    not isinstance(n.索引.值, bool):
                idx = n.索引.值
                if -len(对象型.参数) <= idx < len(对象型.参数):
                    return 对象型.参数[idx]
                self.报错(f"索引 {idx} 超出元组范围"
                          f"（它有 {len(对象型.参数)} 个元素）", n)
                return 未知
            return 合并(*对象型.参数) if 对象型.参数 else 任意
        if 对象型.名 == "文本":
            self._要求整数(键型, n.索引, "文本下标的")
            return 文本
        if 对象型.名 == "字典":
            self._要求键(对象型, 键型, n.索引)
            return 对象型.参数[1] if 对象型.参数 else 任意
        if 对象型.名 == "空":
            self.报错("「空」不能下标访问", n, "先判断 `如果 x 是 空：`")
            return 未知
        self.报错(f"「{_描述(对象型)}」不支持下标访问", n)
        return 未知

    def _式_切片(self, n):
        对象型 = self.求值(n.对象)
        for 部分, 名 in ((n.起, "起点"), (n.止, "终点"), (n.步, "步长")):
            if 部分 is not None:
                t = self.求值(部分)
                self._要求整数(t, 部分, f"切片{名}的")
        if 对象型.名 == "文本":
            return 文本
        if 是任意(对象型):
            return 任意
        if 对象型.名 in ("列表", "元组"):
            return 对象型
        self.报错(f"「{_描述(对象型)}」不支持切片", n,
                  "能切片的：列表、元组、文本")
        return 未知

    def _式_非空(self, n):
        内 = self.求值(n.值)
        if 内.名 == "空":
            self.报错("对一个肯定是「空」的值断言非空，一定会失败", n)
            return 未知
        return 去空(内)

    def _式_条件表达式(self, n):
        self._要求布尔(self.求值(n.条件), n.条件, "条件表达式的条件")
        真 = self.求值(n.真)
        假 = self.求值(n.假)
        return 合并(真, 假)

    def _式_匿名函数(self, n):
        self.作用域.append({})
        参 = []
        for p in n.参数:
            t = _解析类型名(p.get("类型"), self.类表, self.枚举表, self.协议表) \
                if p.get("类型") else 任意
            self.定义(p["名"], t)
            参.append((p["名"], t, p.get("默认") is not None))
        旧栈 = self.函数栈
        self.函数栈 = 旧栈 + [{"名": "<匿名>", "返回": 未知}]
        体 = self.求值(n.体)
        实际返回 = self.函数栈[-1]["返回"]
        self.函数栈 = 旧栈
        self.作用域.pop()
        return 函数型(参, 实际返回 if 实际返回.名 != "未知" else 体)

    def _集合调用(self, n, 名):
        """映射 / 筛选 / 归约 / 排序：用列表的元素类型去「填」匿名函数的参数类型。"""
        参 = n.参数
        列 = self.求值(参[0])
        元素 = 列.参数 if (列.名 == "列表" and isinstance(列.参数, 类型)) else 任意
        闭 = None
        for x in 参:
            if getattr(x, "种类", None) == "匿名函数":
                闭 = x
        最少, 最多 = {"映射": (2, 2), "筛选": (2, 2),
                      "归约": (2, 3), "排序": (1, 3)}[名]
        if len(参) < 最少 or len(参) > 最多:
            self.报错(f"`{名}` 要 {最少}～{最多} 个参数，这里给了 {len(参)} 个", n)

        if 名 == "归约":
            初值 = self.求值(参[2]) if len(参) == 3 else 元素
            期望 = [初值, 元素]
            基础 = 初值
        elif 名 == "筛选":
            期望 = [元素]
            基础 = 列表型(元素)
        elif 名 == "映射":
            期望 = [元素]
            基础 = 列表型(任意)
        else:
            if len(参) > 1:
                self.求值(参[1])
            期望 = [元素] if 闭 is not None else []
            基础 = 列表型(元素)

        if 闭 is None:
            return 基础

        if 名 == "排序" and len(参) < 3:
            self.报错("`排序` 的键函数要写在第三个参数：排序(列表, 假, 函数(x)：…)", n)
        形参 = 闭.参数
        if len(形参) != len(期望):
            self.报错(f"这里的函数要 {len(期望)} 个参数，写的是 {len(形参)} 个", 闭)
        for p, 推 in zip(形参, 期望):
            if not p.get("类型"):
                文 = _类型名文本(推)
                if 文:
                    p["类型"] = 文
        闭型 = self.求值(闭)
        if 闭型.名 != "函数":
            return 基础
        返 = 闭型.参数[1]
        if 名 == "映射":
            return 列表型(任意 if 是任意(返) else 返)
        if 名 == "筛选":
            if not 是任意(返) and 返.名 != "布尔":
                self.报错(f"`筛选` 的条件要返回「布尔」，这个函数返回的是「{_描述(返)}」", 闭)
            return 列表型(元素)
        if 名 == "归约":
            if not 是任意(返) and not 是任意(基础) and _键(返) != _键(基础):
                self.报错("`归约` 的函数要返回和初值一样的类型："
                          f"初值是「{_描述(基础)}」，函数返回「{_描述(返)}」", 闭)
            return 基础
        return 列表型(元素)

    def _式_调用(self, n):
        目标型 = self.求值(n.目标)
        if 目标型.名 == "内置" and 目标型.参数 in ("映射", "筛选", "归约", "排序"):
            结果 = self._集合调用(n, 目标型.参数)
            for v in n.标签.values():
                self.求值(v)
            return 结果
        实参 = [self.求值(x) for x in n.参数]
        for 名, v in n.标签.items():
            self.求值(v)

        # 内置函数：按表查
        if 目标型.名 == "内置":
            名 = 目标型.参数
            最少, 最多, 返回 = _内置签名[名]
            总 = len(n.参数) + len(n.标签)
            if 总 < 最少 or 总 > 最多:
                if 最少 == 最多:
                    应 = f"要 {最少} 个"
                else:
                    应 = f"要 {最少}～{最多} 个"
                self.报错(f"`{名}` {应}参数，这里给了 {总} 个", n)
            return 返回

        if 目标型.名 == "函数":
            if 目标型.参数 is None:
                # 裸「函数」类型没有签名（比如参数就声明成 做：函数）
                # 这时候无从核对，返回未知，绝不在这里崩
                return 未知
            形参, 返回 = 目标型.参数
            self._核对实参(形参, 实参, n, 目标型)
            return 返回

        if 目标型.名 == "调用任意":
            return 目标型.参数 or 任意

        if 是任意(目标型):
            return 任意

        if 目标型.名 == "空":
            self.报错("「空」不能调用", n, "先判断它是不是空")
            return 未知

        if 目标型.名 in ("列表", "字典", "集合", "元组", "文本",
                       "整数", "小数", "布尔"):
            return 任意

        self.报错(f"「{_描述(目标型)}」不能调用", n,
                  "只有函数、方法和构造函数能调用")
        return 未知

    def _核对实参(self, 形参, 实参, n, 目标型):
        必须 = 0
        带默认 = 0
        for 名, t, 有默认 in 形参:
            if 有默认:
                带默认 += 1
            else:
                必须 += 1
        位置数 = len(实参)
        标签数 = len(n.标签)
        if 位置数 + 标签数 < 必须:
            self.报错(
                f"这个函数要 {必须} 个参数"
                f"（共 {len(形参)} 个，其中 {带默认} 个有默认值），"
                f"这里只给了 {位置数 + 标签数} 个", n,
                "参数按声明顺序给；声明是 " + "、".join(
                    f"`{名}`" + ("（可省）" if 有默认 else "")
                    for 名, _t, 有默认 in 形参))
        if 位置数 > len(形参):
            self.报错(f"这个函数只有 {len(形参)} 个参数，"
                      f"多给了 {位置数 - len(形参)} 个", n,
                      "声明里只有 " + "、".join(f"`{名}`" for 名, _t, _d in 形参)
                      + "；多的那个要么删掉，要么改成具名参数 `名：值`")
        名表 = [p[0] for p in 形参]
        for 名 in n.标签:
            if 名 not in 名表:
                self.报错(f"这个函数没有叫 `{名}` 的参数", n,
                          "可用的参数名：" + "、".join(名表) if 名表 else "")
        for i, 实际 in enumerate(实参):
            if i >= len(形参):
                break
            形名, 形型, _ = 形参[i]
            if not 可赋(形型, 实际, self.类表):
                self.报错(
                    f"第 {i + 1} 个参数 `{形名}` 是「{_描述(形型)}」，"
                    f"传进来的是「{_描述(实际)}」", n,
                    self._赋值提示(形型, 实际))


def 是在求空(t):
    """可能是空（或者本身就是空）。"""
    if t.名 == "空":
        return True
    if t.名 == "或":
        return any(i.名 == "空" for i in t.参数)
    return False


class _位置:
    """给没有节点的位置造一个最小对象，只为报错用。"""

    __slots__ = ("行", "列")

    def __init__(self, 行, 列):
        self.行 = 行
        self.列 = 列


def 位置(行, 列):
    return _位置(行, 列)


def _解析类型名(名, 类表, 枚举表, 协议表=None):
    """把源码里的类型名（如 列表<整数>、整数 或 空）变成类型对象。"""
    if not 名:
        return 任意
    名 = 名.strip()
    if " 或 " in 名:
        部分 = [x.strip() for x in 名.split(" 或 ")]
        return 或型(*[_解析类型名(x, 类表, 枚举表, 协议表) for x in 部分])
    # `整数(0~18)`：值域只是「存储宽度」的提示，类型本身仍是整数
    if "(" in 名 and 名.endswith(")") and "~" in 名:
        底 = 名.split("(")[0].strip()
        return _解析类型名(底, 类表, 枚举表, 协议表)
    if 名.startswith("池<") or 名.startswith("池〈"):
        内 = 名[2:-1]
        段 = 内.split("，") if "，" in 内 else 内.split(",")
        if len(段) == 2:
            try:
                容 = int(段[1].strip())
            except ValueError:
                容 = 0
            if 容 > 0:
                return 池型(_解析类型名(段[0], 类表, 枚举表, 协议表), 容)
        return 任意
    if 名.startswith("数组<") or 名.startswith("数组〈"):
        内 = 名[3:-1]
        段 = 内.split("，") if "，" in 内 else 内.split(",")
        if len(段) == 2:
            try:
                长 = int(段[1].strip())
            except ValueError:
                长 = 0
            if 长 > 0:
                return 数组型(_解析类型名(段[0], 类表, 枚举表, 协议表), 长)
        return 任意
    if 名.startswith("列表<") or 名.startswith("列表〈"):
        return 列表型(_解析类型名(名[3:-1], 类表, 枚举表, 协议表))
    if 名.startswith("集合<") or 名.startswith("集合〈"):
        return 集合型(_解析类型名(名[3:-1], 类表, 枚举表, 协议表))
    if 名.startswith("字典<") or 名.startswith("字典〈"):
        内 = 名[3:-1].split("，") if "，" in 名[3:-1] else 名[3:-1].split(",")
        if len(内) == 2:
            return 字典型(_解析类型名(内[0], 类表, 枚举表, 协议表),
                       _解析类型名(内[1], 类表, 枚举表, 协议表))
        return 字典型()
    if 名.startswith("元组<") or 名.startswith("元组〈"):
        内 = 名[3:-1].split("，") if "，" in 名[3:-1] else 名[3:-1].split(",")
        return 元组型([_解析类型名(x, 类表, 枚举表, 协议表) for x in 内])
    if 名 in _原子:
        return _原子[名]
    if 名 == "锁":
        return 类型("对象", "锁")
    if 协议表 and 名 in 协议表:
        return 协议型(名)
    if 类表 and 名 in 类表:
        return 实例型(名)
    if 枚举表 and 名 in 枚举表:
        return 枚举型(名)
    if 名 in 标准库:
        return 模块型(名)
    return 任意


# ================================================================ 入口


# 上一次检查收集到的「会退化」名单（供 CLI 打优化报告，不改函数签名）
上次性能提示 = []


def _数值常量(节点):
    """把 `7` / `-7` / `+7` 这种纯字面量读成一个整数；读不出来返回 None。"""
    种 = getattr(节点, "种类", None)
    try:
        if 种 == "常量":
            return int(str(节点.值))
        if 种 == "一元":
            内 = _数值常量(节点.操作数)
            if 内 is None:
                return None
            return -内 if getattr(节点, "op", "") == "-" else 内
    except (TypeError, ValueError):
        return None
    return None


def 检查(树, 文件="", 源码=""):
    """返回错误列表；空列表表示通过。"""
    global 上次性能提示
    行列表 = 源码.split("\n") if 源码 else []
    if not 行列表:
        行列表 = 源码.splitlines()
    C = 检查器(文件, 行列表)
    错误 = C.检查程序(树)
    上次性能提示 = list(C.性能提示)
    return 错误


def 检查源码(源码, 文件=""):
    from .语法 import 解析
    树, 提示 = 解析(源码, 文件)
    return 检查(树, 文件, 源码), 提示
