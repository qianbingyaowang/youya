# -*- coding: utf-8 -*-
"""C 后端（v13 重建版）。

把幼雅 AST 直接编成 C，交给 gcc -O2。运行库 C 源码在 `zwyy/运行时C.py`
（从旧产物里抢救回来的 2359 行），本模块只负责拼装代码。

约定见 `文档/重建笔记.md`：变量 `v_编号` 声明成 C 原生类型；类用
`struct zyc_k` + 全局方法槽位；`试错` 用 zy_框 + ZY_存，跳出去前先补跑
「最终」块。

这一版覆盖：变量、显示、算术比较逻辑、如果、循环、遍历、函数、返回、
列表/字典/元组、取索引、类与构造、抛错/试错。剩下的（枚举、匹配、
匿名函数、标准库模块）在后续版本陆续补齐——本文件顶部列的就是当前实际支持面，
不写进这里的，就是还没做。
"""

import os
import re
import subprocess
import sys

from . import 运行时C as _运行时
from .图像C import 图像C
from .游戏C import 游戏C
from .任意C import 任意方法C
from .网络C import 网络C

运行时C = _运行时.运行时C

重建中 = False


class 后端不支持(Exception):
    """语言里合法、但 C 后端这一版还生成不出来的东西。"""

    def __init__(self, 消息, 提示=""):
        全文 = 消息 if not 提示 else f"{消息}\n{提示}"
        super().__init__(全文)
        self.消息 = 全文


编译器候选 = [
    # Linux / macOS（先走 PATH，别把某台机器的安装路径写死）
    "cc", "gcc", "clang",
    "/usr/bin/cc", "/usr/bin/gcc", "/usr/bin/clang",
]

# 0.12.44：`优化` 参数只让写这些前缀。以前是把调用方给的字符串直接拼进 gcc
# 命令行，`-o 某个文件` 这种就能把编译产物写到别处去，还会绕过后面的 -o。
_优化放行前缀 = ("-O", "-g", "-m", "-f", "-std=", "-D", "-U",
                 "-pthread", "-W", "-w", "-pipe", "-I", "-L", "-l")


def _核优化档(档):
    """校验 `优化` 参数里的每一项，不放行的直接报错（带该写什么）。"""
    收 = []
    for 项 in 档:
        文 = str(项).strip()
        if not 文:
            continue
        if 文 in ("-o", "-c", "-S", "-E") or 文.startswith("-o="):
            raise 后端不支持(
                f"`优化` 里不能写 `{文}`",
                "这里只放优化/调试档，比如 \"-O2\"、\"-O3\"、\"-g\"、"
                "\"-march=native\"；输出路径用 `--输出 路径`")
        if not 文.startswith(_优化放行前缀):
            raise 后端不支持(
                f"`优化` 里这一项不认识：`{文}`",
                "能写的是 -O0/-O1/-O2/-O3/-Os、-g、-march=…、-mtune=…、"
                "-flto、-funroll-loops 这类编译参数；不是这一类的就别往里塞")
        if any(字 in 文 for 字 in (" ", "\t", ";", "&", "|", ">", "<", "$")):
            raise 后端不支持(
                f"`优化` 里一项只能是一个编译参数，`{文}` 里夹了空格或特殊符号",
                "分开写：优化=[\"-O3\", \"-march=native\"]，不要拼成一串命令")
        收.append(文)
    return 收


def _编译器候选表():
    r"""编译器从哪找（0.12.41）：环境变量 ZY_CC → PATH → 常见安装位置。

    以前这里硬编码了作者本机的 `D:\dev\msys64\...\gcc.exe`，
    别人机器上要么找不到编译器、要么误用一个奇怪版本。现在只认
    「用户自己指的」和「系统里真装了」的两类路径。
    """
    import shutil
    表 = []
    外 = os.environ.get("ZY_CC")
    if 外:
        表.append(外)
    表.extend(编译器候选)
    if os.name == "nt":
        根们 = [os.environ.get("MSYS2_ROOT") or "",
                r"C:\msys64", r"D:\dev\msys64", r"C:\mingw64"]
        for 根 in 根们:
            if not 根:
                continue
            for 子 in ("ucrt64", "mingw64", "clang64"):
                表.append(os.path.join(根, 子, "bin", "gcc.exe"))
                表.append(os.path.join(根, 子, "bin", "clang.exe"))
    return 表


def 找编译器():
    import shutil
    for 候选 in _编译器候选表():
        if os.sep in 候选 or ":" in 候选:
            if os.path.isfile(候选):
                return 候选
        else:
            找到 = shutil.which(候选)
            if 找到:
                return 找到
    return None


# ---------------------------------------------------------------- 常量表

# `任意` 上的方法 → 运行期分派号（必须和 `任意C.任意方法C` 里的 enum 一一对应）
任意方法号表 = {
    "长度": 1, "len": 1,
    "条目": 2, "items": 2,
    "键": 3, "keys": 3,
    "值": 4, "values": 4,
    "含": 5, "包含": 5, "has": 5,
    "取值": 6, "get": 6,
    "取": 7,
    "追加": 8, "append": 8,
    "分割": 9, "split": 9,
    "替换": 10, "replace": 10,
    "开头": 11, "startswith": 11,
    "结尾": 12, "endswith": 12,
    "去空白": 13, "strip": 13,
    "大写": 14, "upper": 14,
    "小写": 15, "lower": 15,
    "查找": 16, "index": 16, "find": 16,
    "复制": 17, "copy": 17,
    "移除": 18, "删除": 18, "remove": 18,
    "清空": 19, "清除": 19, "clear": 19,
    "设置": 20, "update": 20,
    "拼接": 21,
}


def 任意成员号(名):
    return 任意方法号表.get(名)


标准模块名 = {"内存", "图像", "游戏", "并发", "数学", "文件", "时间", "服务",
         "正则", "系统", "编码", "随机", "网络", "数据库", "界面"}

基础C型 = {
    "整数": "int64_t",
    "整数32": "int32_t",
    "整数64": "int64_t",
    "无符号32": "uint32_t",
    "无符号64": "uint64_t",
    "小数": "double",
    "小数32": "float",
    "小数64": "double",
    "文本": "const char *",
    "布尔": "int",
    "空": "void",
}

基础默认 = {"整数": "0", "小数": "0.0", "文本": '""', "布尔": "0",
        "整数32": "0", "整数64": "0", "无符号32": "0", "无符号64": "0",
        "小数32": "0.0f", "小数64": "0.0",
        "任意": "(zy_值){0}",
        # 容器字段默认得是「空容器」，不能是 NULL：解释器里它们本来就是空的，
        # 生成成 0 的话第一次 `字段.追加(...)` 就解引用空指针（段错误）。
        "列表<任意>": "zy_列表造((int64_t)0, (zy_值[]){})",
        "字典<文本，任意>": "zy_字典新()"}

_数值型 = {"整数", "小数", "整数32", "整数64", "无符号32", "无符号64",
       "小数32", "小数64"}


def _是数值(型):
    if 型 in _数值型:
        return True
    return bool(型) and "(" in 型 and 型.endswith(")") and "~" in 型

值包 = {
    "整数": "zy_值整({})",
    "小数": "zy_值小({})",
    "文本": "zy_值文({})",
    "布尔": "zy_值布({})",
    "集合": "zy_值集合({})",
}

值取 = {
    "整数": "zy_整值({})",
    "小数": "zy_小值({})",
    "文本": "zy_文值({})",
    "布尔": "zy_布值({})",
}

文转 = {
    "文本": "{}",
    "整数": "zy_整文本({})",
    "小数": "zy_小数文本({})",
    "布尔": "zy_布尔文本({})",
}


def C串(文本):
    r"""幼雅字符串 -> C 字面量。

    0.12.45 补三类原来漏掉的字符（GLM 评审指出，见 文档/变更日志.md）：
    - `?`：`优化=["-std=c89"]` 是放行的，c89 预处理器会把 `??=` 吃成 `#`；
    - `\0`：原样塞进 C 字面量会在那里截断，编译能过、运行时数据少半截；
    - 其余控制字符与 DEL：同样会让字面量失真，统一写成 `\x..`。
    """
    出 = []
    for 字 in 文本:
        if 字 == "\\":
            出.append("\\\\")
        elif 字 == '"':
            出.append('\\"')
        elif 字 == "?":
            出.append("\\?")
        elif 字 == "\n":
            出.append("\\n")
        elif 字 == "\t":
            出.append("\\t")
        elif 字 == "\r":
            出.append("\\r")
        elif 字 == "\0":
            出.append("\\0")
        elif ord(字) < 0x20 or ord(字) == 0x7F:
            出.append("\\x%02x" % ord(字))
        else:
            出.append(字)
    return '"' + "".join(出) + '"'


def _有返回值(体):
    """方法体里有没有 `返回 值`（不带返回类型时用来推 任意）。"""
    for s in 体:
        if s.种类 == "返回" and getattr(s, "值", None) is not None:
            return True
        for 字段 in ("体", "否则"):
            内 = getattr(s, 字段, None)
            if isinstance(内, list) and 内 and _有返回值(内):
                return True
        for 分支 in getattr(s, "分支", []) or []:
            条件, 体2 = 分支[0], 分支[1]
            if isinstance(体2, list) and 体2 and _有返回值(体2):
                return True
        for 字段 in ("处理", "最终"):
            块 = getattr(s, 字段, None)
            if isinstance(块, list) and 块:
                for 项 in 块:
                    if isinstance(项, tuple) and len(项) >= 3 and isinstance(项[2], list):
                        if _有返回值(项[2]):
                            return True
                if 字段 == "最终" and _有返回值(块):
                    return True
    return False


def _自身字段(体, 参数型):
    """扫 `自身.X = …`，给类补出没声明的字段。"""
    出 = []
    for s in 体:
        if s.种类 == "赋值":
            目标 = s.目标
            if (目标.种类 == "取成员" and 目标.对象.种类 == "标识符"
                    and 目标.对象.名 == "自身"):
                值 = s.值
                型 = "任意"
                if 值.种类 == "标识符" and 值.名 in 参数型:
                    型 = 参数型[值.名]
                elif 值.种类 == "常量":
                    样 = 值.值
                    if isinstance(样, bool):
                        型 = "布尔"
                    elif isinstance(样, int):
                        型 = "整数"
                    elif isinstance(样, float):
                        型 = "小数"
                    elif isinstance(样, str):
                        型 = "文本"
                出.append((目标.名, 型))
        for 字段 in ("体", "否则"):
            内 = getattr(s, 字段, None)
            if isinstance(内, list):
                出.extend(_自身字段(内, 参数型))
        for 分支 in getattr(s, "分支", []) or []:
            if isinstance(分支[1], list):
                出.extend(_自身字段(分支[1], 参数型))
        for 字段 in ("处理", "最终"):
            块 = getattr(s, 字段, None)
            if isinstance(块, list) and 块:
                for 项 in 块:
                    if isinstance(项, tuple) and len(项) >= 3 and isinstance(项[2], list):
                        出.extend(_自身字段(项[2], 参数型))
                if 字段 == "最终":
                    出.extend(_自身字段(块, 参数型))
    return 出


def 顶层切(内):
    """按**顶层**逗号切类型实参：`文本，列表<文本>` -> ['文本', '列表<文本>']。

    0.12.19 修：以前直接用 `split("，")[-1]`，遇到嵌套（`字典<文本，字典<文本，任意>>`）
    会切出「任意>」这种半个类型，C 后端当场报「不会把值取成「文本>」」。
    """
    段, 当, 深 = [], "", 0
    for ch in 内:
        if ch in "<〈（(":
            深 += 1
        elif ch in ">〉）)":
            深 -= 1
        if ch in "，," and 深 == 0:
            段.append(当.strip())
            当 = ""
        else:
            当 += ch
    段.append(当.strip())
    return 段


def 元素型(型):
    """`列表<整数>` / `集合<整数>` -> `整数`；裸 `列表` -> 任意。"""
    if 型 and 型.startswith("集合<"):
        return 型[3:-1]
    if not 型 or not 型.startswith("列表<"):
        return "任意"
    return 型[3:-1]


def 列表型(元素):
    return f"列表<{元素}>"


# ---------------------------------------------------------------- 生成器


class 生成器:
    def __init__(self, 树, 文件="<未知>", 源码="", 精确行号=False):
        self.树 = 树
        self.文件 = 文件
        self.源码 = 源码
        # 构建工程默认不为「循环体内的每条语句」刷行号：`zy_行 = N` 是对全局
        # 变量的写，热循环里每迭代多写几次就会打断流水（实测 30 万次追加慢
        # 15%）。循环内出错仍能指到循环头那一行；要逐句精确就挂 --精确行号。
        self.精确行号 = 精确行号

        self.编号 = 0
        self.变量 = {}        # 幼雅名 -> [C名, 类型, 限制词集]
        self.全局 = {}
        self.非零码 = set()   # 标了 `非零` 的 C 名：做除数时免零检查
        self.偶码 = set()     # 标了 `偶` 的 C 名：*2 / /2 / %2 可以走移位与位与
        self.奇码 = set()     # 标了 `奇` 的 C 名
        self.值域码 = {}      # C 名 -> (下, 上)：`--严格限制` 时每次赋值都查
        self.函数 = {}        # 名 -> (C名, 返回型, [(参数名, 型)])
        self.类 = {}          # 名 -> 字典
        self.池 = {}          # "池<粒子, 10000>" -> 池信息
        self.协议 = {}        # 名 -> {"方法": {名: (返回, [(参数名, 型)])}}
        self.方法槽 = {}
        self.字段槽 = {}
        self.枚举 = {}
        self.模块 = set()
        self.从导入 = {}      # 方法名 -> 槽位
        self.模块别名 = {}    # `导入 文件 作为 硬盘` -> {"硬盘": "文件"}
        self.遮蔽名 = {}      # 遍历变量遮蔽全局时，预声明分配的 C 名
        self.前置 = []
        self.C码 = []         # `声明 c` 的用户 C 代码（放在最前）
        self.C导入 = []       # `导入幼雅` 编成的 #define，紧贴 C 码之前
        self.外部函数 = {}    # `导出幼雅` 的 C 函数：名 -> (C名, 返回, [(参, 型)])
        self._c块登记过 = set()
        self.有用户main = False
        self.函数码 = []
        self.类码 = []
        self.收尾栈 = []      # [最终块, 框名, 阶段]
        self.循环界 = []
        self.正在收尾 = set()
        self.返回型 = "空"
        self.根注册 = []
        self.闭包码 = []
        self.闭包号 = 0
        self.缩进 = 1
        self.行号模式 = False
        self.用图像 = False     # 用到 `图像` 才把 C 版实现和 -lz 拼上去
        self.用游戏 = False     # 用到 `游戏` 才把软件光栅那份代码拼上去
        self.用网络 = False     # 用到 `服务.开服务` 才把 TCP/HTTP 服务端拼上去
        self.用线程 = False     # 用到 `并行 遍历` 才加 -pthread
        self.并行码 = []        # 每个 `并行 遍历` 一条分片函数，统一放在 main 之前

    # -------------------------------------------------- 小工具

    def 新号(self, 前缀="v"):
        self.编号 += 1
        return f"{前缀}_{self.编号}"

    def 位置(self, n):
        名 = os.path.basename(self.文件) if self.文件 else "?"
        return C串(f"{名}:{n.行}:{n.列}")

    def 备(self, 输出, 文本):
        输出.append("    " * self.缩进 + 文本)

    # -------------------------------------------------- 类型

    def 注解(self, 节点_):
        if 节点_ is None:
            return None
        if isinstance(节点_, str):
            文 = 节点_
        else:
            名 = getattr(节点_, "名", None)
            文 = 名 if 名 is not None else getattr(节点_, "值", None)
        return self.正规型(文)

    def 正规型(self, 文):
        """把标注里的类名换成 C 后端内部写法「实例:类名」，容器逐层往下换。"""
        if not 文:
            return 文
        if 文.startswith("实例:"):
            return 文
        if "<" in 文 and 文.endswith(">"):
            头, 内 = 文.split("<", 1)
            内 = 内[:-1]
            项, 深, 缓 = [], 0, ""
            for ch in 内:
                if ch == "<":
                    深 += 1
                elif ch == ">":
                    深 -= 1
                if ch in ",，" and 深 == 0:
                    项.append(缓)
                    缓 = ""
                    continue
                缓 += ch
            项.append(缓)
            return 头 + "<" + "，".join(self.正规型(x.strip()) for x in 项) + ">"
        if " 或 " in 文:
            return " 或 ".join(self.正规型(x.strip()) for x in 文.split(" 或 "))
        if 文 in self.类:
            return "实例:" + 文
        if 文 in self.协议:
            return "协议:" + 文
        return 文

    @staticmethod
    def 值域(型):
        """`整数(0~18)` → (0, 18)；不是值域类型返回 None。"""
        if not 型 or "(" not in 型 or not 型.endswith(")") or "~" not in 型:
            return None
        try:
            内 = 型[型.index("(") + 1:-1]
            下, 上 = 内.split("~")
            return int(下), int(上)
        except (ValueError, IndexError):
            return None

    def 窄型(self, 型):
        """按值域挑最省的存储宽度——数组/结构体里这是实打实的内存压缩。"""
        域 = self.值域(型)
        if 域 is None:
            return None
        下, 上 = 域
        if 下 >= 0:
            if 上 <= 255:
                return "uint8_t"
            if 上 <= 65535:
                return "uint16_t"
            if 上 <= 4294967295:
                return "uint32_t"
            return "uint64_t"
        if 下 >= -128 and 上 <= 127:
            return "int8_t"
        if 下 >= -32768 and 上 <= 32767:
            return "int16_t"
        if 下 >= -2147483648 and 上 <= 2147483647:
            return "int32_t"
        return "int64_t"

    def 是整列(self, 型):
        """「整列」是 `列表<整数>` 的紧凑实现，只在构建工程里、且只由
        显式标注（`甲：列表<整数> = []`）得到。

        为什么不把任何推出来的 `列表<整数>` 都换成它：`字典.值()`、`映射()`
        这些内置返回的本来就是普通列表，类型名一样但实现不一样。用独立的
        内部类型名区分，才不会张冠李戴。"""
        return 型 == "整列"

    def 构建中(self):
        return bool(getattr(getattr(self, "树", None), "构建工程", False))

    def C型(self, 型):
        窄 = self.窄型(型)
        if 窄 is not None:
            return 窄
        if 型 and 型.startswith("数组<"):
            内 = 型[3:-1]
            段 = 内.split("，") if "，" in 内 else 内.split(",")
            return self.C型(段[0].strip()) + " *"
        if 型 == "任意":
            return "zy_值"
        if 型 == "错误":
            return "zy_错 *"
        if 型 == "锁":
            return "zy_锁 *"
        if 型 == "服务端":
            return "zy_网服 *"
        if 型 == "请求":
            return "zy_网请 *"
        # 构建工程里 `整数` 就是「我保证只放整数」的承诺：直接落成裸 C 类型，
        # 变量、参数、返回值全都不再经过 zy_值 装箱。这是追平 C 的第二步。
        if self.构建中() and 型 in ("整数", "小数", "布尔"):
            return {"整数": "int64_t", "小数": "double", "布尔": "int"}[型]
        if 型 in 基础C型:
            return 基础C型[型]
        if 型 == "整列":
            return "zy_整列 *"
        if 型 == "列表" or (型 or "").startswith("列表<"):
            return "zy_列表 *"
        if 型 == "字典" or (型 or "").startswith("字典<"):
            return "zy_字典 *"
        if 型 == "元组" or (型 or "").startswith("元组<"):
            return "zy_元组 *"
        if 型 == "集合" or (型 or "").startswith("集合<"):
            return "zy_字典 *"
        if 型 and (型.startswith("池<") or 型.startswith("池〈")):
            return self._收池(型)["名"]
        if 型 and 型.startswith("实例:"):
            类 = self.类[型[3:]]
            if 类.get("是结构"):
                return f"zys_{类['编号']}"     # 值类型：没有 *
            return f"zyc_{self.类[型[3:]]['编号']} *"
        if 型 and 型.startswith("协议:"):
            # 协议值在原生端就是「对象指针」：方法表跟着对象走（zy_头），
            # 槽位是全局的，所以调用点不需要额外的表指针。
            return "void *"
        基 = 型.replace("（带载荷）", "") if 型 else 型
        if 基 in self.枚举:
            return f"zy_枚_{self.枚举[基]['编号']}"
        raise 后端不支持(
            f"C 后端落不到具体类型「{型}」——给变量加标注，比如 `x：整数 = …`")

    def 式型(self, n):
        种 = n.种类
        if 种 == "常量":
            值 = n.值
            if 值 is None:
                return "空"
            if 值 is True or 值 is False:
                return "布尔"
            if isinstance(值, int):
                return "整数"
            if isinstance(值, float):
                return "小数"
            if isinstance(值, str):
                return "文本"
            return "任意"
        if 种 == "文本":
            return "文本"
        if 种 == "标识符":
            if n.名 in self.类:
                return "实例:" + n.名
            if n.名 in self.模块:
                return "模块"
            if n.名 in self.枚举:
                return n.名
            变 = self.变量.get(n.名) or self.全局.get(n.名)
            if 变 is None:
                # 顶层函数名当值：类型按「任意」算（运行期是 ZY_函数）
                if n.名 in self.函数:
                    return "任意"
                raise 后端不支持(f"`{n.名}` 没声明过（先赋值再用）")
            return 变[1]
        if 种 == "一元":
            if n.op in ("非", "!", "not"):
                return "布尔"
            return self.式型(n.操作数)
        if 种 == "二元":
            return self._二元型(n)
        if 种 == "条件表达式":
            return self.式型(n.真)
        if 种 == "调用":
            return self._调用型(n)
        if 种 == "取成员":
            return self._成员型(n)
        if 种 == "取索引":
            基 = self.式型(n.对象)
            if 基 == "文本":
                return "文本"
            if 基.startswith("数组<"):
                内 = 基[3:-1]
                段 = 内.split("，") if "，" in 内 else 内.split(",")
                return 段[0].strip()
            if 基.startswith("列表<"):
                return 元素型(基)
            if 基.startswith("字典<"):
                内 = 基[3:-1].replace(",", "，")
                return 内.split("，")[-1].strip()
            return "任意"
        if 种 == "切片":
            基 = self.式型(n.对象)
            return 基 if 基 in ("文本", "列表") else 基
        if 种 == "列表":
            型们 = [self.式型(x) for x in n.元素]
            同 = 型们[0] if 型们 and all(t == 型们[0] for t in 型们) else "任意"
            return 列表型(同)
        if 种 == "元组":
            型们 = [self.式型(x) for x in n.元素]
            同 = 型们[0] if 型们 and all(t == 型们[0] for t in 型们) else "任意"
            if 同 != "任意":
                return "元组<" + "，".join(型们) + ">"
            return "元组"
        if 种 == "字典":
            if not n.对:
                return "字典"
            键型们 = [self.式型(k) for k, _ in n.对]
            值型们 = [self.式型(v) for _, v in n.对]
            键 = 键型们[0] if all(t == 键型们[0] for t in 键型们) else "任意"
            值 = 值型们[0] if all(t == 值型们[0] for t in 值型们) else "任意"
            return f"字典<{键}，{值}>"
        return "任意"

    def _二元型(self, n):
        算 = n.op
        左型 = self.式型(n.左)
        右型 = self.式型(n.右)
        if 算 in ("==", "!=", "=", "<", ">", "<=", ">=", "≤", "≥", "等于",
                 "不等于", "小于", "大于", "小于等于", "大于等于"):
            return "布尔"
        if 算 in ("与", "且", "并且", "或", "或者", "and", "or"):
            return "布尔"
        左 = 左型
        右 = 右型
        if 算 in ("+", "＋", "加") and "文本" in (左, 右):
            return "文本"
        if 算 in ("+", "＋", "加") and "列表" in (左, 右):
            return "列表"
        if "小数" in (左, 右) or 算 in ("/", "÷", "除", "**", "幂"):
            return "小数"
        return "整数"

    def _成员型(self, n, 调用=None):
        if n.对象.种类 == "标识符" and n.对象.名 in self.枚举:
            枚 = self.枚举[n.对象.名]
            成员 = 枚["成员"].get(n.名)
            if 成员 is None:
                raise 后端不支持(f"枚举 `{n.对象.名}` 里没有 `{n.名}`")
            return n.对象.名 + ("（带载荷）" if 成员[1] else "")
        if n.对象.种类 == "标识符" and (n.对象.名 in self.模块
                                          or n.对象.名 in self.模块别名):
            真名 = self.模块别名.get(n.对象.名, n.对象.名)
            if 真名 not in 标准模块名:
                # 自己写的模块：摊平后成员就是本文件里的函数
                if n.名 in self.函数:
                    return self.函数[n.名][1]
                return "任意"
            实参 = [self.式(a) for a in 调用.参数] if 调用 is not None else []
            return self.模块成员(真名, n.名, 实参, 调用)[1]
        对象型 = self.式型(n.对象)
        if 对象型.startswith("实例:"):
            类 = self.类[对象型[3:]]
            if n.名 == "构造":
                return "实例:" + 对象型[3:]
            if n.名 in 类["属性"]:
                return 类["属性"][n.名]["类型"]
            if n.名 in 类["字段"]:
                return 类["字段"][n.名]
            if n.名 in 类["方法"]:
                return 类["方法"][n.名][0]
            return "任意"
        if 对象型 == "任意":
            return "任意"      # 推不出来就先按任意走，生成阶段再收窄
        try:
            return 内置方法(n.名, "0", 对象型, 调用 or n, self)[1]
        except Exception:
            if 调用 is not None:
                raise
            return "任意"

    def _调用型(self, n):
        目标 = n.目标
        if 目标.种类 == "标识符":
            名 = 目标.名
            if 名 in self.从导入:
                实参 = [self.式(a) for a in n.参数]
                return self.模块成员(self.从导入[名], 名, 实参, n)[1]
            if 名 in self.函数:
                return self.函数[名][1]
            if 名 in self.类:
                return "实例:" + 名
            return 内置返回型(名, n, self)
        if 目标.种类 == "取成员":
            return self._成员型(目标, n)
        return "任意"

    # -------------------------------------------------- 变量

    @staticmethod
    def 拆数组(型):
        """`数组<整数(0~18)，1000>` → ('整数(0~18)', 1000)；不是数组返回 None。"""
        if not 型 or not 型.startswith("数组<") or not 型.endswith(">"):
            return None
        内 = 型[3:-1]
        段 = 内.split("，") if "，" in 内 else 内.split(",")
        if len(段) != 2:
            return None
        try:
            长 = int(段[1].strip())
        except ValueError:
            return None
        if 长 <= 0:
            return None
        return 段[0].strip(), 长

    def 声明(self, 名, 型, 全局=False, 输出=None, 限制=None):
        # 函数里的 `序 = 0` 不能因为顶层也有个 `序：列表<整数>` 就被当成全局：
        # 函数内赋值一律是局部变量（和解释器、和 Python 一个规矩）。
        # 判据是「在不在函数里」，不是「在不在顶层」——顶层循环体里的
        # `i += 1` 改的仍然是全局 `i`。
        已有 = self.变量.get(名)
        if 已有 is None:
            if 全局:
                已有 = self.全局.get(名)
            elif not getattr(self, "在函数", False):
                已有 = self.全局.get(名)          # 顶层块（循环/如果体）改的就是全局
            # 函数内：**一律新开局部**。0.12.19 之前这里还有一支「同名全局且类型
            # 合得上就改全局」，它跟解释器的同一处逻辑一起构成了「模块里的局部变量
            # 把调用方全局改掉」的漏洞（见 tests/作用域隔离.py）。语言规范本来写的
            # 就是「没有隐式全局，函数里赋值就是局部变量」，这里按规范来。
        if 已有:
            return 已有[0]
        C名 = self.新号()
        C型 = self.C型(型)
        属性 = ""
        if 限制:
            词表 = {词 for 词, _ in 限制}
            参表 = {词: 参 for 词, 参 in 限制}
            # `非负` / `正` / `值域(a,b)`：值一定不为负，那就用无符号算。
            # 无符号除法/取模比有符号便宜，比较也少一条符号判断。
            if 词表 & {"非负", "正", "值域", "无符号"}:
                C型 = {"int64_t": "uint64_t", "int32_t": "uint32_t",
                       "int16_t": "uint16_t", "int8_t": "uint8_t"}.get(C型, C型)
            if "紧凑" in 词表 and C型 == "int64_t":
                C型 = "int32_t"      # 没写区间也想省一半缓存行
            elif "紧凑" in 词表 and C型 == "uint64_t":
                C型 = "uint32_t"
            if "对齐" in 词表:
                n = (参表.get("对齐") or [16])[0]
                属性 = f" __attribute__((aligned({n})))"
        词表 = {词 for 词, _ in (限制 or [])}
        if "不重叠" in 词表 and C型.endswith("*"):
            C型 = C型[:-1] + " *restrict"      # 让 gcc 敢向量化这块内存
        声明文本 = f"{C型} {C名}{属性}"
        if 型 and 型.startswith("实例:"):
            类 = self.类.get(型[3:]) or {}
            if 类.get("是结构"):
                声明文本 += self._结构初值(类)   # 结构零值：字段按默认值落地，不 malloc
        if 型 and (型.startswith("池<") or 型.startswith("池〈")):
            声明文本 += " = {0}"
        if "非零" in 词表:
            self.非零码.add(C名)
        if "偶" in 词表:
            self.偶码.add(C名)
        if "奇" in 词表:
            self.奇码.add(C名)
        if "不越界" not in 词表:
            if "值域" in 词表:
                下, 上 = (参表.get("值域") or [0, 0])[:2]
                self.值域码[C名] = (下, 上)
            elif "非负" in 词表:
                self.值域码[C名] = (0, 9223372036854775807)
            elif "正" in 词表:
                self.值域码[C名] = (1, 9223372036854775807)
        if 全局:
            self.全局[名] = [C名, 型]
            self.前置.append(f"static {声明文本};   /* {名} */")
            # 扫描根是为了找「全局变量里还refer着哪些堆对象」。
            # 整数/小数/布尔 这类纯数值不可能是堆指针，注册它们只会让地址逃逸，
            # 挡住 gcc 的寄存器化和向量化（实测普通遍历求和能慢 10 倍以上）。
            if not _纯数值(型):
                self.根注册.append(f"    zy_根(&{C名}, sizeof {C名});")
        else:
            self.变量[名] = [C名, 型]
            if 输出 is not None:
                self.备(输出, f"{声明文本};   /* {名} */")
        return C名

    def 找名(self, 名, n=None):
        变 = self.变量.get(名) or self.全局.get(名)
        if 变 is None:
            当前 = getattr(self, "当前类", None)
            if 当前 is not None and 名 in 当前["字段"]:
                i = 当前["编号"]
                return (f"((zyc_{i} *)(自己))->f{当前['序'][名]}", 当前["字段"][名])
        if 变 is None:
            raise 后端不支持(
                f"`{名}` 在 C 后端里没声明（先用它赋值，或写成 `{名}：整数 = …`）")
        return 变

    # -------------------------------------------------- 顶层整理

    def 生成(self):
        语句们 = self.树.语句

        for n in 语句们:
            if n.种类 == "导入":
                self.模块.add(n.模块)
                别 = getattr(n, "别名", None)
                if 别:
                    self.模块别名[别] = n.模块
            elif n.种类 == "从导入":
                self.模块.add(n.模块)
                for 项 in n.名字:
                    名 = 项[0] if isinstance(项, (tuple, list)) else 项
                    self.从导入[名] = n.模块
        for n in 语句们:
            if n.种类 == "枚举":
                self._收枚举(n)
        协议们 = [n for n in 语句们 if n.种类 == "协议"]
        for n in 协议们:          # 先登记名字，协议之间可以随便先后
            self.协议[n.名] = {"方法": {}}
        for n in 协议们:
            self._收协议(n)
        for n in 语句们:
            if n.种类 == "结构":
                self._收结构(n)
        self._扫池(语句们)                    # `池<粒子, 10000> 弹幕`：预分配，永不 malloc
        for n in 语句们:
            if n.种类 == "类":
                self._收类(n)
        self._核对协议()
        槽 = 0
        for 类 in self.类.values():
            for 方法名 in 类["方法"]:
                if 方法名 in ("构造",) or 方法名 in self.方法槽:
                    continue
                self.方法槽[方法名] = 槽
                槽 += 1
        for 协 in self.协议.values():   # 协议里声明过的方法也要占一个槽
            for 方法名 in 协["方法"]:
                if 方法名 in ("构造",) or 方法名 in self.方法槽:
                    continue
                self.方法槽[方法名] = 槽
                槽 += 1
        # 字段名全局编号：`任意` 值按名取字段时靠它转成 switch 的 case
        字 = 0
        for 类 in self.类.values():
            for 字段名 in 类["字段"]:
                if 字段名 in self.字段槽:
                    continue
                self.字段槽[字段名] = 字
                字 += 1
            for 属性名 in 类.get("属性", {}):
                if 属性名 in self.字段槽:
                    continue
                self.字段槽[属性名] = 字
                字 += 1

        for n in 语句们:
            if n.种类 == "定义":
                self._收函数(n)
        待声明 = []
        for n in 语句们:
            # `a += 100` 这类复合赋值依赖已有变量，不能当成「首次声明」，
            # 否则它会把带限制词的那条真声明抢先占掉（值域/偶奇就丢了）。
            if (n.种类 == "赋值" and n.目标.种类 == "标识符"
                    and (getattr(n, "运算符", "=") or "=") in ("=", "＝", "")):
                待声明.append((n.目标.名, n.值, None))
            elif n.种类 == "常量定义":
                待声明.append((n.名, n.值, self.注解(n.类型)))
        # 顶层变量的类型可能是 `倒 = 反转(数)` 这种「要靠别的变量推」的写法，
        # 而那个变量未必排在前面。所以反复扫，能推的先推，推不动的下一轮再推，
        # 实在推不出（比如依赖函数返回值细节）最后才退成「任意」。
        进展 = True
        while 待声明 and 进展:
            进展 = False
            留 = []
            for 名, 值, 标注 in 待声明:
                try:
                    型 = 标注 or self.式型(值)
                except 后端不支持:
                    留.append((名, 值, 标注))
                    continue
                self.声明(名, 型, 全局=True)
                进展 = True
            待声明 = 留
        for 名, 值, 标注 in 待声明:
            self.声明(名, 标注 or "任意", 全局=True)

        for n in 语句们:          # c 块的桥指令先登记，主体里就能调 C 函数
            if n.种类 == "c块":
                self._c块登记(n)

        主体 = []
        self.缩进 = 1
        待 = [n for n in 语句们
              if n.种类 not in ("类", "定义", "协议", "导出", "导入",
                              "从导入", "枚举", "c块")]
        self._预声明(待, 主体, 顶层=True)
        for n in 待:
            主体.extend(self.语句(n, 顶层=True))

        for n in 语句们:
            if n.种类 == "c块":
                self.语句(n, 顶层=True)

        for n in 语句们:
            if n.种类 == "定义":
                self._生成函数(n)
        self._生成类()

        原型 = []
        for C名, 返回, 参数表, 节 in self.函数.values():
            参型 = ", ".join(self.C型(参[1]) for 参 in 参数表) or "void"
            属性 = self._函数属性(getattr(节, "函数限制", None))
            原型.append(f"static{属性} {self.C型(返回)} {C名}({参型});")

        出 = [运行时C, "", _归类表C(), ""]
        出.append(辅助C)
        出.append(闭包辅助C)
        出.append(任意方法C)   # 类型推不出来时按运行期分派（库里的 `任意.条目()` 靠它）
        if self.用图像:
            出.append(图像C)
        if self.用游戏:
            出.append(游戏C)      # 依赖 图像C（读图 / 存图）
        if self.用网络:
            出.append(网络C)
        出.extend(self._类前置())   # 结构体要先有，实例类型的全局变量才声明得出
        出.extend(self._池前置())   # 池的存储和空闲栈，同样得排在使用前
        出.extend(self.前置)        # 全局变量先落地，`导入幼雅` 才 #define 得到
        if self.用线程:
            出.extend(self.并行码)   # 分片函数要看得见上面那些全局变量
        出.extend(self.C导入)
        出.extend(self.C码)
        出.extend(原型)
        出.extend(self.闭包码)
        出.append("")
        出.extend(self.类码)
        出.extend(self.函数码)
        出.append("")
        if self.有用户main:
            if 主体:
                raise 后端不支持(
                    "`c` 块里写了 `main`，幼雅这边也还有顶层语句，两个入口抢着当 main",
                    "二选一：要么把 C 里的 main 改名（比如 `int zwyy_c_main(void)`，"
                    "再在幼雅里用 `外部 定义` 调它），"
                    "要么 C 块里不要写 main、只写普通函数让幼雅调用")
            return "\n".join(出) + "\n"
        出.append("int main(int argc, char **argv) {")
        出.append("#ifdef _WIN32")
        出.append("    SetConsoleOutputCP(65001);")
        出.append("#endif")
        出.append("    /* 行缓冲：服务端/长跑程序被重定向到日志时也照样一行行落盘，")
        出.append("       不会攒到退出才写出来 */")
        出.append("    setvbuf(stdout, NULL, _IOLBF, 8192);")
        出.append("    zy_参数存(argc, argv);")
        出.append("    zy_文件 = " + C串(os.path.basename(self.文件) if self.文件 else "?") + ";")
        出.append("    zy_打印备();   /* 并行块里几条线程一起 `显示` 时靠它守整行 */")
        出.append("    zy_随机种();")
        出.append("    zy_初始化((char *)&argc);")
        出.extend(self.根注册)
        if self.类:
            出.append("    zyc_注册();")
        出.extend(主体)
        出.append("    return 0;")
        出.append("}")
        return "\n".join(出) + "\n"

    # -------------------------------------------------- 函数

    @staticmethod
    def _有返回值(节点们):
        """函数体里有没有「返回 值」——决定不写返回类型时退回 任意 还是 空。"""
        for 节 in 节点们:
            if isinstance(节, (list, tuple)):
                if 生成器._有返回值(节):
                    return True
                continue
            if getattr(节, "种类", None) == "返回" and \
                    getattr(节, "值", None) is not None:
                return True
            for 值 in vars(节).values():
                if isinstance(值, (list, tuple)) and \
                        生成器._有返回值(值):
                    return True
        return False

    def _收函数(self, n):
        参数表 = []
        for 参 in n.参数:
            # 不写类型的参数不逼用户写：退回「任意」，照样能编，只是不快。
            # 尊重写法比追求速度优先——想快的人自己会标上。
            型 = self.注解(参.get("类型")) or "任意"
            参数表.append((参["名"], 型, 参.get("默认")))
        返回 = self.注解(n.返回类型)
        if 返回 is None:
            返回 = "任意" if self._有返回值(n.体) else "空"
        C名 = f"zf_{n.名}"
        self.函数[n.名] = (C名, 返回, 参数表, n)

    @staticmethod
    def _函数属性(限制词们):
        """函数级限制词 -> C 属性串（放在 static 与返回型之间）。"""
        属性 = []
        for 词 in (限制词们 or []):
            if 词 == "内联":
                属性.append("inline __attribute__((always_inline))")
            elif 词 == "热":
                属性.append("__attribute__((hot))")
            elif 词 == "冷":
                属性.append("__attribute__((cold, noinline))")
            elif 词 == "纯":
                属性.append("__attribute__((pure))")
        return (" " + " ".join(属性)) if 属性 else ""

    def _生成函数(self, n):
        C名, 返回, 参数表, _ = self.函数[n.名]
        参码 = []
        for 参 in 参数表:
            参码.append(f"{self.C型(参[1])} {self.新号()}")
        属性 = self._函数属性(getattr(n, "函数限制", None))
        签名 = (f"static{属性} {self.C型(返回)} {C名}"
                f"({', '.join(参码) if 参码 else 'void'})")
        体 = []
        旧变, 旧返, 旧缩 = dict(self.变量), self.返回型, self.缩进
        旧槽, 旧界 = list(self.收尾栈), list(self.循环界)
        旧在函数 = getattr(self, "在函数", False)
        self.在函数 = True
        self.变量 = {}
        self.返回型 = 返回
        self.缩进 = 1
        self.收尾栈, self.循环界 = [], []
        声明行 = []
        for 序, 参 in enumerate(参数表):
            C参 = 参码[序].split()[-1]
            self.变量[参[0]] = [C参, 参[1]]
        self._预声明(n.体, 声明行)
        行 = list(声明行)
        for s in n.体:
            行.extend(self.语句(s))
        if not self.构建中():
            # 栈追踪是为了普通模式出错时能报「在哪个函数里」；
            # 构建工程要的是速度，每次调用两次函数 + 一次字符串比较免掉。
            行.insert(0, "    " + f"zy_入栈({C串(n.名)});")
            行.append("    zy_出栈();")
        if 返回 != "空":
            行.append("    " + f"return {基础默认.get(返回, '0')};")
        体 = 行
        self.变量, self.返回型, self.缩进 = 旧变, 旧返, 旧缩
        self.收尾栈, self.循环界 = 旧槽, 旧界
        self.在函数 = 旧在函数
        self.函数码.append(签名 + " {")
        self.函数码.extend(体)
        self.函数码.append("}")
        self.函数码.append("")

    def _预声明(self, 语句们, 行, 顶层=False):
        """把块内的局部变量集中声明在块入口。"""
        for s in 语句们:
            self._预声明一(s, 行, 顶层)

    def _预声明一(self, s, 行, 顶层=False):
        种 = s.种类
        if 种 == "赋值" and s.目标.种类 == "标识符":
            if s.运算符 == "=":
                self.声明(s.目标.名, self.式型(s.值), 输出=行, 全局=顶层)
        elif 种 == "赋值标注":
            型 = self.注解(s.类型)
            if (self.构建中()
                    and 型.replace(" ", "") in ("列表<整数>", "列表〈整数〉")
                    and getattr(s.值, "种类", None) == "列表"
                    and not s.值.元素):
                型 = "整列"      # 只有「标注 列表<整数> + 空列表」才换连续存储
            self.声明(s.名, 型, 输出=行, 全局=顶层,
                      限制=getattr(s, "限制", None))
        elif 种 == "常量定义":
            self.声明(s.名, self.注解(s.类型) or self.式型(s.值), 输出=行,
                      全局=顶层)
        elif 种 == "解构赋值":
            元们 = self.元组元素型(self.式型(s.值))
            for i, 目标 in enumerate(s.目标):
                if 目标.种类 == "标识符":
                    型 = 元们[i] if i < len(元们) else "任意"
                    self.声明(目标.名, 型, 输出=行)
        elif 种 == "如果":
            for _, 体 in s.分支:
                self._预声明(体, 行)
            if s.否则:
                self._预声明(s.否则, 行)
        elif 种 in ("循环", "延迟"):
            self._预声明(s.体, 行)
        elif 种 == "遍历":
            被遍历 = self.式型(s.可迭代)
            元素 = self._遍历元素型(被遍历, s.变量)
            self._遮蔽全局(s.变量, 元素, 键=id(s), 出=行)
            try:
                self.声明(s.变量, 元素, 输出=行)
                self._预声明(s.体, 行)
            finally:
                self._还原全局(s.变量)
        elif 种 == "试错":
            self._预声明(s.体, 行)
            for 项 in s.处理:
                if 项[1]:
                    self.声明(项[1], "任意", 输出=行)
                self._预声明(项[2], 行)
            if s.最终:
                self._预声明(s.最终, 行)
        elif 种 == "构建":
            self.声明(s.名, "文本", 输出=行)
            self._预声明(s.体, 行)
        elif 种 == "串":
            self._预声明(s.语句, 行)

    # -------------------------------------------------- 语句

    def 语句(self, s, 顶层=False):
        方法 = getattr(self, "_句_" + s.种类, None)
        if 方法 is None:
            raise 后端不支持(f"C 后端还不支持语句 `{s.种类}`")
        旧精 = self.精确行号
        if s.种类 == "试错":
            # 试错块里就是要看清到底哪句炸的，行号一律精确
            self.精确行号 = True
        try:
            出 = 方法(s, 顶层)
        finally:
            self.精确行号 = 旧精
        行 = getattr(s, "行", 0)
        if 行 and s.种类 not in ("协议", "函数定义", "类定义", "py块"):
            if not self._要刷行号():
                return 出
            # 原生报错也要能指到「第几行」，顺手还能给调试器用
            return ["    " + f"zy_行 = {行};"] + 出
        return 出

    def _要刷行号(self):
        """这一句要不要在前面写 `zy_行 = N;`。

        构建工程（文件头一行 `构建工程`）里，循环体内的每一句都刷行号会把
        热循环拖慢：行号是个全局 int，每迭代多写几次就是几次内存写，而且
        会挡住循环优化。实测「列表追加 30 万 + 求和」从 1.36×C 降到 1.11×C
        靠的就是这一条。

        代价：循环体内报错指到「循环那一行」而不是具体那句。`--精确行号`
        可以要回逐句精确；`试错` 块里也始终精确（那本来就不是热路径）。
        """
        if self.精确行号:
            return True
        if not self.构建中():
            return True
        return not bool(self.循环界)

    def _句_结构(self, s, 顶层=False):
        # 结构本身在 `_类前置` 里已经生成了 typedef，这里不产代码
        return []

    def _句_预声明(self, s, 顶层=False):
        # `预声明 非 …` 是给工具链看的承诺，不产 C 代码；
        # 违规的 `声明 py` / `声明 c` 在语法层就被拦下了。
        return []

    def _句_构建工程(self, s, 顶层=False):
        # `构建工程` 只管怎么查、怎么编，本身不产 C 代码。
        return []

    def _句_特殊声明(self, s, 顶层=False):
        # `特殊声明 幼儿` 只改报错口径，不产 C 代码。
        return []

    def _句_汇编块(self, s, 顶层=False):
        # 原样内联：用户自己负责寄存器与内存副作用，
        # 这里只保证「汇编片段和幼雅代码待在同一个函数里」，不替人做寄存器分配。
        行们 = (s.源 or "").splitlines()
        文 = "\n" + "\n".join("    " + 行 for 行 in 行们) + "\n"
        # 变成 C 字符串字面量：反斜杠、引号、换行都要转义
        转义 = (文.replace("\\", "\\\\")
                    .replace('"', '\\"')
                    .replace("\n", "\\n"))
        return [f'    __asm__ __volatile__("{转义}");']

    def _句_py块(self, s, 顶层=False):
        raise 后端不支持(
            "`py` 块只能解释器跑（`幼雅 运行`）。要构建原生程序，"
            "请把这一段改成幼雅写法；原生端不做“偷偷起 Python”这种事，"
            "否则同一份 .zwyy 在两边行为就不一致了")

    def _句_串(self, s, 顶层=False):
        出 = []
        for x in s.语句:
            出.extend(self.语句(x, 顶层))
        return 出

    def _句_协议(self, s, 顶层=False):
        return []

    def _收协议(self, s):
        方法 = {}
        if s.名 in self.类:
            raise 后端不支持(f"`{s.名}` 既是协议又是类，原生端名字不能撞")
        for m in s.成员:
            参数表 = []
            for 参 in (m.参数 or []):
                型 = self.注解(参.get("类型"))
                if 型 is None:
                    raise 后端不支持(
                        f"协议 `{s.名}` 的 `{m.名}` 里，参数 `{参['名']}` 要写类型")
                参数表.append((参["名"], 型))
            返回 = self.注解(m.返回类型) or "空"
            方法[m.名] = (返回, 参数表)
        self.协议[s.名]["方法"] = 方法

    def _核对协议(self):
        """实现类的方法签名必须和协议逐位一致。

        原生端调用协议成员是「按协议签名强转函数指针」，签名不一致就是
        未定义行为，所以宁可这里直接拒绝，也不能放过去。
        """
        for 协名, 协 in self.协议.items():
            for 方法名, (返回, 参数表) in 协["方法"].items():
                for 类名, 类 in self.类.items():
                    实现 = 类["方法"].get(方法名)
                    if 实现 is None:
                        continue
                    实现返, 实现参表 = 实现[0], 实现[1]
                    if len(实现参表) != len(参数表):
                        raise 后端不支持(
                            f"`{类名}.{方法名}` 的参数个数和协议 `{协名}` 对不上",
                            f"协议要 {len(参数表)} 个，这里是 {len(实现参表)} 个")
                    for 序, (参名, 参型) in enumerate(参数表):
                        if self.C型(实现参表[序][1]) != self.C型(参型):
                            raise 后端不支持(
                                f"`{类名}.{方法名}` 的第 {序 + 1} 个参数"
                                f"和协议 `{协名}` 的写法不一样",
                                f"协议是「{参型}」，实现是「{实现参表[序][1]}」；"
                                "原生端要按协议签名调用，两边必须一字不差")
                    if self.C型(实现返) != self.C型(返回):
                        raise 后端不支持(
                            f"`{类名}.{方法名}` 的返回类型和协议 `{协名}` 对不上",
                            f"协议是「{返回}」，实现是「{实现返}」")

    def _句_c块(self, s, 顶层=False):
        if not 顶层:
            raise 后端不支持("`c` 块只能写在文件最外层，函数或类里面不行")
        self._c块登记(s)
        源 = (s.源 or "").strip("\n")
        if not 源.strip():
            return []
        self.C码.append("/* ===== 声明 c：用户 C 代码开始 ===== */")
        self.C码.extend(源.split("\n"))
        self.C码.append("/* ===== 声明 c：用户 C 代码结束 ===== */")
        for 行 in 源.split("\n"):
            码 = 行.split("//")[0]
            if re.match(r"\s*(?:[A-Za-z_][\w ]*[\s*]+)?main\s*\(", 码):
                self.有用户main = True
                break
        return []

    def _c块登记(self, s):
        """`导入幼雅` 编成 #define、`导出幼雅` 登记成外部函数/常量。

        在生成主体代码之前先登记一遍，这样后面的幼雅代码能直接调 C 函数；
        导出常量直接当全局变量用（`找名` 会把它当 C 名字符串用）。
        """
        if id(s) in self._c块登记过:
            return
        self._c块登记过.add(id(s))
        导入 = getattr(s, "导入", None)
        for 名 in (导入 if isinstance(导入, list) else (["全部"] if 导入 else [])):
            if 名 in ("全局", "全部", "*"):
                for 全名, 变 in self.全局.items():
                    self.C导入.append(f"#define {全名} ({变[0]})")
                continue
            变 = self.全局.get(名)
            if 变 is None:
                raise 后端不支持(
                    f"`导入幼雅 {名}`：幼雅这边没有叫 `{名}` 的全局变量",
                    "`导入幼雅` 只能拿文件最外层的变量（函数里的局部变量 C 够不着）")
            self.C导入.append(f"#define {名} ({变[0]})")
        for 项 in (getattr(s, "导出", None) or []):
            if getattr(项, "函数", False):
                参数表 = []
                for p in 项.参数:
                    型 = self.注解(p.get("类型"))
                    if 型 is None:
                        raise 后端不支持(
                            f"`导出幼雅 {项.名}` 的参数 `{p['名']}` 要写类型",
                            "照幼雅函数写：`导出幼雅 加法（甲：整数，乙：整数）-> 整数`")
                    参数表.append((p["名"], 型))
                返回 = self.注解(项.返回类型) or "空"
                self.外部函数[项.名] = (项.C名, 返回, 参数表)
            else:
                型 = self.注解(项.类型) or "任意"
                if 项.名 in self.全局:
                    raise 后端不支持(f"`导出幼雅 {项.名}` 和幼雅里的同名变量撞了")
                self.全局[项.名] = [项.C名, 型]

    def _句_导出(self, s, 顶层=False):
        return []

    def _句_导入(self, s, 顶层=False):
        self.模块.add(s.模块)
        return []

    def _句_从导入(self, s, 顶层=False):
        self.模块.add(s.模块)
        for 名 in s.名字:
            self.从导入[名] = s.模块
        return []

    def _句_常量定义(self, s, 顶层=False):
        代码, 型 = self.式(s.值)
        C名 = self.声明(s.名, self.注解(s.类型) or 型, 全局=顶层)
        左型 = (self.全局.get(s.名) or self.变量.get(s.名))[1]
        return [f"    {C名} = {self.到型(代码, 型, 左型)};"]

    def _句_显示(self, s, 顶层=False):
        出 = []
        if s.值 is None:
            出.append("    zy_打印行(\"\");")
            return 出
        代码, 型 = self.式(s.值)
        值 = self.到值(代码, 型)
        出.append("    { const char *zy_t = zy_值显文(" + 值 + ");")
        出.append("      zy_打印行(zy_t); free((void *)zy_t); }")
        return 出

    def _句_产出(self, s, 顶层=False):
        raise 后端不支持(
            "`产出`（生成器）只能在解释器里跑，C 后端做不了挂起/恢复",
            "要协程/生成器就用解释器跑：`幼雅.py 运行 文件.zwyy`")

    def _句_帮助(self, s, 顶层=False):
        """`帮助 名` 在原生端也一样：打同一份说明（编译期就把文本定死）。"""
        from . import 帮助 as _帮助
        if s.目标 is None:
            文 = _帮助.总览.rstrip("\n")
        else:
            文 = _帮助.渲染全部(s.目标)
        出 = []
        for 行文 in 文.split("\n"):
            出.append('    printf("%s\\n", ' + C串(行文) + ");")
        return 出

    def _句_断言(self, s, 顶层=False):
        条, _ = self.式(s.条件)
        if s.消息 is not None:
            消息, _ = self.式(s.消息)
        else:
            消息 = C串("断言失败")
        return ["    zy_断言(" + 条 + ", " + 消息 + ");"]

    def _句_表达式语句(self, s, 顶层=False):
        代码, _ = self.式(s.值)
        return ["    (void)(" + 代码 + ");"]

    def _界守(self, C名, 名):
        """`--严格限制` 下的值域守护行（普通构建里是空 inline，零开销）。"""
        域 = self.值域码.get(C名)
        if not 域:
            return []
        return [f"    zy_界((int64_t)({C名}), {域[0]}LL, {域[1]}LL, {C串(名)});"]

    def _句_赋值(self, s, 顶层=False):
        if getattr(s.值, "种类", None) == "匿名函数":
            raise 后端不支持(
                "C 后端不保存函数值——`函数(...)` 只能直接写在 "
                "`映射 / 筛选 / 归约 / 排序` 的参数里")
        目标 = s.目标
        代码, 型 = self.式(s.值)
        算 = getattr(s, "运算符", "=") or "="
        if 算 not in ("=", "＝", ""):
            旧码, 旧型 = self.式(目标)
            代码, 型 = self.二元式(算[:-1], 旧码, 旧型, 代码, 型)
        if 目标.种类 == "标识符":
            if 目标.名 not in self.变量 and getattr(self, "在函数", False):
                C名 = self.声明(目标.名, 型)      # 函数里新赋值 = 新局部
            elif 顶层:
                C名 = self.声明(目标.名, 型, 全局=True)
            else:
                C名 = self.找名(目标.名)[0]
            左型条 = self.变量.get(目标.名)
            if 左型条 is None and not getattr(self, "在函数", False):
                左型条 = self.全局.get(目标.名)
            左型 = 左型条[1] if 左型条 else 型
            if 左型 == "任意":
                return [f"    {C名} = {self.到值(代码, 型)};"]
            右 = self.到型(代码, 型, 左型)
            return [f"    {C名} = {右};"] + self._界守(C名, 目标.名)
        if 目标.种类 == "取索引":
            对象, 对象型 = self.式(目标.对象)
            索引, _ = self.式(目标.索引)
            if 对象型.startswith("数组<"):
                元素, _长 = self.拆数组(对象型)
                右 = self.到型(代码, 型, 元素)
                return [f"    ({对象})[{索引}] = {右};"]
            if self.是整列(对象型):
                return [f"    zy_整列设({对象}, {索引}, "
                        f"{self.到型(代码, 型, '整数')});"]
            if 对象型.startswith("列表"):
                return [f"    zy_列表设({对象}, {索引}, {self.到值(代码, 型)});"]
            if 对象型.startswith("字典"):
                键, 键型 = self.式(目标.索引)
                return [f"    zy_字典增({对象}, {self.到值(键, 键型)}, "
                        f"{self.到值(代码, 型)});"]
        if 目标.种类 == "取成员":
            对象, 对象型 = self.式(目标.对象)
            if 对象型.startswith("实例:"):
                类 = self.类[对象型[3:]]
                if 类.get("是结构"):
                    if 目标.名 not in 类["字段"]:
                        raise 后端不支持(
                            f"结构 `{类['名']}` 里没有字段 `{目标.名}`")
                    序 = 类["序"][目标.名]
                    右 = self.到型(代码, 型, 类["字段"][目标.名])
                    return [f"    (({对象}).f{序}) = {右};"]
                if 目标.名 in 类["属性"]:
                    信息 = 类["属性"][目标.名]
                    if 信息["设"] is None:
                        raise 后端不支持(f"属性 `{目标.名}` 是只读的，写不进去")
                    右 = self.到型(代码, 型, 信息["类型"])
                    return [f"    zyc_{信息['编号']}_s_{目标.名}("
                            f"(zyc_{信息['编号']} *)({对象}), {右});"]
                if 目标.名 in 类["字段"]:
                    序 = 类["序"][目标.名]
                    右 = self.到型(代码, 型, 类["字段"][目标.名])
                    return [f"    (({对象})->f{序}) = {右};"]
        raise 后端不支持("C 后端还不支持这种赋值目标")

    def _句_赋值标注(self, s, 顶层=False):
        型 = self.注解(s.类型)
        空整数列表 = (self.构建中()
                      and 型.replace(" ", "") in ("列表<整数>", "列表〈整数〉")
                      and getattr(s.值, "种类", None) == "列表"
                      and not s.值.元素)
        if 空整数列表:
            型 = "整列"          # 只有这种写法才换成连续 int64 存储
        数组 = self.拆数组(型)
        初值 = []
        if 数组 is not None and getattr(s, "值", None) is not None:
            if (getattr(s.值, "种类", None) != "列表"
                    or any(getattr(x, "种类", None) not in ("常量", "数字")
                           for x in s.值.元素)):
                raise 后端不支持(
                    "定长数组的初值只能是「一串数字字面量」，"
                    "例如 `数组<整数, 8> 表 = [1, 2, 3]`；"
                    "其他写法先声明成零值再用 `表[0] = …` 填")
            元素0, 长 = 数组
            初值 = list(s.值.元素)
            if len(初值) > 长:
                raise 后端不支持(
                    f"初值给了 {len(初值)} 个，可数组只开 {长} 个格子")
        if 型 and (型.startswith("池<") or 型.startswith("池〈")):
            信息 = self._收池(型)
            C名 = (self.声明(s.名, 型, 全局=True) if 顶层
                   else self.找名(s.名)[0])
            return [f"    {信息['名']}_初始化(&{C名});"]
        if 数组 is not None:
            C名 = (self.声明(s.名, 型, 全局=True) if 顶层
                   else self.找名(s.名)[0])
            元素, 长 = 数组
            元素C = self.C型(元素)
            出 = [f"    {C名} = ({元素C} *)zy_分配(sizeof({元素C}) * {长});",
                  f"    memset({C名}, 0, sizeof({元素C}) * {长});"]
            for k, 字 in enumerate(初值):
                码, _型 = self.式(字)
                出.append(f"    {C名}[{k}] = {self.到型(码, 元素, 元素)};")
            return 出
        if getattr(s, "值", None) is None:
            if 顶层:
                C名 = self.声明(s.名, 型, 全局=True)
            else:
                C名 = self.找名(s.名)[0]
            return []               # 标量零值：C 的静态/局部变量本来就是 0
        if (self.是整列(型) and getattr(s.值, "种类", None) == "列表"
                and not s.值.元素):
            C名 = (self.声明(s.名, 型, 全局=True) if 顶层
                   else self.找名(s.名)[0])
            return [f"    {C名} = zy_整列新();"]
        代码, 值型 = self.式(s.值)
        if 顶层:
            C名 = self.声明(s.名, 型, 全局=True)
        else:
            C名 = self.找名(s.名)[0]
        左型 = (self.全局.get(s.名) or self.变量.get(s.名))[1]
        右 = self.到型(代码, 值型, 左型)
        return [f"    {C名} = {右};"] + self._界守(C名, s.名)

    def _句_自增(self, s, 顶层=False):
        if s.目标.种类 == "标识符":
            变 = self.找名(s.目标.名)
            return ([f"    {变[0]} += {s.增量};"]
                    + self._界守(变[0], s.目标.名))
        if s.目标.种类 == "取成员":
            对象, 对象型 = self.式(s.目标.对象)
            if 对象型.startswith("实例:"):
                类 = self.类[对象型[3:]]
                if s.目标.名 in 类["字段"]:
                    return [f"    (({对象})->f{类['序'][s.目标.名]}) += {s.增量};"]
                if s.目标.名 in 类["属性"]:
                    信息 = 类["属性"][s.目标.名]
                    if 信息["设"] is None:
                        raise 后端不支持(f"属性 `{s.目标.名}` 是只读的，改不了")
                    i = 信息["编号"]
                    读 = f"zyc_{i}_p_{s.目标.名}((zyc_{i} *)({对象}))"
                    return [f"    zyc_{i}_s_{s.目标.名}((zyc_{i} *)({对象}), "
                            f"{读} + {s.增量});"]
        raise 后端不支持("这种自增目标 C 后端还不支持")

    @staticmethod
    def 元组元素型(型):
        """把 `元组<整数，文本>` 拆成 ["整数", "文本"]，拆不出就空表。"""
        型 = (型 or "").replace("〈", "<").replace("〉", ">")
        if "<" not in 型 or ">" not in 型:
            return []
        内 = 型[型.find("<") + 1: 型.rfind(">")].strip()
        if not 内:
            return []
        出 = []
        for 段 in 内.replace("，", ",").split(","):
            段 = 段.strip()
            if 段:
                出.append(段)
        return 出

    def _句_解构赋值(self, s, 顶层=False):
        代码, 型 = self.式(s.值)
        元们 = self.元组元素型(型)
        出 = []
        临 = self.新号("d")
        出.append(f"    zy_元组 *{临} = (zy_元组 *)({self.到值(代码, 型)}.u);")
        for i, 目标 in enumerate(s.目标):
            元型 = 元们[i] if i < len(元们) else "任意"
            if 顶层:
                C名 = self.声明(目标.名, 元型, 全局=True)
            else:
                C名 = self.找名(目标.名)[0]
            源型 = "任意"
            出.append(f"    {C名} = {self.到型(f'({临})->a[{i}]', 源型, 元型)};")
        return 出

    def 条件码(self, 条件):
        """条件表达式 -> C 里合法的真/假。

        `任意` 走 `zy_布值`，真值规则和解释器完全一致（空/0/假/空文本/空容器为假）。
        """
        码, 型 = self.式(条件)
        if 型 == "任意":
            return f"zy_布值({码})"
        if 型 in ("布尔", "整数", "小数"):
            return 码
        raise 后端不支持(f"条件要是布尔，这里是「{型}」")

    def _句_如果(self, s, 顶层=False):
        出 = []
        for i, (条件, 体) in enumerate(s.分支):
            条 = self.条件码(条件)
            出.append(("    if (" if i == 0 else "    else if (") + 条 + ") {")
            self.缩进 += 1
            出.extend(self.结构块(体))
            self.缩进 -= 1
            出.append("    }")
        if s.否则 is not None:
            出[-1] = 出[-1] + " else {"
            self.缩进 += 1
            出.extend(self.结构块(s.否则))
            self.缩进 -= 1
            出.append("    }")
        return 出

    def _句_循环(self, s, 顶层=False):
        出 = []
        if s.条件 is None:
            出.append("    while (1) {")
        else:
            出.append("    while (" + self.条件码(s.条件) + ") {")
        self.缩进 += 1
        self.循环界.append(len(self.收尾栈))
        try:
            出.extend(self.结构块(s.体))
        finally:
            self.循环界.pop()
        self.缩进 -= 1
        出.append("    }")
        return 出

    def _遍历元素型(self, 被遍历, 变量名=""):
        """`遍历 X 中 项`：从可迭代对象的类型推出元素类型。"""
        if 被遍历.startswith("实例:"):
            类信息 = self.类.get(被遍历[3:])
            方法 = None
            if 类信息 is not None:
                for 试 in ("每个", "迭代"):
                    if 试 in 类信息["方法"]:
                        方法 = 类信息["方法"][试]
                        break
            if 方法 is None:
                raise 后端不支持(
                    f"类 `{被遍历[3:]}` 没有 `每个()` 方法，C 后端不会遍历它")
            return 元素型(方法[0])
        if 被遍历 == "整列":
            return "整数"
        if 被遍历 == "文本" or 被遍历.startswith("文本"):
            return "文本"          # 拆成单个字
        if 被遍历.startswith("数组<"):
            return self.拆数组(被遍历)[0]
        if 被遍历.startswith("字典"):
            内 = (被遍历[3:-1] if 被遍历.startswith("字典<")
                  else "").replace(",", "，")
            段 = 顶层切(内)
            return 段[0] if 段 and 段[0] else "任意"
        元素 = 元素型(被遍历)
        # 0.12.19：元素推不出来时不再拒绝构建，改成运行期取值（zy_值）。
        # 库里的 `列表<任意>`（JSON 解析结果、token 流）就靠这条路走原生。
        return 元素

    def _遮蔽全局(self, 名, 型, 键=None, 出=None):
        """遍历/试错变量与顶层全局同名时，先把全局遮起来（局部优先）。

        不遮蔽的话，`遍历 表 中 行` 会把全局 `行` 的静态类型套到循环变量上，
        后面一句 `行.某方法()` 就按全局的类去解析，直接报「收窄不了」。
        """
        栈 = getattr(self, "_遮蔽栈", None)
        if 栈 is None:
            self._遮蔽栈 = 栈 = []
        if 名 in self.全局 and 名 not in self.变量 and 出 is not None:
            # 只在预声明阶段真遮蔽：生成阶段直接查 遮蔽名 拿 C 名，
            # 否则变量表跨函数共享，会串到别的同名变量上。
            旧 = self.全局.pop(名)
            C名 = self.声明(名, 型, 输出=出)
            self.遮蔽名[键] = C名
            self.变量[名] = [C名, 型]
            栈.append((名, 旧, True))
            return True
        栈.append((名, None, False))
        return False

    def _还原全局(self, 名):
        栈 = getattr(self, "_遮蔽栈", None)
        if not 栈:
            return
        名0, 旧, 真 = 栈.pop()
        if 真:
            self.变量.pop(名0, None)
            self.全局[名0] = 旧

    def _句_遍历(self, s, 顶层=False):
        对象, 对象型 = self.式(s.可迭代)
        元素 = self._遍历元素型(对象型, s.变量)
        遮名 = self.遮蔽名.get(id(s))
        if 遮名:
            self.变量[s.变量] = [遮名, 元素]
        try:
            return self._遍历体(s, 对象, 对象型)
        finally:
            if 遮名:
                self.变量.pop(s.变量, None)

    def _遍历体(self, s, 对象, 对象型):
        出 = []
        变 = self.找名(s.变量)
        临 = self.新号("i")
        列表临 = self.新号("l")
        if 对象型.startswith("数组<"):
            # 定长数组：直接按下标走，连长度都不用算
            元素型, 长 = self.拆数组(对象型)
            元素C = self.C型(元素型)
            出.append(f"    for (int64_t {临} = 0; {临} < {长}LL; {临}++) {{")
            self.缩进 += 1
            出.append("    " + f"{变[0]} = "
                       + self.到型(f"({对象})[{临}]", 元素型, 变[1]) + ";")
            self.循环界.append(len(self.收尾栈))
            try:
                出.extend(self.结构块(s.体))
            finally:
                self.循环界.pop()
            self.缩进 -= 1
            出.append("    }")
            return 出
        if 对象型 == "整列":
            出.append(f"    zy_整列 *{列表临} = {对象};")
        elif 对象型 in ("列表",) or 对象型.startswith("列表<"):
            出.append(f"    zy_列表 *{列表临} = {对象};")
        elif 对象型 == "字典" or 对象型.startswith("字典<"):
            出.append(f"    zy_列表 *{列表临} = zy_字典键({对象});")
        elif 对象型 == "文本":
            出.append(f"    zy_列表 *{列表临} = zy_文拆字({对象});")
        elif 对象型 == "集合" or 对象型.startswith("集合<"):
            出.append(f"    zy_列表 *{列表临} = zy_集合列({对象});")
        elif 对象型.startswith("实例:"):
            类 = self.类[对象型[3:]]
            方法 = None
            调名 = None
            for 试 in ("每个", "迭代"):
                if 试 in 类["方法"]:
                    方法 = 类["方法"][试]
                    调名 = 试
                    break
            if 方法 is None:
                raise 后端不支持(
                    f"类 `{对象型[3:]}` 没有 `每个()` 方法，C 后端不会遍历它")
            返回, 参数表 = 方法[0], 方法[1]
            if 参数表:
                raise 后端不支持(f"`{调名}()` 不能带参数：`遍历` 只调它一次")
            指针 = f"{self.C型(返回)} (*)(void *)"
            调用 = (f"(({指针})((zy_头 *)({对象}))->类型->方法"
                    f"[{self.方法槽[调名]}])((void *)({对象}))")
            if 返回 in ("列表",) or 返回.startswith("列表<"):
                出.append(f"    zy_列表 *{列表临} = {调用};")
            elif 返回 == "字典" or 返回.startswith("字典<"):
                出.append(f"    zy_列表 *{列表临} = zy_字典键({调用});")
            elif 返回 == "文本":
                出.append(f"    zy_列表 *{列表临} = zy_文拆字({调用});")
            elif 返回 == "集合" or 返回.startswith("集合<"):
                出.append(f"    zy_列表 *{列表临} = zy_集合列({调用});")
            else:
                raise 后端不支持(
                    f"`{对象型[3:]}.{调名}()` 返回「{返回}」，"
                    "C 后端只能遍历列表/字典/集合/文本")
        elif 对象型 == "任意":
            # 运行期才知是什么：先问 `zy_任列(值)` 要一个列表出来
            出.append(f"    zy_列表 *{列表临} = zy_任列({对象}, \"遍历\");")
        else:
            raise 后端不支持(f"C 后端不会遍历「{对象型}」")
        出.append(f"    for (int64_t {临} = 0; {临} < {列表临}->n; {临}++) {{")
        self.缩进 += 1
        if 对象型 == "整列":
            元素 = f"{列表临}->a[{临}]"
            出.append("    " + f"{变[0]} = {self.到型(元素, '整数', 变[1])};")
        else:
            元素 = f"zy_列表取({列表临}, {临})"
            出.append("    " + f"{变[0]} = {self.取值到型(元素, 变[1])};")
        self.循环界.append(len(self.收尾栈))
        try:
            出.extend(self.结构块(s.体))
        finally:
            self.循环界.pop()
        self.缩进 -= 1
        出.append("    }")
        return 出

    def _句_并行遍历(self, s, 顶层=False):
        """`并行 遍历 表 中 项 ：`——按核数切片，每片一条线程。

        能切的是「内存里摊得平」的集合：列表（含整列）、定长数组、字典（切键）、
        集合、文本（切字符）。块体里**只许碰全局变量和循环变量**，碰局部变量会报错
        —— 局部变量在线程里看不到（那是另一个栈）。
        """
        对象, 对象型 = self.式(s.可迭代)
        编号 = self.新号("pl")
        列表临 = f"zy_并{编号}_a"
        片函数 = f"zy_并{编号}_片"
        准备 = []
        取 = None

        if 对象型.startswith("数组<"):
            元素型, 长码 = self.拆数组(对象型)
            变型 = 元素型
            总长 = f"{长码}LL"
            集合C = self.C型(元素型)
            取 = ("到型", f"(({self.C型(元素型)} *){列表临})[i]", 元素型)
        elif 对象型 == "整列":
            变型 = "整数"
            总长 = f"{列表临}->n"
            集合C = "zy_整列"
            取 = ("到型", f"{列表临}->a[i]", "整数")
        elif 对象型 == "列表" or 对象型.startswith("列表<"):
            变型 = 对象型[3:-1].strip() if 对象型.startswith("列表<") else "任意"
            变型 = 变型 or "任意"
            总长 = f"{列表临}->n"
            集合C = "zy_列表"
            取 = ("值", f"zy_列表取({列表临}, i)", 变型)
        elif 对象型 == "字典" or 对象型.startswith("字典<"):
            变型 = "文本"
            总长 = f"{列表临}->n"
            集合C = "zy_列表"
            取 = ("值", f"zy_列表取({列表临}, i)", "文本")
            准备 = [f"    {列表临} = zy_字典键({对象});"]
        elif 对象型 == "集合" or 对象型.startswith("集合<"):
            变型 = 对象型[3:-1].strip() if 对象型.startswith("集合<") else "任意"
            变型 = 变型 or "任意"
            总长 = f"{列表临}->n"
            集合C = "zy_列表"
            取 = ("值", f"zy_列表取({列表临}, i)", 变型)
            准备 = [f"    {列表临} = zy_集合列({对象});"]
        elif 对象型 == "文本":
            变型 = "文本"
            总长 = f"{列表临}->n"
            集合C = "zy_列表"
            取 = ("值", f"zy_列表取({列表临}, i)", "文本")
            准备 = [f"    {列表临} = zy_文拆字({对象});"]
        else:
            raise 后端不支持(
                f"`并行 遍历` 不会切「{对象型}」——能并行的是 "
                f"列表（含整列）/ 定长数组 / 字典 / 集合 / 文本\n"
                f"  别的（实例、模块）想并行，先摊平成列表")

        变C = self.新号("x")
        元素C = self.C型(变型)

        # 生成块体：只让循环变量可见，别的局部变量一律看不见（→ 报错提示）
        旧变 = self.变量
        self.变量 = {s.变量: [变C, 变型]}
        旧缩 = self.缩进
        self.缩进 = 2
        try:
            体 = self.结构块(s.体)
        finally:
            self.变量 = 旧变
            self.缩进 = 旧缩

        方式, 元素代码, 源型 = 取
        if 方式 == "值":
            取值 = self.取值到型(元素代码, 变型)
        else:
            取值 = self.到型(元素代码, 源型, 变型)
        函数体 = [
            f"    {元素C} {变C};",
            f"    for (int64_t i = 起; i < 止; i++) {{",
            f"        {变C} = {取值};",
        ]
        函数体.extend(体)
        函数体.append("    }")

        self.用线程 = True
        self.并行码.append(f"static {集合C} *{列表临} = NULL;")
        self.并行码.append(f"static void {片函数}(int64_t 起, int64_t 止) {{")
        self.并行码.extend(函数体)
        self.并行码.append("}")

        出 = list(准备)
        if 方式 != "值" or not 准备:
            出.append(f"    {列表临} = ({对象});")
        出.append(f"    zy_并行({片函数}, (int64_t)({总长}));")
        return 出

    def _句_匹配(self, s, 顶层=False):
        目标码, 目标型 = self.式(s.目标)
        临 = self.新号("mm")
        补 = "    " * self.缩进
        出 = [f"{补}{{ /* 匹配 */"]
        if 目标型 in self.枚举:
            枚 = self.枚举[目标型]
            出.append(f"{补}zy_枚_{枚['编号']} {临} = {目标码};")
            条件们 = []
            for 模式, 体 in s.分支:
                标 = None
                绑名 = None
                绑型 = None
                if 模式.种类 == "枚举模式":
                    成员 = 枚["成员"].get(模式.成员)
                    if 成员 is None:
                        raise 后端不支持(
                            f"枚举 `{目标型}` 里没有 `{模式.成员}`")
                    标 = 成员[0]
                    if 模式.绑定:
                        绑名 = 模式.绑定[0]
                        绑型 = 成员[2][0][1] if 成员[2] else "任意"
                if 标 is None:
                    raise 后端不支持(
                        f"`情形` 要用枚举 `{目标型}` 的成员")
                出.append(f"{补}if ({临}.标签 == {标}) {{ /* 情形 */")
                旧变 = dict(self.变量)
                if 绑名:
                    出.append(补 + "    " + f"{self.C型(绑型)} {self.声明(绑名, 绑型)} "
                              f"= {self.取值到型(f'{临}.载荷', 绑型)};")
                self.缩进 += 1
                出.extend(self.结构块(体))
                self.缩进 -= 1
                self.变量 = 旧变
                出.append("    } else")
            出.append("    {")
            if s.否则:
                self.缩进 += 1
                出.extend(self.结构块(s.否则))
                self.缩进 -= 1
            出.append("    }")
            出.append("    }")
            return 出

        for i, (模式, 体) in enumerate(s.分支):
            if 模式.种类 == "字面模式":
                模码, 模型 = self.式(模式.值)
            elif 模式.种类 == "枚举模式":
                raise 后端不支持("`情形` 写的是枚举成员，但 `匹配` 的对象不是枚举")
            else:
                模码, 模型 = self.式(模式)
            判 = self.等值(目标码, 目标型, 模码, 模型)
            前 = "    if (" if i == 0 else "    else if ("
            出.append(前 + 判 + ") {")
            self.缩进 += 1
            出.extend(self.结构块(体))
            self.缩进 -= 1
            出.append("    }")
        出.append("    else {")
        if s.否则:
            self.缩进 += 1
            出.extend(self.结构块(s.否则))
            self.缩进 -= 1
        出.append("    }")
        出.append("    }")
        return 出

    def _句_构建(self, s, 顶层=False):
        缓 = self.新号("zb")
        出 = [f"    zy_缓 {缓} = zy_新缓();"]
        旧 = getattr(self, "写入缓冲", None)
        self.写入缓冲 = 缓
        try:
            self.缩进 += 1
            体 = self.结构块(s.体)
            self.缩进 -= 1
        finally:
            self.写入缓冲 = 旧
        出.extend(体)
        C名 = self.声明(s.名, "文本", 全局=顶层)
        出.append(f"    {C名} = zy_缓取(&{缓});")
        return 出

    def _句_构建(self, s, 顶层=False):
        """`构建 文：` + `写入 …`：一块 zy_缓 攒完再一次成串。
        这是「拼二十万行不分配」的写法，原生端直接落到栈上的缓冲。"""
        变 = self.找名(s.名)
        缓名 = self.新号("b")
        出 = [f"    zy_缓 {缓名} = zy_新缓();"]
        旧 = getattr(self, "写入缓冲", None)
        self.写入缓冲 = 缓名
        try:
            出.extend(self.结构块(s.体))
        finally:
            self.写入缓冲 = 旧
        出.append(f"    {变[0]} = {缓名}.p ? {缓名}.p : \"\";")
        return 出

    def _句_写入(self, s, 顶层=False):
        缓 = getattr(self, "写入缓冲", None)
        if 缓 is None:
            raise 后端不支持("`写入` 只能写在 `构建` 块里")
        # 文本插值直接往缓冲里写，不先拼出临时串 —— 拼 20 万行的时候，
        # 这一步就是「每行两次 malloc」和「一次都不分配」的差别。
        if getattr(s.值, "种类", None) == "文本":
            出 = []
            for 片 in s.值.片段:
                if 片[0] == "字面":
                    字 = C串(片[1])
                    出.append(f"    zy_缓写字(&{缓}, {字}, "
                              f"sizeof({字}) - 1);")
                    continue
                码, 型 = self.式(片[1])
                if 型 == "文本":
                    出.append(f"    zy_缓写(&{缓}, {码});")
                elif 型 == "整数" or self.值域(型) is not None:
                    出.append(f"    zy_缓写整(&{缓}, "
                              f"(int64_t)({码}));")
                elif 型.startswith("小数"):
                    出.append(f"    zy_缓写小(&{缓}, (double)({码}));")
                else:
                    出.append(f"    zy_缓写(&{缓}, {self.到文(码, 型)});")
            return 出
        代码, 型 = self.式(s.值)
        return [f"    zy_缓写(&{缓}, {self.到文(代码, 型)});"]

    def _句_延迟(self, s, 顶层=False):
        出 = []
        for x in s.体:
            出.extend(self.语句(x, 顶层))
        return 出

    def _句_返回(self, s, 顶层=False):
        if self.构建中():
            if s.值 is None or self.返回型 == "空":
                return self.收尾() + ["    return;"]
            代码, 型 = self.式(s.值)
            值 = (self.到值(代码, 型) if self.返回型 == "任意"
                  else self.到型(代码, 型, self.返回型))
            return self.收尾() + [f"    return {值};"]
        if s.值 is None or self.返回型 == "空":
            尾 = ["    zy_出栈();", "    return;"]
            return self.收尾() + 尾
        代码, 型 = self.式(s.值)
        if self.返回型 == "任意":
            值 = self.到值(代码, 型)
        else:
            值 = self.到型(代码, 型, self.返回型)
        # 先把返回值算出来、存进临时量，再出栈：这样表达式里出错时栈还是满的
        号 = self.新号("R")
        尾 = [
            "    { " + f"{self.C型(self.返回型)} {号} = {值};",
            f"      zy_出栈();",
            f"      return {号}; }}",
        ]
        return self.收尾() + 尾

    def _句_完成(self, s, 顶层=False):
        return ["    return 0;"]

    def _句_跳出(self, s, 顶层=False):
        界 = self.循环界[-1] if self.循环界 else 0
        return self.收尾(界) + ["    break;"]

    def _句_继续(self, s, 顶层=False):
        界 = self.循环界[-1] if self.循环界 else 0
        return self.收尾(界) + ["    continue;"]

    def _句_抛出(self, s, 顶层=False):
        代码, 型 = self.式(s.值)
        k = self.新号("E")
        if 型 == "文本":
            造 = f"zy_新错({代码}, \"用户错误\", {self.位置(s)})"
            段 = [f"    {{ zy_错 {k} = {造};", f"      zy_抛(&{k}); }}"]
        else:
            段 = [f"    zy_抛({代码});"]
        return self.收尾(0, 只处理=True) + 段

    def _句_重抛(self, s, 顶层=False):
        return self.收尾(0, 只处理=True) + ["    zy_抛(&zy_错误);"]

    def _句_试错(self, s, 顶层=False):
        k = self.新号()
        框 = f"_zy_f{k}"
        错 = f"_zy_e{k}"
        待 = f"_zy_p{k}"
        局 = f"_zy_ec{k}"
        出 = ["    { /* 试错 */",
              f"    int {错} = 0;",
              f"    zy_错 *{待} = 0;",
              f"    zy_错 {局};",
              f"    zy_框 *{框} = zy_框压();",
              f"    if (ZY_存({框}) == 0) {{"]
        层 = len(self.收尾栈)
        self.收尾栈.append([s.最终, 框, "体"])
        self.缩进 += 1
        try:
            出.extend(self.结构块(s.体))
        finally:
            self.缩进 -= 1
            self.收尾栈[层][1] = None
            self.收尾栈[层][2] = "处理"
        出.append(f"        zy_框弹({框});")
        出.append("    } else {")
        出.append(f"        {错} = 1; zy_框弹({框});")
        出.append("    }")
        if s.处理:
            出.append(f"    if ({错}) {{")
            出.append(f"        {局} = zy_错误;")
            for i, 项 in enumerate(s.处理):
                类名, 变量名, 体 = 项[0], 项[1], 项[2]
                前 = "        if (" if i == 0 else "        else if ("
                判 = "1" if not 类名 or 类名 in ("错误", "任意") else f"zy_错误是({C串(类名)})"
                出.append(前 + 判 + ") {")
                旧变 = dict(self.变量)
                if 变量名:
                    临 = self.新号()
                    出.append(f"            zy_错 *{临} = &{局};")
                    self.变量[变量名] = [临, "错误"]
                self.缩进 += 2
                出.extend(self.结构块(体))
                self.缩进 -= 2
                self.变量 = 旧变
                出.append("        }")
            出.append("        else { " + f"{待} = &{局};" + " }")
            出.append("    }")
        else:
            出.append(f"    if ({错}) {待} = &zy_错误;")
        if s.最终:
            self.收尾栈[层][2] = "最终"
            出.append("    { /* 最终 */")
            self.缩进 += 1
            出.extend(self.结构块(s.最终))
            self.缩进 -= 1
            出.append("    }")
        出.append(f"    if ({待}) zy_抛({待});")
        出.append("    }")
        self.收尾栈.pop()
        return 出

    def 结构块(self, 语句们):
        行 = []
        self._预声明(语句们, 行)
        for s in 语句们:
            行.extend(self.语句(s))
        return 行

    # -------------------------------------------------- 收尾

    def 收尾(self, 界=0, 只处理=False):
        出 = []
        for 层 in range(len(self.收尾栈) - 1, 界 - 1, -1):
            最终, 框, 阶段 = self.收尾栈[层]
            if 只处理 and 阶段 != "处理":
                continue
            if 层 in self.正在收尾:
                continue
            if not 最终:
                continue
            self.正在收尾.add(层)
            try:
                if 框:
                    出.append(f"    zy_框弹({框});")
                出.append("    { /* 最终（跳出去之前补跑） */")
                self.缩进 += 1
                出.extend(self.结构块(最终))
                self.缩进 -= 1
                出.append("    }")
            finally:
                self.正在收尾.discard(层)
        return 出

    # -------------------------------------------------- 表达式

    def 式(self, e):
        self._当 = e
        方法 = getattr(self, "_式_" + e.种类, None)
        if 方法 is None:
            raise 后端不支持(f"C 后端还不支持表达式 `{e.种类}`")
        return 方法(e)

    def _式_常量(self, e):
        值 = e.值
        if 值 is None:
            return "0", "空"
        if 值 is True:
            return "1", "布尔"
        if 值 is False:
            return "0", "布尔"
        if isinstance(值, int):
            return 整数字面C(值), "整数"
        if isinstance(值, float):
            return repr(值), "小数"
        if isinstance(值, str):
            return C串(值), "文本"
        raise 后端不支持("C 后端不认识这个字面量")

    def _式_文本(self, e):
        段们 = []
        for 片 in e.片段:
            if 片[0] == "字面":
                段们.append(C串(片[1]))
            else:
                代码, 型 = self.式(片[1])
                段们.append(self.格式词(代码, 型,
                                        片[2] if len(片) > 2 else None))
        if not 段们:
            return '""', "文本"
        if len(段们) == 1:
            return 段们[0], "文本"
        出 = 段们[0]
        for 段 in 段们[1:]:
            出 = f"zy_拼({出}, {段})"
        return 出, "文本"

    def 格式词(self, 代码, 型, 格式):
        if not 格式:
            return self.到文(代码, 型)
        小 = 格式.replace(" ", "")
        if 小 in ("整数", "无小数"):
            if 型 == "小数":
                代码 = f"((int64_t)({代码}))"
                型 = "整数"
            return self.到文(代码, 型)
        if 小 in ("两位小数", "两位") or 小 == ".2f":
            return f"zy_定点((double)({self.到数(代码, 型)}), 2)"
        if 小 in ("三位小数", "三位") or 小 == ".3f":
            return f"zy_定点((double)({self.到数(代码, 型)}), 3)"
        if 小 in ("四位小数", "四位") or 小 == ".4f":
            return f"zy_定点((double)({self.到数(代码, 型)}), 4)"
        if 小 == "千分位":
            if 型 == "小数":
                return f"zy_千分小({代码})"
            return f"zy_千分整((int64_t)({self.到数(代码, 型)}))"
        if 小 in ("百分比", "百分之"):
            return f"zy_百分比((double)({self.到数(代码, 型)}))"
        宽 = "".join(ch for ch in 小 if ch.isdigit())
        文本 = self.到文(代码, 型)
        if 小.startswith("右对齐") or 小.startswith("右"):
            return 'zy_文补(' + 文本 + ', ' + (宽 or "0") + ', " ", 1)'
        if 小.startswith("左对齐") or 小.startswith("左"):
            return 'zy_文补(' + 文本 + ', ' + (宽 or "0") + ', " ", 0)'
        raise 后端不支持(f"C 后端还不支持格式词「{格式}」")

    def 到数(self, 代码, 型):
        if 型 in ("整数", "小数"):
            return 代码
        if 型 == "任意":
            return f"zy_小值({代码})"
        raise 后端不支持(f"C 后端不会把「{型}」当数字格式化")

    def _式_标识符(self, e):
        # 顶层函数名当值用（`迭代.映射(列, 加倍)`、`表【"键"】 = 加倍`）：
        # 只要这个名字没被局部变量遮住，就当「函数值」而不当变量。
        if (e.名 in self.函数 and e.名 not in self.变量
                and e.名 not in self.全局
                and e.名 not in getattr(self, "从导入", {})):
            return self.函数值(e.名), "任意"
        变 = self.找名(e.名)
        return 变[0], 变[1]

    def 函数值(self, 名):
        """把一个顶层函数包成 `zy_值`（kind = ZY_函数）。

        包装只做一件事：把 `zy_值` 参数转成函数真正要的 C 类型，再把返回值转回 `zy_值`。
        同一名字只包一次，之后复用。
        """
        表 = getattr(self, "_函数值表", None)
        if 表 is None:
            self._函数值表 = 表 = {}
        if 名 in 表:
            return f"zy_值函数({表[名]}, NULL)"
        C名, 返回, 参数表, _ = self.函数[名]
        if len(参数表) > 2:
            raise 后端不支持(
                f"`{名}` 有 {len(参数表)} 个参数，当函数值传只能接 0～2 个参数",
                "回调统一走 (甲, 乙) 两个入参：多出来的请先打包成列表或字典")
        包装 = f"zy_包_{C名}"
        表[名] = 包装
        出 = [f"static zy_值 {包装}(void *环, zy_值 甲, zy_值 乙) {{",
              "    (void)环; (void)乙;"]
        实参 = []
        for i, (参名, 参型, _缺) in enumerate(参数表):
            源 = "甲" if i == 0 else "乙"
            实参.append(self.取值到型(源, 参型))
        调用 = f"{C名}({', '.join(实参)})"
        if 返回 == "空":
            出.append(f"    {调用};")
            出.append("    return zy_值整(0);")
        else:
            出.append(f"    return {self.到值(调用, 返回)};")
        出.append("}")
        self.闭包码.extend(出)
        return f"zy_值函数({包装}, NULL)"

    def _式_一元(self, e):
        代码, 型 = self.式(e.操作数)
        if e.op in ("非", "!", "not"):
            if 型 == "任意":
                return f"(!zy_布值({代码}))", "布尔"
            return f"(!({代码}))", "布尔"
        if e.op in ("-", "－"):
            # 先把「负号 + 字面量」折成一个数再落地：C 里 `-9223372036854775808` 会被读成
            # 「对 9223372036854775808 取负」，而那一步在 C 里已经溢出了
            子 = e.操作数
            if getattr(子, "种类", None) == "常量" and type(getattr(子, "值", None)) is int:
                return 整数字面C(-子.值), "整数"
            if 型 == "小数":
                return f"(-({代码}))", "小数"
            if 型 == "任意":
                return f"zy_值负({代码})", "任意"
            return f"zy_整反({代码})", "整数"
        if e.op == "~":
            if 型 == "整数":
                return f"(~({代码}))", "整数"
            if 型 == "任意":
                return f"zy_整值(~zy_整值({代码}))", "整数"
            raise 后端不支持(f"`~` 只接受整数，这里是「{型}」")
        raise 后端不支持(f"C 后端还不支持一元 `{e.op}`")

    def _式_二元(self, e):
        if e.op in ("是", "不是") and e.右.种类 == "标识符" \
                and e.右.名 in self.枚举:
            左型 = self.式型(e.左)
            对 = "1" if 左型 == e.右.名 else "0"
            return ("(!" + 对 + ")") if e.op == "不是" else ("(" + 对 + ")"), "布尔"
        左, 左型 = self.式(e.左)
        右, 右型 = self.式(e.右)
        return self.二元式(e.op, 左, 左型, 右, 右型)

    具体数集 = {"整数", "整数32", "整数64", "无符号32", "无符号64",
               "小数", "小数32", "小数64"}

    def 是具体数(self, 型):
        return 型 in self.具体数集 or self.值域(型) is not None

    def 数宽(self, 型):
        码 = self.C型(型) or "int64_t"
        return {"int8_t": 8, "uint8_t": 8, "int16_t": 16, "uint16_t": 16,
                "int32_t": 32, "uint32_t": 32, "int64_t": 64, "uint64_t": 64,
                "float": 32, "double": 64}.get(码, 64)

    def 并数型(self, 左型, 右型):
        """两个具体数值型算完该是什么型——取更宽的那一边。"""
        if 左型.startswith("小数") or 右型.startswith("小数"):
            return "小数"
        return 左型 if self.数宽(左型) >= self.数宽(右型) else 右型

    def 二元式(self, 算, 左, 左型, 右, 右型):
        # 构建工程 + 两边都是写死的数值型：直接出 C 算术，不经过「值」装箱。
        # 这是 2× C 目标的关键一步——原来的 zy_整加/zy_值比 每次迭代要多
        # 五六次函数调用，全套循环下来就是 3 倍差距的来头。
        if (getattr(getattr(self, "树", None), "构建工程", False)
                and self.是具体数(左型) and self.是具体数(右型)):
            归 = self.并数型(左型, 右型)
            if 算 in ("==", "=", "等于"):
                return f"(({左}) == ({右}))", "布尔"
            if 算 in ("!=", "≠", "不等于"):
                return f"(({左}) != ({右}))", "布尔"
            for 号们, 符 in ((("<", "小于"), "<"), ((">", "大于"), ">"),
                            (("<=", "≤", "小于等于"), "<="),
                            ((">=", "≥", "大于等于"), ">=")):
                if 算 in 号们:
                    return f"(({左}) {符} ({右}))", "布尔"
            # 标了 `偶` / `奇` 的变量碰常量 2，直接走移位与位与：
            # 省掉一次整除法（x86 上 idiv 要 20~40 个周期），%2 干脆变 0。
            裸左 = 左.strip().strip("()")
            裸右 = 右.strip().strip("()")
            if not 归.startswith("小数"):
                if 算 in ("*", "×", "乘"):
                    if 裸右 in ("2", "2LL", "2L") and 裸左 in self.偶码 | self.奇码:
                        return f"(({self.C型(归)})(({左}) << 1))", 归
                if 算 in ("//", "整除") and 裸右 in ("2", "2LL", "2L") \
                        and 裸左 in self.偶码 | self.奇码:
                    return f"(({左}) >> 1)", 归
                if 算 in ("%", "％", "取余") and 裸右 in ("2", "2LL", "2L"):
                    if 裸左 in self.偶码:
                        return "0", 归
                    if 裸左 in self.奇码:
                        return f"(({左}) & 1)", 归
            for 号们, 符 in ((("+", "＋", "加"), "+"), (("-", "－", "减"), "-"),
                            (("*", "×", "乘"), "*")):
                if 算 in 号们:
                    return f"(({self.C型(归)})(({左}) {符} ({右})))", 归
            for 号们, 符 in ((("&",), "&"), (("|",), "|"),
                            (("^",), "^"), (("<<",), "<<"), ((">>",), ">>")):
                if 算 in 号们 and not 归.startswith("小数"):
                    return f"(({self.C型(归)})(({左}) {符} ({右})))", 归
            # 整除 / 取模：无符号（标了 非负 / 正 / 值域(下界>=0) 就会变无符号）
            # 时 C 的 / % 与幼雅语义逐位一致，直接出运算符；
            # 有符号仍然要走「商 + 余数修正」，但运行时那版已经是纯整数实现了。
            if 算 in ("//", "整除", "%", "％", "取余") and not 归.startswith("小数"):
                符 = "/" if 算 in ("//", "整除") else "%"
                if 裸右 in self.非零码:
                    # 标了 `非零`：省掉每个循环都判一次的 b == 0 分支
                    return (f"{'zy_整qu' if 符 == '/' else 'zy_模qu'}({左}, {右})"), 归
                C归 = self.C型(归)
                if C归.startswith("uint") or C归.startswith("u_int"):
                    return f"(({C归})(({左}) {符} ({右})))", 归
                return (f"{'zy_整除' if 符 == '/' else 'zy_取模'}({左}, {右})"), 归
        if 算 in ("与", "且", "并且", "and", "或", "或者", "or"):
            左布 = f"zy_布值({左})" if 左型 == "任意" else 左
            右布 = f"zy_布值({右})" if 右型 == "任意" else 右
            符 = "&&" if 算 in ("与", "且", "并且", "and") else "||"
            return f"(({左布}) {符} ({右布}))", "布尔"
        if 算 in ("&", "|"):
            都是整 = 左型 == "整数" and 右型 == "整数"
            if 都是整:
                return f"(({左}) {算} ({右}))", "整数"
            if 左型 == "布尔" and 右型 == "布尔":
                符 = "&&" if 算 == "&" else "||"
                return f"(({左}) {符} ({右}))", "布尔"
            if 左型 == "任意" or 右型 == "任意":
                return (f'zy_值算({self.到值(左, 左型)}, '
                        f'{self.到值(右, 右型)}, "{算}")'), "任意"
            raise 后端不支持(
                f"`{算}` 只能用在整数（位运算）或布尔（逻辑）之间，"
                f"这里是「{左型}」和「{右型}」")
        if 算 in ("^", "<<", ">>"):
            if 左型 == "整数" and 右型 == "整数":
                # `<<` / `>>` 走运行时检查：C 的移位在次数越界、进符号位时是未定义行为，
                # 实测 gcc 会把 `1 << 63` 给成 0——安静地给错值比报错严重得多。
                函数 = {"<<": "zy_左移", ">>": "zy_右移"}.get(算)
                if 函数:
                    return f"{函数}(({左}), ({右}))", "整数"
                return f"(({左}) {算} ({右}))", "整数"
            if 左型 == "任意" or 右型 == "任意":
                return (f'zy_值算({self.到值(左, 左型)}, '
                        f'{self.到值(右, 右型)}, "{算}")'), "任意"
            raise 后端不支持(
                f"`{算}` 只吃整数，这里是「{左型}」和「{右型}」")

        左值 = self.到值(左, 左型)
        右值 = self.到值(右, 右型)

        if 算 in ("==", "=", "等于"):
            return f"({self.等值(左, 左型, 右, 右型)})", "布尔"
        if 算 in ("!=", "≠", "不等于"):
            return f"(!{self.等值(左, 左型, 右, 右型)})", "布尔"
        直比 = 左型 == 右型 and 左型 in ("整数", "小数")
        for 号们, 符, 值符 in ((("<", "小于"), "<", "< 0"),
                              ((">", "大于"), ">", "> 0"),
                              (("<=", "≤", "小于等于"), "<=", "<= 0"),
                              ((">=", "≥", "大于等于"), ">=", ">= 0")):
            if 算 in 号们:
                if 直比:
                    return f"(({左}) {符} ({右}))", "布尔"
                return f"(zy_值比({左值}, {右值}) {值符})", "布尔"

        算码 = {"+": "+", "＋": "+", "加": "+",
                "-": "-", "－": "-", "减": "-",
                "*": "*", "×": "*", "乘": "*",
                "/": "/", "÷": "/", "除": "/",
                "//": "//", "整除": "//",
                "%": "%", "％": "%", "取余": "%",
                "**": "**", "幂": "**"}.get(算)
        if 算码 and (左型 == "任意" or 右型 == "任意"):
            # 算术里有一边是「任意」：交给运行库按实际种类分派
            return f'zy_值算({左值}, {右值}, "{算码}")', "任意"
        if 算 in ("+", "＋", "加"):
            if 左型 == "文本" or 右型 == "文本":
                return f"zy_拼({self.到文(左, 左型)}, {self.到文(右, 右型)})", "文本"
            if 左型.startswith("列表") or 右型.startswith("列表"):
                return f"zy_列表连({左}, {右})", "列表"
            if 左型 == "小数" or 右型 == "小数":
                return f"((double)({左}) + (double)({右}))", "小数"
            return f"zy_整加({左}, {右})", "整数"
        if 算 in ("-", "－", "减"):
            if 左型 == "小数" or 右型 == "小数":
                return f"((double)({左}) - (double)({右}))", "小数"
            return f"zy_整减({左}, {右})", "整数"
        if 算 in ("*", "×", "乘"):
            if 左型 == "文本" and 右型 == "整数":
                return f"zy_文复({左}, {右})", "文本"
            if 左型 == "小数" or 右型 == "小数":
                return f"((double)({左}) * (double)({右}))", "小数"
            return f"zy_整乘({左}, {右})", "整数"
        if 算 in ("/", "÷", "除"):
            return f"zy_除((double)({左}), (double)({右}))", "小数"
        if 算 in ("//", "整除"):
            return f"zy_整除({左}, {右})", "整数"
        if 算 in ("%", "％", "取余"):
            return f"zy_取模({左}, {右})", "整数"
        if 算 in ("**", "幂"):
            return f"pow((double)({左}), (double)({右}))", "小数"
        raise 后端不支持(f"C 后端还不支持运算符 `{算}`")

    # ------------------------------------------------ 匿名函数 / 高阶

    def _记标识符(self, 节点, 排除, 收集):
        if isinstance(节点, (list, tuple)):
            for x in 节点:
                self._记标识符(x, 排除, 收集)
            return
        if not hasattr(节点, "种类"):
            return
        if 节点.种类 == "标识符":
            名 = 节点.名
            if 名 not in 排除 and 名 not in 收集 and (
                    名 in self.变量 or 名 in self.全局):
                收集.append(名)
            return
        for v in vars(节点).values():
            self._记标识符(v, 排除, 收集)

    def _不是函数值(self, 节点):
        if 节点.种类 == "标识符" and 节点.名 in self.函数:
            raise 后端不支持(
                f"`{节点.名}` 是 `定义` 出来的函数，不能当值传（不能直接写名字）"
                f"——要直接写 `函数(参数)：表达式`")
        raise 后端不支持(
            "这里要写 `函数(参数)：表达式`——C 后端只支持直接写出来的匿名函数")

    def 元型(self, 型):
        if not 型:
            return "任意"
        基 = 型.replace("（带载荷）", "")
        if 基.startswith("列表<") and 基.endswith(">"):
            内 = 基[3:-1]
            return 内 if "<" not in 内 else "任意"
        return "任意"

    def 闭包(self, 节点, 参型们):
        号 = self.闭包号
        self.闭包号 += 1
        参名们 = [参["名"] for 参 in 节点.参数]
        自由 = []
        self._记标识符(节点.体, set(参名们), 自由)
        环名 = f"zy_环{号}"
        出 = []
        for 名 in 自由:
            C名, 型 = self.变量.get(名) or self.全局.get(名)
            出.append(f"    {self.C型(型)} v_{名};   /* 捕获 {名} */")
        if 自由:
            出 = [f"typedef struct {{"] + 出 + [f"}} {环名};"]
        出.append(f"static zy_值 zy_闭{号}(void *zy_环p, zy_值 甲, zy_值 乙) {{")
        出.append("    (void)zy_环p; (void)乙;")
        if 自由:
            出.append(f"    {环名} *zy_我 = ({环名} *)zy_环p;")
            for 名 in 自由:
                C名, 型 = self.变量.get(名) or self.全局.get(名)
                出.append(f"    {self.C型(型)} {C名} = zy_我->v_{名};")
        旧变 = dict(self.变量)
        旧缩, 旧返 = self.缩进, self.返回型
        self.缩进 = 2
        self.变量 = dict(旧变)
        for i, 名 in enumerate(参名们):
            型 = 参型们[i] if i < len(参型们) else "任意"
            C变量 = self.新号()
            self.变量[名] = [C变量, 型]
            源 = "甲" if i == 0 else "乙"
            if 型 == "任意":
                出.append(f"    zy_值 {C变量} = {源};")
            else:
                出.append(f"    {self.C型(型)} {C变量} = {self.取值到型(源, 型)};")
        try:
            码, 回型 = self.式(节点.体)
            出.append(f"    return {self.到值(码, 回型)};")
        finally:
            self.变量 = 旧变
            self.缩进, self.返回型 = 旧缩, 旧返
        出.append("}")
        self.闭包码.extend(出)
        if not 自由:
            return f"zy_闭{号}", "NULL", 回型
        项 = [(self.变量.get(名) or self.全局.get(名))[0] for 名 in 自由]
        return f"zy_闭{号}", f"(&(zy_环{号}){{{', '.join(项)}}})", 回型

    def _高阶(self, 名, e):
        参 = e.参数

        def 列表元(节点):
            码, 型 = self.式(节点)
            return 码, 型, self.元型(型)

        if 名 in ("映射", "筛选"):
            if len(参) != 2:
                raise 后端不支持(f"`{名}` 要两个参数：列表、函数")
            列码, _, 元 = 列表元(参[0])
            if 参[1].种类 != "匿名函数":
                self._不是函数值(参[1])
            函, 环, 回 = self.闭包(参[1], [元])
            C名 = "zy_映射" if 名 == "映射" else "zy_筛选"
            return f"{C名}({列码}, {函}, {环})", f"列表<{回}>"
        if 名 == "归约":
            if len(参) not in (2, 3):
                raise 后端不支持("`归约` 要两个或三个参数：列表、函数、初值")
            列码, _, 元 = 列表元(参[0])
            if 参[1].种类 != "匿名函数":
                self._不是函数值(参[1])
            if len(参) == 3:
                初码, 累型 = self.式(参[2])
                初码 = self.到值(初码, 累型)
                有初 = 1
            else:
                初码, 累型 = "((zy_值){0})", 元
                有初 = 0
            函, 环, 回 = self.闭包(参[1], [累型, 元])
            return (self.取值到型(
                f"zy_归约({列码}, {函}, {初码}, {有初}, {环})", 回), 回)
        if not 参:
            raise 后端不支持("`排序` 至少要一个列表")
        列码, 列型, 元 = 列表元(参[0])
        if self.是整列(列型) and len(参) == 1:
            return f"zy_整列后排({列码}, 0)", "整列"
        if self.是整列(列型) and len(参) == 2 and 参[1].种类 != "匿名函数":
            倒码, 倒型 = self.式(参[1])
            if 倒型 != "布尔":
                raise 后端不支持("`排序` 的第二个参数要布尔（真 升序 / 假 保持升序）")
            return f"zy_整列后排({列码}, ({倒码}))", "整列"
        余 = list(参[1:])
        倒 = "0"
        if 余 and 余[0].种类 != "匿名函数":
            倒码, 倒型 = self.式(余[0])
            if 倒型 != "布尔":
                raise 后端不支持("`排序` 的第二个参数要布尔（真 升序 / 假 保持升序）")
            倒 = f"({倒码})"
            余 = 余[1:]
        if 余:
            if 余[0].种类 != "匿名函数":
                self._不是函数值(余[0])
            函, 环, _ = self.闭包(余[0], [元])
            return f"zy_排序键副({列码}, {倒}, {函}, {环})", 列型
        return f"zy_排序副({列码}, {倒})", 列型

    def 等值(self, 左, 左型, 右, 右型):
        for 型 in (左型, 右型):
            if 型 and "（带载荷）" in 型:
                raise 后端不支持(
                    f"枚举 `{型.replace('（带载荷）', '')}` 的载荷成员不能直接比较"
                    f"——先 `匹配` 取出载荷")
        if (左型 in self.枚举) or (右型 in self.枚举):
            return f"(({左}).标签 == ({右}).标签)"
        if 左型.startswith("列表") and 右型.startswith("列表"):
            return f"zy_列表等({左}, {右})"
        if 左型.startswith("字典") and 右型.startswith("字典"):
            return f"zy_字典等({左}, {右})"
        if 左型.startswith("元组") and 右型.startswith("元组"):
            return f"zy_元组等({左}, {右})"
        if 左型 == 右型 and 左型 in ("整数", "小数", "布尔"):
            # 同型标量直接比：走 zy_同值 要把两边装成 64 字节的 zy_值，白花时间
            return f"({左} == {右})"
        return f"zy_同值({self.到值(左, 左型)}, {self.到值(右, 右型)})"

    def _式_条件表达式(self, e):
        条, _ = self.式(e.条件)
        甲, 甲型 = self.式(e.真)
        乙, _ = self.式(e.假)
        return f"(({条}) ? ({甲}) : ({乙}))", 甲型

    def _式_列表(self, e):
        项 = []
        for 元素 in e.元素:
            代码, 型 = self.式(元素)
            项.append(self.到值(代码, 型))
        型 = self.式型(e)
        return (f"zy_列表造((int64_t){len(项)}, (zy_值[]){{{', '.join(项)}}})"), 型

    def _式_元组(self, e):
        项 = []
        for 元素 in e.元素:
            代码, 型 = self.式(元素)
            项.append(self.到值(代码, 型))
        return (f"zy_元组造((int64_t){len(项)}, (zy_值[]){{{', '.join(项)}}})"), "元组"

    def _式_字典(self, e):
        键们 = []
        值们 = []
        for 键, 值 in e.对:
            键码, 键型 = self.式(键)
            值码, 值型 = self.式(值)
            键们.append(self.到值(键码, 键型))
            值们.append(self.到值(值码, 值型))
        return (f"zy_字典造((int64_t){len(键们)}, (zy_值[]){{{', '.join(键们)}}}, "
                f"(zy_值[]){{{', '.join(值们)}}})"), "字典"

    def _式_取索引(self, e):
        对象, 对象型 = self.式(e.对象)
        索码, 索型 = self.式(e.索引)
        # 位下标一律先落成 int64：下标来自 `任意`（比如列表里取出来的计数）时
        # 直接把 zy_值 塞给 zy_列表取 会编译不过。
        # 字典的键不是位下标，原样保留（`部["协议"]` 的键是文本）。
        if 对象型.startswith("字典") or 对象型 in ("", "任意", None):
            索引 = 索码
        else:
            索引 = self.到型(索码, 索型, "整数")
        if 对象型.startswith("池<") or 对象型.startswith("池〈"):
            信息 = self._收池(对象型)
            return f"({对象}).存[{索引}]", 信息["元素"]
        if 对象型.startswith("数组<"):
            元素, _长 = self.拆数组(对象型)
            return f"({对象})[{索引}]", 元素
        if self.是整列(对象型):
            return f"zy_整列取({对象}, {索引})", "整数"
        if 对象型.startswith("列表"):
            元素 = 元素型(对象型)
            取 = f"zy_列表取({对象}, {索引})"
            return self.取值到型(取, 元素), 元素
        if 对象型 == "文本":
            return f"zy_文取({对象}, {索引})", "文本"
        if 对象型.startswith("字典"):
            内 = (对象型[3:-1] if 对象型.startswith("字典<")
                  else "任意，任意").replace(",", "，")
            值型 = 顶层切(内)[-1]
            取 = f"zy_字典取({对象}, {self.到值(索码, 索型)})"
            return self.取值到型(取, 值型), 值型
        if 对象型.startswith("元组"):
            取 = f"zy_元组取({对象}, {索引})"
            内 = 对象型[3:-1] if 对象型.startswith("元组<") else ""
            元 = 顶层切(内) if 内 else []
            if 元 and e.索引.种类 == "常量" and isinstance(e.索引.值, int):
                位 = e.索引.值
                if -len(元) <= 位 < len(元):
                    return self.取值到型(取, 元[位]), 元[位]
            return 取, "任意"
        if 对象型 in ("", "任意", None):
            # 不知道类型（JSON 解析结果、内嵌语言回传）就交给运行时按实际类型取
            return (f"zy_值索引({self.到值(对象, 对象型)}, "
                    f"{self.到值(索码, 索型)})"), "任意"
        raise 后端不支持(f"C 后端不会对「{对象型}」取索引")

    def _式_切片(self, e):
        对象, 对象型 = self.式(e.对象)
        起 = self.式(e.起)[0] if e.起 is not None else "0"
        止 = self.式(e.止)[0] if e.止 is not None else "0"
        有起 = "1" if e.起 is not None else "0"
        有止 = "1" if e.止 is not None else "0"
        步 = self.式(e.步)[0] if getattr(e, "步", None) is not None else "1"
        if 对象型 == "文本":
            return (f"zy_文切({对象}, {有起}, {起}, {有止}, {止}, {步})"), "文本"
        if 对象型.startswith("列表"):
            return (f"zy_列表切({对象}, {有起}, {起}, {有止}, {止}, {步})"), 对象型
        raise 后端不支持(f"C 后端不会切「{对象型}」")

    def _式_取成员(self, e):
        if e.对象.种类 == "标识符" and e.对象.名 in self.枚举:
            枚 = self.枚举[e.对象.名]
            成员 = 枚["成员"].get(e.名)
            if 成员 is None:
                raise 后端不支持(f"枚举 `{e.对象.名}` 里没有 `{e.名}`")
            型 = e.对象.名 + ("（带载荷）" if 成员[1] else "")
            return self.枚举值(e.对象.名, e.名), 型
        if e.对象.种类 == "标识符" and e.对象.名 in self.模块:
            if e.对象.名 in 标准模块名:
                return self.模块成员(e.对象.名, e.名, [], None)
            if e.名 in self.函数:
                return self.函数[e.名][1]
            return "任意"
        对象, 对象型 = self.式(e.对象)
        if 对象型 == "错误":
            表 = {"描述": "描述", "消息": "描述", "类型名": "类型名",
                  "类型": "类型名", "位置": "位置", "原因": "原因"}
            if e.名 not in 表:
                raise 后端不支持(f"错误对象里没有 `{e.名}`")
            域 = 表[e.名]
            if 域 == "原因":
                return f"(({对象})->原因)", "错误"
            # 拷一份：`错误返回 e` 的错对象是 `试错` 里的局部拷贝，
            # 把它塞进字典/列表后函数一返回就悬空了（`结["错误"]` 读出空串）。
            return f"zy_文持(({对象})->{域})", "文本"
        if 对象型.startswith("池<") or 对象型.startswith("池〈"):
            信息 = self._收池(对象型)
            if e.名 == "用量":
                return f"{信息['名']}_用量(&{对象})", "整数"
            if e.名 == "容量":
                return f"((int64_t){信息['容量']})", "整数"
            raise 后端不支持(
                f"池没有 `{e.名}` 这个成员",
                "能用的是 取() / 回收(i) / 清空() / 用量 / 容量，元素用 `池[i]` 访问")
        if 对象型.startswith("实例:"):
            类 = self.类[对象型[3:]]
            if 类.get("是结构"):
                if e.名 not in 类["字段"]:
                    raise 后端不支持(
                        f"结构 `{类['名']}` 里没有字段 `{e.名}`",
                        "可用字段：" + "、".join(类["字段"]))
                return f"(({对象}).f{类['序'][e.名]})", 类["字段"][e.名]
            if e.名 in 类["字段"]:
                return f"(({对象})->f{类['序'][e.名]})", 类["字段"][e.名]
            if e.名 in 类["属性"]:
                信息 = 类["属性"][e.名]
                if 信息["取"] is None:
                    raise 后端不支持(f"属性 `{e.名}` 没有 `取：`，读不出来")
                i = 信息["编号"]
                return (f"zyc_{i}_p_{e.名}((zyc_{i} *)({对象}))", 信息["类型"])
        if 对象型.startswith("协议:"):
            协 = self.协议[对象型[3:]]
            if e.名 not in 协["方法"]:
                raise 后端不支持(f"协议 `{对象型[3:]}` 里没有成员 `{e.名}`")
            raise 后端不支持(
                f"协议成员 `{e.名}` 要加括号调用：`{e.名}（…）`",
                "协议只描述「能做什么」，不是字段，读不出来")
        if 对象型 == "任意":
            # `任意` 上取 `.名`：运行期按键取（字典）——库里 `记[1].原文` 这种写法靠它
            return (f'zy_任取键({对象}, "{e.名}")', "任意")

        raise 后端不支持(f"C 后端还不支持成员 `{e.名}`")

    def _补实参(self, 参数表, e):
        """C 里没有默认参数：调用少写了，就把默认值补进去。
        这是为了让「幼雅里写得舒服」和「原生跑得快」不打架。"""
        实参 = []
        for i, 参 in enumerate(e.参数):
            代码, 型 = self.式(参)
            要 = 参数表[i][1] if i < len(参数表) else None
            实参.append(self.到型(代码, 型, 要) if 要 else 代码)
        for i in range(len(e.参数), len(参数表)):
            缺 = 参数表[i][2] if len(参数表[i]) > 2 else None
            if 缺 is None:
                raise 后端不支持(
                    f"这个函数要 {len(参数表)} 个参数，只给了 {len(e.参数)} 个")
            代码, 型 = self.式(缺)
            要 = 参数表[i][1]
            实参.append(self.到型(代码, 型, 要) if 要 else 代码)
        return 实参

    def _式_调用(self, e):
        目标 = e.目标
        if 目标.种类 == "取索引":
            # `表["倍"](9)`：字典/列表里取出来的函数值直接调
            对, 对型 = self.式(目标)
            if 对型 == "任意":
                参码 = [self.到值(*self.式(参)) for 参 in e.参数]
                if len(参码) > 2:
                    raise 后端不支持(
                        f"取出来的函数值最多接两个参数，这里有 {len(参码)} 个")
                表 = "(zy_值[]){" + ", ".join(参码) + "}" if 参码 else "NULL"
                return f"zy_调值({对}, {len(参码)}, {表})", "任意"
        if 目标.种类 == "标识符":
            名 = 目标.名
            if 名 in ("映射", "筛选", "归约", "排序"):
                高 = self._高阶(名, e)
                if 高 is not None:
                    return 高
            if 名 in self.类:
                return self._造对象(e, self.类[名])
            当前 = getattr(self, "当前类", None)
            if 当前 is not None and 名 in 当前["方法"] and 名 != "构造":
                # 方法名和模块级函数同名（库里 `定义 写出()` 里调模块的 `写出(自身)`）：
                # 实参个数对得上模块函数、对不上方法，就走模块函数，否则优先方法。
                方法参 = len(当前["方法"][名][1])
                实参数 = len(e.参数)
                if (实参数 != 方法参 and 名 in self.函数
                        and 实参数 == len(self.函数[名][2] or ())):
                    pass                      # 落到下面的模块级函数分支
                else:
                    return self._自身调用(名, e, 当前)
            if 名 in self.从导入:
                实参 = []
                for 参 in e.参数:
                    实参.append(self.式(参))
                return self.模块成员(self.从导入[名], 名, 实参, e)
            if 名 in self.外部函数:
                C名, 返回, 参数表 = self.外部函数[名]
                实参 = self._补实参(参数表, e)
                return f"{C名}({', '.join(实参)})", 返回
            # 局部/全局的 `任意` 值当函数调（库里 `迭函(迭项)`、`缓算(缓键)`）
            变 = self.变量.get(名) or self.全局.get(名)
            if 变 is not None and 变[1] == "任意":
                参码 = [self.到值(*self.式(参)) for 参 in e.参数]
                if len(参码) > 2:
                    raise 后端不支持(
                        f"`{名}` 当函数调最多接两个参数，这里有 {len(参码)} 个")
                表 = "(zy_值[]){" + ", ".join(参码) + "}" if 参码 else "NULL"
                return f"zy_调值({变[0]}, {len(参码)}, {表})", "任意"
            if 名 in self.函数:
                C名, 返回, 参数表, _ = self.函数[名]
                实参 = self._补实参(参数表, e)
                return f"{C名}({', '.join(实参)})", 返回
            return 内置调用(名, e, self)
        if 目标.种类 == "取成员":
            # `导入 文件 作为 硬盘` 之后写 `硬盘.读取行列表(…)`：模块被摊平了，
            # 成员就是本文件里的函数，直接按名字调，不走模块前缀。
            if (目标.对象.种类 == "标识符"
                    and (目标.对象.名 in self.模块别名
                         or (目标.对象.名 in self.模块
                             and 目标.对象.名 in 标准模块名))):
                真名 = (self.模块别名.get(目标.对象.名)
                        or 目标.对象.名)
                if 真名 not in 标准模块名:
                    raise 后端不支持(f"不认识模块 `{真名}`")
                参 = [self.式(a) for a in e.参数]
                return self.模块成员(真名, 目标.名, 参, e)
            if (目标.对象.种类 == "标识符"
                    and 目标.对象.名 not in self.类
                    and 目标.对象.名 not in self.协议
                    and 目标.对象.名 not in self.变量
                    and 目标.对象.名 not in self.全局
                    and 目标.对象.名 not in self.枚举
                    and 目标.名 in self.函数):
                C名, 返回, 参数表, _ = self.函数[目标.名]
                return (f"{C名}({', '.join(self._补实参(参数表, e))})", 返回)
            if 目标.对象.种类 == "标识符" and 目标.对象.名 in self.枚举:
                枚 = self.枚举[目标.对象.名]
                成员 = 枚["成员"].get(目标.名)
                if 成员 is None:
                    raise 后端不支持(
                        f"枚举 `{目标.对象.名}` 里没有 `{目标.名}`")
                if not 成员[1]:
                    raise 后端不支持(
                        f"枚举 `{目标.对象.名}.{目标.名}` 不带载荷，不用加括号调用")
                if len(e.参数) > 1:
                    raise 后端不支持(
                        f"枚举 `{目标.对象.名}.{目标.名}` 只支持一个载荷")
                码, 型 = self.式(e.参数[0])
                载荷型 = 成员[2][0][1] if 成员[2] else None
                值 = self.到型(码, 型, 载荷型) if 载荷型 else 码
                return (self.枚举值(目标.对象.名, 目标.名,
                                    self.到值(值, 载荷型 or 型)),
                        f"{目标.对象.名}（带载荷）")
            if 目标.名 == "构造" and 目标.对象.种类 in ("标识符", "取成员"):
                # `自测.自测器(...)`：语法把类名摊成 `自测器.构造(…)`，
                # 对象是 `自测.自测器` 这种取成员，取末尾的类名即可。
                类名 = 目标.对象.名
                if 类名 in self.类:
                    return self._造对象(e, self.类[类名])
                if 类名 == "父类":
                    当前 = getattr(self, "当前类", None)
                    父名 = 当前["父类"] if 当前 else None
                    if not 父名 or 父名 not in self.类:
                        raise 后端不支持("`父类.构造` 只能在有父类的类里用")
                    return self._父构造(e, self.类[父名])
                raise 后端不支持(
                    f"`{类名}` 不是本文件里的类，C 后端暂时不支持跨文件造对象")
            if 目标.对象.种类 == "标识符" and 目标.对象.名 in self.模块:
                实参 = []
                for 参 in e.参数:
                    实参.append(self.式(参))
                return self.模块成员(目标.对象.名, 目标.名, 实参, e)
            对象, 对象型 = self.式(目标.对象)
            if 对象型.startswith("池<") or 对象型.startswith("池〈"):
                信息 = self._收池(对象型)
                名 = 信息["名"]
                if 目标.名 == "取":
                    return f"{名}_取(&{对象})", "整数"
                if 目标.名 == "回收":
                    码, _ = self.式(e.参数[0])
                    return f"(void){名}_回收(&{对象}, (int32_t)({码}))", "空"
                if 目标.名 == "清空":
                    return f"(void){名}_清空(&{对象})", "空"
                raise 后端不支持(
                    f"池没有 `{目标.名}` 这个方法",
                    "能用的是 取() / 回收(i) / 清空() / 用量 / 容量")
            if 对象型.startswith("协议:"):
                协名 = 对象型[3:]
                方法 = self.协议[协名]["方法"].get(目标.名)
                if 方法 is None:
                    raise 后端不支持(f"协议 `{协名}` 里没有 `{目标.名}`")
                返回, 参数表 = 方法
                实参 = self._补实参(参数表, e)
                参型 = ", ".join(self.C型(参[1]) for 参 in 参数表)
                返回C = self.C型(返回) if 返回 != "空" else "void"
                指针 = f"{返回C} (*)(void *{', ' if 参型 else ''}{参型})"
                码 = (f"(({指针})((zy_头 *)({对象}))->类型->方法"
                      f"[{self.方法槽[目标.名]}])"
                      f"((void *)({对象}){', ' if 实参 else ''}{', '.join(实参)})")
                return 码, 返回
            if 对象型.startswith("实例:"):
                类 = self.类[对象型[3:]]
                方法 = 类["方法"].get(目标.名)
                if 方法 is None:
                    # 字段里存着函数值（库里 优先队列 的自定义比较器）：
                    # 没有同名方法时，按「字段 → zy_调值」走间接调用
                    字段型 = 类["字段"].get(目标.名)
                    if 字段型 == "任意":
                        序 = 类["序"][目标.名]
                        参码 = [self.到值(*self.式(参)) for 参 in e.参数]
                        if len(参码) > 2:
                            raise 后端不支持(
                                f"`{目标.名}` 当函数调最多接两个参数，"
                                f"这里有 {len(参码)} 个")
                        表 = ("(zy_值[]){" + ", ".join(参码) + "}") if 参码 else "NULL"
                        return (f"zy_调值(((zyc_{类['编号']} *)({对象}))->f{序}, "
                                f"{len(参码)}, {表})", "任意")
                    raise 后端不支持(
                        f"类 `{对象型[3:]}` 没有方法 `{目标.名}`")
                返回, 参数表 = 方法[0], 方法[1]
                实参 = self._补实参(参数表, e)
                参型 = ", ".join(self.C型(参[1]) for 参 in 参数表)
                返回C = self.C型(返回) if 返回 != "空" else "void"
                指针 = f"{返回C} (*)(void *{', ' if 参型 else ''}{参型})"
                码 = (f"(({指针})((zy_头 *)({对象}))->类型->方法[{self.方法槽[目标.名]}])"
                      f"((void *)({对象}){', ' if 实参 else ''}{', '.join(实参)})")
                return 码, 返回
            if 对象型 == "任意" and 目标.名 in self.方法槽:
                # 值进过列表/字典 → 只剩 `任意`；按槽号问运行期真实类（桩.次数()）
                参码 = [self.到值(*self.式(参)) for 参 in e.参数]
                槽 = self.方法槽[目标.名]
                表 = ("(zy_值[]){" + ", ".join(参码) + "}") if 参码 else "NULL"
                调 = f"zy_任调实例({对象}, {槽}, {len(参码)}, {表})"
                # 各类同名方法返回型一致时，顺手按那个型收回来（`上级.全部()` 还是列表）
                回型 = None
                一致 = True
                for 类 in self.类.values():
                    法 = 类["方法"].get(目标.名)
                    if 法 is None:
                        continue
                    if 回型 is None:
                        回型 = 法[0]
                    elif 回型 != 法[0]:
                        一致 = False
                        break
                if 一致 and 回型 not in (None, "任意", "空") and not 回型.startswith("实例:"):
                    return self.取值到型(调, 回型), 回型
                return 调, "任意"
            名字 = 目标.名
            return 内置方法(名字, 对象, 对象型, e, self)
        raise 后端不支持("C 后端还不支持这种调用")

    # -------------------------------------------------- 枚举

    def _收枚举(self, n):
        枚 = {"编号": len(self.枚举), "名": n.名, "成员": {}}
        for i, 成员 in enumerate(n.成员):
            名 = 成员.名 if hasattr(成员, "名") else 成员[0]
            参数表 = []
            for 参名, 参型 in (getattr(成员, "字段", None) or []):
                参数表.append((参名, self.注解(参型) or "任意"))
            枚["成员"][名] = (i, bool(参数表), 参数表)
        self.枚举[n.名] = 枚

    def 枚举值(self, 枚举名, 成员名, 载荷="zy_值整(0)"):
        枚 = self.枚举[枚举名]
        序 = 枚["成员"][成员名][0]
        return (f"((zy_枚_{枚['编号']}){{{序}, "
                f"{C串(枚举名 + '.' + 成员名)}, {载荷}}})")

    def _句_枚举(self, s, 顶层=False):
        return []

    # -------------------------------------------------- 标准库成员

    def 游戏成员(self, 成员名, 参, e):
        """`游戏` 模块在 C 后端（0.12.19）。"""
        self.用游戏 = True
        self.用图像 = True          # 读图集 / 存帧 借用 `图像` 的编解码

        def 整(i):
            if i >= len(参):
                raise 后端不支持(f"`游戏.{成员名}` 少了第 {i + 1} 个参数")
            return self.到型(参[i][0], 参[i][1], "整数")

        def 有整(i, 默):
            if i >= len(参):
                return 默
            return self.到型(参[i][0], 参[i][1], "整数")

        def 文(i):
            if i >= len(参):
                raise 后端不支持(f"`游戏.{成员名}` 少了第 {i + 1} 个参数")
            return self.到文(参[i][0], 参[i][1])

        def 有文(i, 默):
            if i >= len(参):
                return 默
            return self.到文(参[i][0], 参[i][1])

        if 成员名 == "开场":
            if len(参) < 2:
                raise 后端不支持("`游戏.开场` 至少要宽和高")
            标题 = 有文(2, '"幼雅游戏"')
            return ("zy_游_开场(" + 整(0) + ", " + 整(1) + ", "
                    + 标题 + ", " + 有整(3, "0") + ")", "空")
        if 成员名 == "宽":
            return "(int64_t)(zy_游_宽)", "整数"
        if 成员名 == "高":
            return "(int64_t)(zy_游_高)", "整数"
        if 成员名 == "色":
            if len(参) < 3:
                raise 后端不支持("`游戏.色` 要红、绿、蓝三个 0~255 的数")
            return f"zy_游_色({整(0)}, {整(1)}, {整(2)})", "整数"
        if 成员名 == "清屏":
            return f"zy_游_清屏({有整(0, '0')})", "空"
        if 成员名 == "画点":
            return f"zy_游_点({整(0)}, {整(1)}, {整(2)})", "空"
        if 成员名 == "画矩形":
            return (f"zy_游_矩形({整(0)}, {整(1)}, {整(2)}, "
                    f"{整(3)}, {整(4)})", "空")
        if 成员名 == "画框":
            return (f"zy_游_框({整(0)}, {整(1)}, {整(2)}, "
                    f"{整(3)}, {整(4)})", "空")
        if 成员名 == "画圆":
            return f"zy_游_圆({整(0)}, {整(1)}, {整(2)}, {整(3)})", "空"
        if 成员名 == "画图":
            return f"zy_游_画图({参[0][0]}, {整(1)}, {整(2)})", "空"
        if 成员名 == "读图集":
            return (f"zy_游_读图集({文(0)}, {整(1)}, {整(2)})", "任意")
        if 成员名 == "画精灵":
            # 幼雅口径：画精灵(集，格号，x，y)
            return (f"zy_游_贴格({参[0][0]}, {整(1)}, {整(2)}, {整(3)})", "空")
        if 成员名 == "批开始":
            return "zy_游_批开始()", "空"
        if 成员名 == "批精灵":
            # 幼雅口径：批精灵(集，格号，x，y)
            return (f"zy_游_批精灵({参[0][0]}, {整(1)}, {整(2)}, {整(3)})", "空")
        if 成员名 == "批完毕":
            return "zy_游_批完毕()", "空"
        if 成员名 == "下一帧":
            return "zy_游_下一帧()", "布尔"
        if 成员名 == "间隔":
            return "zy_游_间隔()", "小数"
        if 成员名 == "帧号":
            return "(int64_t)(zy_游_帧)", "整数"
        if 成员名 == "等帧":
            return f"zy_游_等帧({整(0)})", "空"
        if 成员名 == "刷新":
            return "(void)0", "空"
        if 成员名 == "帧图":
            return "zy_游_帧图()", "任意"
        if 成员名 == "存帧":
            return f"zy_游_存帧({文(0)})", "空"
        if 成员名 == "关闭":
            return "zy_游_关闭()", "空"
        raise 后端不支持(
            f"`游戏` 里没有 `{成员名}`（可用：开场 宽 高 清屏 画点 画矩形 画框 "
            f"画圆 画图 读图集 画精灵 批开始 批精灵 批完毕 下一帧 间隔 帧号 "
            f"等帧 刷新 帧图 存帧 关闭）")

    def 图像成员(self, 成员名, 参, e):
        """`图像` 模块在 C 后端：返回 (代码, 型)。"""
        self.用图像 = True

        def 路(i=0):
            if i >= len(参):
                raise 后端不支持(f"`图像.{成员名}` 少了文件路径这个参数")
            return self.到文(参[i][0], 参[i][1])

        def 图(i=1):
            if i >= len(参):
                raise 后端不支持(f"`图像.{成员名}` 少了「图」这个参数")
            return 参[i][0]

        def 整(i, 默="0"):
            return self.到型(参[i][0], 参[i][1], "整数") if i < len(参) else 默

        if 成员名 == "新建":
            if len(参) < 2:
                raise 后端不支持("`图像.新建` 要宽和高两个参数")
            return (f"zy_图新建({整(0)}, {整(1)}, {整(2, '16777215')})", "任意")
        if 成员名 == "尺寸":
            return f"zy_图尺寸({路(0)})", "任意"
        if 成员名 == "读BMP":
            return f"zy_读BMP({路(0)})", "任意"
        if 成员名 == "读PNG":
            return f"zy_读PNG({路(0)})", "任意"
        if 成员名 == "读图":
            return f"zy_读图({路(0)})", "任意"
        if 成员名 == "写BMP":
            return f"zy_写BMP({路(0)}, {图()})", "空"
        if 成员名 == "写PNG":
            return f"zy_写PNG({路(0)}, {图()})", "空"
        if 成员名 == "写JPEG":
            return f"zy_写JPEG({路(0)}, {图()}, {整(2, '85')})", "空"
        if 成员名 == "存图":
            return f"zy_存图({路(0)}, {图()}, {整(2, '85')})", "空"
        if 成员名 == "取":
            if len(参) < 3:
                raise 后端不支持("`图像.取` 要（图，x，y）三个参数")
            return f"zy_图取({图(0)}, {整(1)}, {整(2)})", "整数"
        if 成员名 == "放":
            if len(参) < 4:
                raise 后端不支持("`图像.放` 要（图，x，y，颜色）四个参数")
            return f"zy_图放({图(0)}, {整(1)}, {整(2)}, {整(3)})", "空"
        if 成员名 == "灰度":
            return f"zy_图灰度({图(0)})", "任意"
        if 成员名 == "反色":
            return f"zy_图反色({图(0)})", "任意"
        if 成员名 == "放大":
            return f"zy_图放大({图(0)}, {整(1)})", "任意"
        raise 后端不支持(f"`图像` 里没有 `{成员名}`")

    def 内存成员(self, 成员名, 参, e):
        """`内存` 模块：真的 malloc / memmove，给底层开发用。

            块 = 内存.分配(64)      # 地址是整数，0 表示空
            内存.写8(块, 0, 42)
            显示 内存.读8(块, 0)    # 42
            内存.释放(块)
        """
        def 整(i=0, 默认="0"):
            return self.到型(参[i][0], 参[i][1], "整数") if i < len(参) else 默认

        if 成员名 in ("分配", "申请"):
            return f"zy_内存分配({整(0, '64')})", "整数"
        if 成员名 in ("释放", "免费"):
            return f"zy_内存释放({整(0)}), zy_值整(0)", "空"
        if 成员名 in ("读1", "读4", "读8"):
            尾 = 成员名[-1]
            return f"zy_内存读{尾}({整(0)}, {整(1)})", "整数"
        if 成员名 in ("写1", "写4", "写8"):
            尾 = 成员名[-1]
            return (f"zy_内存写{尾}({整(0)}, {整(1)}, {整(2)}), "
                    f"zy_值整(0)"), "空"
        if 成员名 in ("读双", "读小数"):
            return f"zy_内存读双({整(0)}, {整(1)})", "小数"
        if 成员名 in ("写双", "写小数"):
            return (f"zy_内存写双({整(0)}, {整(1)}, "
                    f"{self.到数(参[2][0], 参[2][1])}), zy_值整(0)"), "空"
        if 成员名 in ("复制", "拷贝"):
            return (f"zy_内存复制({整(0)}, {整(1)}, {整(2)}), zy_值整(0)"), "空"
        if 成员名 == "填":
            return (f"zy_内存填({整(0)}, {整(1)}, {整(2)}), zy_值整(0)"), "空"
        if 成员名 == "比较":
            return f"zy_内存比较({整(0)}, {整(1)}, {整(2)})", "整数"
        if 成员名 in ("地址差", "距离"):
            return f"(({整(1)}) - ({整(0)}))", "整数"
        raise 后端不支持(
            f"`内存.{成员名}` 原生版还没有。可用：分配 释放 读1 写1 读4 写4 "
            f"读8 写8 读双 写双 复制 填 比较 地址差")

    def 服务成员(self, 成员名, 参, e):
        """`服务` 模块在原生版的实现：内置一个 HTTP/1.1 服务端。

        用法固定成「模块函数 + 请求对象方法」，因为原生版没有函数值，
        路由用 `如果 / 再若 / 最后` 串起来，跟别的语言里写 handler 一个意思：

            服 = 服务.开服务(8080)
            循环：
                请 = 服务.等请求(服)
                如果 请.路径() == "/"：
                    请.回页面("<h1>你好</h1>")
                最后：
                    请.回(404, "text/plain", "没有")
        """
        def 整(i=0, 默认="0"):
            return self.到型(参[i][0], 参[i][1], "整数") if i < len(参) else 默认

        def 文(i=0, 默认='""'):
            return self.到文(参[i][0], 参[i][1]) if i < len(参) else 默认

        self.用网络 = True
        if 成员名 in ("开服务", "开服务器", "监听"):
            self.用网络 = True
            return f"zy_网开((int){整(0, '8080')})", "服务端"
        if 成员名 in ("等请求", "接受"):
            if not 参:
                raise 后端不支持("`服务.等请求` 要写上服务对象：服务.等请求(服)")
            return f"zy_网等({self.到型(参[0][0], 参[0][1], '服务端')})", "请求"
        if 成员名 == "解码":
            return f"zy_网解码({文(0)})", "文本"
        if 成员名 in ("本机地址", "地址"):
            return 'zy_网本机地址()', "文本"
        raise 后端不支持(
            f"`服务.{成员名}` 原生版还没有。原生版现在有：\n"
            f"  服务.开服务(端口) → 服务端\n"
            f"  服务.等请求(服)   → 请求\n"
            f"  服务.解码(文本)   → 文本\n"
            f"请求对象上可以写：路径 方法 查询 头 正文 体长 回 回文本 回页面 "
            f"回JSON 回文件 回静态文件 关闭")

    def 模块成员(self, 模块名, 成员名, 参, e):
        """标准库成员：返回 (代码, 型)。参 是 [(代码, 型)]。"""

        def 数(i=0, 默认="0.0"):
            return self.到数(参[i][0], 参[i][1]) if i < len(参) else 默认

        def 整(i=0, 默认="0"):
            return self.到型(参[i][0], 参[i][1], "整数") if i < len(参) else 默认

        def 文(i=0, 默认='""'):
            return self.到文(参[i][0], 参[i][1]) if i < len(参) else 默认

        if 模块名 == "图像":
            return self.图像成员(成员名, 参, e)

        if 模块名 == "游戏":
            return self.游戏成员(成员名, 参, e)

        if 模块名 == "服务":
            return self.服务成员(成员名, 参, e)

        if 模块名 == "内存":
            return self.内存成员(成员名, 参, e)

        if 模块名 == "并发":
            if 成员名 == "核数":
                return "zy_核数()", "整数"
            if 成员名 == "新建锁":
                self.用线程 = True
                return "zy_锁新()", "锁"
            if 成员名 in ("加锁", "解锁", "释放锁"):
                self.用线程 = True
                if 成员名 == "加锁":
                    调 = f"zy_锁加({参[0][0]})"
                elif 成员名 == "解锁":
                    调 = f"zy_锁解({参[0][0]})"
                else:
                    调 = f"zy_锁扔({参[0][0]})"
                return f"({调}, zy_值整(0))", "空"
            if 成员名 == "试锁":
                self.用线程 = True
                return f"zy_锁试({参[0][0]})", "布尔"
            raise 后端不支持(
                f"`并发.{成员名}` 只能用解释器跑——原生版只有 核数 / 新建锁 / "
                f"加锁 / 解锁 / 试锁 / 释放锁；真要并行请用 `并行 遍历`")
        if 模块名 in ("数据库", "声音", "智能"):
            谁 = {
                  "数据库": "SQLite 数据库",
                  "声音": "声音",
                  "智能": "联网调大模型"}[模块名]
            raise 后端不支持(
                f"`{模块名}` 模块（{谁}）现在只能用解释器跑（Ctrl+F5 / 幼雅 运行）\n"
                f"  原因：它要连操作系统现成的线程、套接字、数据库这些设施，"
                f"而原生版是纯 C 程序，还没把它们搬进来。\n"
                f"  程序其它部分照样能构建成 exe，把这一块换个写法就行。")

        if 模块名 == "数学":
            if 成员名 in ("圆周率", "pi"):
                return "3.14159265358979323846", "小数"
            if 成员名 in ("自然常数", "e"):
                return "2.71828182845904523536", "小数"
            if 成员名 == "绝对值":
                if 参 and 参[0][1] == "整数":
                    return f"llabs({整(0)})", "整数"
                return f"fabs({数(0)})", "小数"
            if 成员名 in ("向上取整", "ceil"):
                return f"(int64_t)ceil({数(0)})", "整数"
            if 成员名 in ("向下取整", "floor"):
                return f"(int64_t)floor({数(0)})", "整数"
            if 成员名 in ("四舍五入", "round"):
                return f"llround({数(0)})", "整数"
            if 成员名 in ("幂", "power"):
                return f"pow({数(0)}, {数(1)})", "小数"
            if 成员名 in ("平方根", "sqrt"):
                return f"sqrt({数(0)})", "小数"
            if 成员名 in ("立方根", "cbrt"):
                return f"cbrt({数(0)})", "小数"
            if 成员名 in ("对数", "log"):
                return f"log({数(0)})", "小数"
            if 成员名 in ("常用对数", "log10"):
                return f"log10({数(0)})", "小数"
            if 成员名 in ("指数", "exp"):
                return f"exp({数(0)})", "小数"
            if 成员名 in ("正弦", "sin"):
                return f"sin({数(0)})", "小数"
            if 成员名 in ("余弦", "cos"):
                return f"cos({数(0)})", "小数"
            if 成员名 in ("正切", "tan"):
                return f"tan({数(0)})", "小数"
            if 成员名 in ("取余", "fmod"):
                return f"fmod({数(0)}, {数(1, '1.0')})", "小数"
            raise 后端不支持(f"`数学` 里没有 `{成员名}`")

        if 模块名 == "时间":
            if 成员名 == "今天":
                return "zy_今天()", "文本"
            if 成员名 == "现在":
                return "zy_现在()", "文本"
            if 成员名 == "时间戳":
                return "zy_时间戳()", "小数"
            if 成员名 == "计时":
                return "zy_计时()", "小数"
            if 成员名 == "延时":
                return f"zy_延时({数(0)})", "空"
            if 成员名 in ("格式化", "时间格式化"):
                return f'zy_时间格式化({数(0)}, {文(1, chr(34) + "%Y-%m-%d %H:%M:%S" + chr(34))})', "文本"
            if 成员名 == "解析":
                return f"zy_时间解析({文(0)})", "小数"
            if 成员名 == "加减":
                return f"zy_时间加减({数(0)}, {数(1)})", "小数"
            if 成员名 == "差值":
                return f"zy_时间差值({数(0)}, {数(1)})", "小数"
            if 成员名 == "星期":
                return f"zy_时间星期({数(0)})", "文本"
            raise 后端不支持(f"`时间` 里没有 `{成员名}`")

        if 模块名 == "随机":
            if 成员名 == "随机整数":
                return f"zy_随机整数({整(0)}, {整(1, '100')})", "整数"
            if 成员名 == "随机小数":
                return f"zy_随机小数({数(0, '0.0')}, {数(1, '1.0')})", "小数"
            if 成员名 in ("选择", "随机"):
                return f"zy_随机选择({参[0][0]})", "任意"
            if 成员名 == "打乱":
                return f"zy_随机打乱({参[0][0]})", "空"
            raise 后端不支持(f"`随机` 里没有 `{成员名}`")

        if 模块名 == "文件":
            if 成员名 in ("写入文件", "写入"):
                return f"zy_写文件({文(0)}, {文(1)})", "空"
            if 成员名 in ("追加文件", "追加"):
                return f"zy_追加文件({文(0)}, {文(1)})", "空"
            if 成员名 == "读取字节":
                return f"zy_读取字节({文(0)})", "列表<整数>"
            if 成员名 == "写入字节":
                if len(参) < 2:
                    raise 后端不支持("`写入字节` 要两个参数：路径、字节")
                return f"zy_写入字节({文(0)}, {参[1][0]})", "空"
            if 成员名 in ("读取文件", "读文件", "读取"):
                return f"zy_读文件({文(0)})", "文本"
            if 成员名 in ("读取行列表", "行列表"):
                return f"zy_读行列表({文(0)})", "列表<文本>"
            if 成员名 in ("存在", "文件在"):
                return f"zy_文件在({文(0)})", "布尔"
            if 成员名 in ("删除", "删除文件"):
                return f"zy_删文件({文(0)})", "空"
            if 成员名 in ("重命名", "改名"):
                return f"zy_改文件名({文(0)}, {文(1)})", "空"
            if 成员名 in ("列目录", "目录列表", "列表"):
                return f"zy_列目录({文(0)})", "列表<文本>"
            if 成员名 in ("建目录", "新建目录", "创建目录"):
                return f"zy_建目录({文(0)})", "空"
            if 成员名 == "是文件":
                return f"zy_是文件({文(0)})", "布尔"
            if 成员名 == "是目录":
                return f"zy_是目录({文(0)})", "布尔"
            if 成员名 in ("打开读取", "打开写入", "打开追加"):
                raise 后端不支持(
                    f"`文件.{成员名}` 返回的是流对象（带 `关闭（）`，配 `使用` 用），"
                    "原生版还没做这个对象",
                    "要么用解释器跑（`幼雅.py 运行 文件.zwyy`），"
                    "要么改用它旁边的静态函数：读取文件 / 读取行列表 / 写入文件 / 追加文件")
            if 成员名 in ("当前目录", "工作目录"):
                return "zy_当前目录()", "文本"
            raise 后端不支持(f"`文件` 里没有 `{成员名}`")

        if 模块名 == "系统":
            if 成员名 == "环境变量":
                return f"zy_环境变量({文(0)}, {文(1)})", "文本"
            if 成员名 in ("当前目录", "工作目录"):
                return "zy_当前目录()", "文本"
            if 成员名 in ("参数", "命令行参数"):
                return "zy_参数()", "列表<文本>"
            if 成员名 == "平台":
                return "zy_系统平台()", "文本"
            if 成员名 == "执行":
                return f"zy_系统执行({文(0)})", "字典<文本，任意>"
            raise 后端不支持(f"`系统` 里没有 `{成员名}`")

        if 模块名 == "编码":
            # 原生端只认 UTF-8。第二个参数（gbk / utf-16 之类）不能静默忽略 ——
            # 那会让 `编码.转字节("中", "gbk")` 在原生里悄悄返回 UTF-8 字节，
            # 和解释器结果对不上。宁可当场说明白：这种就用解释器跑。
            if 成员名 in ("转字节", "从字节"):
                if len(参) > 1:
                    # 第二参数在 C 代码里是字符串字面量，形如 `"gbk"`；
                    # 变量/表达式的话认不出来，就当它可能不是 UTF-8，也不拦。
                    名 = ""
                    片段 = 参[1][0]
                    if isinstance(片段, str):
                        m = re.fullmatch(r'"(.*)"', 片段.strip(), re.S)
                        if m:
                            名 = m.group(1)
                    名 = 名.strip().lower().replace("_", "-")
                    if 名 and 名 not in ("utf-8", "utf8"):
                        raise 后端不支持(
                            f"`{成员名}` 只支持 UTF-8，这里是 `{名}` —— "
                            "换个编码就得用解释器跑（原生端没有编码转换表）")
            if 成员名 == "转字节":
                return f"zy_转字节({文(0)})", "列表<整数>"
            if 成员名 == "从字节":
                if not 参:
                    raise 后端不支持("`从字节` 要一串字节")
                return f"zy_从字节({参[0][0]})", "文本"
            if 成员名 == "转十六进制":
                return f"zy_转十六进制({文(0)})", "文本"
            if 成员名 in ("base64编码", "编码64"):
                return f"zy_base64编码({文(0)})", "文本"
            if 成员名 in ("base64解码", "解码64"):
                return f"zy_base64解码({文(0)})", "文本"
            if 成员名 in ("转JSON", "写成JSON"):
                值 = self.到值(参[0][0], 参[0][1]) if 参 else "zy_值整(0)"
                美化 = "1" if len(参) > 1 else "0"
                return f"zy_转JSON({值}, {美化})", "文本"
            if 成员名 in ("解析JSON", "解析为任意"):
                return f"zy_json解析({文(0)})", "任意"
            for 后缀, 函数, 型 in (("字典", "zy_解析为字典", "字典<文本，任意>"),
                                   ("列表", "zy_解析为列表", "列表<任意>"),
                                   ("文本", "zy_解析为文本", "文本"),
                                   ("整数", "zy_解析为整数", "整数"),
                                   ("小数", "zy_解析为小数", "小数"),
                                   ("布尔", "zy_解析为布尔", "布尔")):
                if 成员名 == "解析为" + 后缀:
                    return f"{函数}({文(0)})", 型
            raise 后端不支持(f"`编码` 里没有 `{成员名}`")

        if 模块名 == "正则":
            if 成员名 in ("查找", "查"):
                return f"zy_正则查({文(0)}, {文(1)})", "文本"
            if 成员名 in ("查找全部", "全部", "全部匹配"):
                return f"zy_正则全({文(0)}, {文(1)})", "列表<文本>"
            if 成员名 in ("替换", "替"):
                return f"zy_正则替({文(0)}, {文(1)}, {文(2)})", "文本"
            if 成员名 in ("分割", "分"):
                return f"zy_正则分({文(0)}, {文(1)})", "列表<文本>"
            if 成员名 in ("匹配", "是否匹配", "契"):
                return f"zy_正则契({文(0)}, {文(1)})", "布尔"
            raise 后端不支持(f"`正则` 里没有 `{成员名}`")

        if 模块名 in ("界面", "网络"):
            raise 后端不支持(
                f"`{模块名}` 库只能用解释器跑（F5 / `幼雅 运行`）",
                "窗口、网络这些要连系统能力，原生端不偷偷接一套；"
                "这段程序改成按 F5 直接跑就行，速度不受影响的地方不用管")
        raise 后端不支持(f"C 后端还不认识模块 `{模块名}`")

    # -------------------------------------------------- 值转换

    def 到值(self, 代码, 型):
        if 型 == "任意":
            return 代码
        if 型 and "（带载荷）" in 型:
            raise 后端不支持(
                f"枚举 `{型.replace('（带载荷）', '')}` 的这个成员带载荷，"
                f"不能直接显示或塞进值里——先 `匹配` 取出载荷")
        if 型 in self.枚举:
            基 = 型
            return f"zy_值文(({代码}).名)"
        if 型 and 型.startswith("实例:"):
            类 = self.类.get(型[3:])
            if 类 is not None:
                # `代码` 只能求值一次：`新 记号(...)` 这类带副作用的表达式
                # 出现两次就会被构造两次（`读引号` 被调两次，第二次已经到串尾）。
                临 = f"zy_v{self.新号()}"
                号 = 类["编号"]
                if 类.get("是结构"):
                    return (f"({{ zys_{号} *{临} = ({代码}); "
                            f'zy_值实例((void *){临}, "{类["名"]}"); }})')
                return (f"({{ zyc_{号} *{临} = ({代码}); "
                        f"zy_值实例((void *){临}, zyc_{号}_文({临})); }})")
            return (f'zy_值实例((void *)({代码}), "{型[3:]}")')
        if self.值域(型) is not None:
            return 值包["整数"].format(f"((int64_t)({代码}))")
        if 型 in ("整数32", "整数64", "无符号32", "无符号64"):
            return 值包["整数"].format(f"((int64_t)({代码}))")
        if 型 in ("小数32", "小数64"):
            return 值包["小数"].format(f"((double)({代码}))")
        if 型 in 值包:
            return 值包[型].format(代码)
        if 型 == "空":
            return "((zy_值){0})"
        if 型 == "错误":
            # 错误对象要能 `显示`、能插值：转成文本值进去
            return f"zy_值文(zy_错文({代码}))"
        if 型 == "整列":
            return f"zy_值列表(zy_整列出值({代码}))"
        if 型.startswith("列表"):
            return f"zy_值列表({代码})"
        if 型.startswith("字典"):
            return f"zy_值字典({代码})"
        if 型.startswith("元组"):
            return f"zy_值元组({代码})"
        if 型.startswith("集合"):
            return f"zy_值集合({代码})"
        if 型.startswith("实例:"):
            return (f'zy_值实例((void *)({代码}), "{型[3:]}")')
        if 型.startswith("协议:"):
            return f"zy_值协议((void *)({代码}))"
        raise 后端不支持(f"C 后端不会把「{型}」包成值")

    def 取值到型(self, 取值码, 型):
        if self.值域(型) is not None:
            return f"(({self.C型(型)}){值取['整数'].format(取值码)})"
        if 型 in ("整数32", "整数64", "无符号32", "无符号64"):
            return f"(({self.C型(型)}){值取['整数'].format(取值码)})"
        if 型 in ("小数32", "小数64"):
            return f"(({self.C型(型)}){值取['小数'].format(取值码)})"
        if 型 in 值取:
            return 值取[型].format(取值码)
        if 型 == "任意":
            return 取值码
        if 型.startswith("列表"):
            return f"({取值码}).l"
        if 型.startswith("字典"):
            return f"({取值码}).m"
        if 型.startswith("元组"):
            return f"({取值码}).u"
        if 型.startswith("集合"):
            return f"({取值码}).m"
        if 型.startswith("实例:"):
            编号 = self.类[型[3:]]["编号"] if 型[3:] in self.类 else None
            if 编号 is None:
                raise 后端不支持(f"C 后端不认识类「{型[3:]}」")
            return f"((zyc_{编号} *)(void *)(({取值码}).u))"
        if 型.startswith("协议:"):
            return f"((void *)(({取值码}).u))"
        raise 后端不支持(f"C 后端不会把值取成「{型}」")

    def 到文(self, 代码, 型):
        if 型 == "任意":
            return f"zy_值显文({代码})"
        if 型 in 文转:
            return 文转[型].format(代码)
        return f"zy_值显文({self.到值(代码, 型)})"

    def 到型(self, 代码, 型, 要):
        if 型 and "（带载荷）" in 型:
            型 = 型.replace("（带载荷）", "")
        if 要 is None or 型 == 要:
            return 代码
        if 要 == "任意":
            return self.到值(代码, 型)
        # `取值(行：命令行)` 这种裸类名参数：补成 `实例:模块_类名`
        型 = self._正类名(型)
        要 = self._正类名(要)
        if 型 == 要:
            return 代码
        if (型.startswith("列表") and 要.startswith("列表")) or \
           (型.startswith("字典") and 要.startswith("字典")) or \
           (型.startswith("元组") and 要.startswith("元组")):
            return 代码
        if 型 == "任意":
            return self.取值到型(代码, 要)
        if _是数值(型) and _是数值(要):
            return f"(({self.C型(要)})({代码}))"
        if 型 == "布尔" and 要 == "整数":
            return 代码
        if 型 == "空" and 要 in ("整数", "小数"):
            return 代码
        if 型.startswith("实例:") and 要.startswith("实例:"):
            if self._是子类(型[3:], 要[3:]):
                return f"(({self.C型(要)})({代码}))"
            raise 后端不支持(
                f"`{型[3:]}` 不是 `{要[3:]}` 的子类，不能这样当父类用")
        if 型.startswith("实例:") and 要.startswith("协议:"):
            类 = self.类.get(型[3:], {"方法": {}})
            缺 = [m for m in self.协议[要[3:]]["方法"] if m not in 类["方法"]]
            if 缺:
                raise 后端不支持(
                    f"`{型[3:]}` 当不了协议 `{要[3:]}`：缺方法 "
                    + "、".join("`" + m + "`" for m in 缺),
                    "协议是「必须全都会」，缺一个也不算")
            return f"((void *)({代码}))"
        if 型.startswith("协议:") and 要.startswith(("实例:", "协议:")):
            return f"(({self.C型(要)})({代码}))"
        _e = getattr(self, "_当", None)
        _行 = getattr(_e, "行", None) if _e is not None else None
        _文 = getattr(_e, "文件", None) if _e is not None else None
        raise 后端不支持(f"C 后端不会把「{型}」直接当「{要}」用（先收窄）"
                        + (f" @{_文}:{_行}" if _行 else ""))

    def _正类名(self, 型):
        """把裸类名 `命令行` 补成 `实例:进程参数_命令行`（导入摊平会带模块前缀）。"""
        if not isinstance(型, str) or not 型:
            return 型
        if 型.startswith(("实例:", "协议:", "列表", "字典", "元组", "池<",
                          "池〈", "数组", "槽", "任意")):
            return 型
        if 型 in 基础C型 or 型 in ("整数", "小数", "文本", "布尔", "空"):
            return 型
        if 型 in self.类:
            return "实例:" + 型
        for 全 in self.类:
            if 全.endswith("_" + 型):
                return "实例:" + 全
        return 型

    def _是子类(self, 子, 父):
        if 子 == 父:
            return True
        当 = self.类.get(子)
        while 当 is not None and 当.get("父类"):
            上 = 当["父类"]
            if 上 == 父:
                return True
            当 = self.类.get(上)
        return False

    # -------------------------------------------------- 类

    def _收结构(self, n):
        """`结构 粒子`：纯数据、值类型。在 C 里就是一个 typedef struct，
        变量直接躺在栈上/数组里，零 malloc、零引用计数、cache 连着走。"""
        if n.名 in self.类:
            raise 后端不支持(f"`{n.名}` 这个名字已经是个类了，结构重名")
        类 = {
            "编号": len(self.类),
            "名": n.名,
            "父类": None,
            "字段": {},
            "序": {},
            "默认": {},
            "方法": {},
            "属性": {},
            "宿主": {},
            "节点": n,
            "是结构": True,
        }
        for 成员 in n.成员:
            型 = self.注解(成员.类型) or "任意"
            类["序"][成员.名] = len(类["字段"])
            类["字段"][成员.名] = 型
            类["默认"][成员.名] = getattr(成员, "值", None)
        self.类[n.名] = 类

    def _常量文本(self, 节点):
        """把 `= 3` 这种默认值翻成 C 字面量；翻不了就返回 None（按 0 算）。"""
        if 节点 is None or getattr(节点, "种类", None) != "常量":
            return None
        值 = getattr(节点, "值", None)
        if isinstance(值, bool):
            return "1" if 值 else "0"
        if isinstance(值, int):
            return str(值)
        if isinstance(值, float):
            return repr(值)
        if isinstance(值, str):
            转 = {"\\": "\\\\", '"': '\\"', "\n": "\\n", "\t": "\\t", "\r": "\\r"}
            return '"' + "".join(转.get(ch, ch) for ch in 值) + '"'
        return None

    def _结构初值(self, 类):
        """结构变量的初始化器：`{ .f1 = 5, .f2 = "小方" }`，没写的字段自动 0。"""
        件 = []
        for 名, 默认 in (类.get("默认") or {}).items():
            文 = self._常量文本(默认)
            if 文 is None or 文 == "0":
                continue
            件.append(f".f{类['序'][名]} = {文}")
        return " = { " + ", ".join(件) + " }" if 件 else " = {0}"

    def _扫池(self, 语句们):
        """池可以写在顶层，也可以写在函数/循环里；先把所有声明都收集齐，
        免得先生成的函数引用到后声明的池。"""
        for n in 语句们:
            if n.种类 == "赋值标注" and (getattr(n, "类型", "") or "").startswith("池<"):
                self._收池(self.注解(n.类型))
            for 值 in vars(n).values():
                if isinstance(值, list) and 值 and hasattr(值[0], "种类"):
                    self._扫池(值)

    def _收池(self, 型):
        """`池<粒子, 10000>`：一次性把存储和空闲栈都开好，之后 取/回收 全是 O(1)。

        这是「游戏每一帧零 malloc」的落点：子弹、粒子、怪物全从这里拿格子。
        """
        if 型 in self.池:
            return self.池[型]
        内 = 型[2:-1]
        段 = 内.split("，") if "，" in 内 else 内.split(",")
        if len(段) != 2:
            raise 后端不支持("池要写成 `池<结构名, 容量>`，例如 `池<粒子, 10000>`")
        元素 = self.注解(段[0].strip())
        try:
            容量 = int(段[1].strip())
        except ValueError:
            raise 后端不支持("池的容量要写成整数常量，例如 `池<粒子, 10000>`") from None
        if 容量 <= 0:
            raise 后端不支持("池的容量要是正整数")
        if not (元素 or "").startswith("实例:"):
            raise 后端不支持(
                "池里的元素必须是本文件声明的「结构」，"
                "例如 `池<粒子, 10000>`；类是堆对象，用列表管")
        元素类 = self.类.get(元素[3:])
        if 元素类 is None or not 元素类.get("是结构"):
            raise 后端不支持(f"`{元素[3:]}` 不是本文件里的结构，池装不了")
        信息 = {
            "键": f"池<{元素}，{容量}>",
            "名": f"zyp_{元素类['编号']}_{容量}",
            "元素": 元素,
            "元素C": f"zys_{元素类['编号']}",
            "容量": 容量,
        }
        self.池[型] = 信息
        self.池[信息["键"]] = 信息
        return 信息

    def _池前置(self):
        出 = []
        for 信息 in self.池.values():
            名 = 信息["名"]
            元 = 信息["元素C"]
            量 = 信息["容量"]
            出.append(f"typedef struct {{ {元} *存; int32_t *空; int32_t 顶; }} {名};")
            出.append(f"static inline void {名}_初始化({名} *p) {{")
            出.append(f"    p->存 = ({元} *)zy_分配(sizeof({元}) * {量});")
            出.append(f"    p->空 = (int32_t *)zy_分配(sizeof(int32_t) * {量});")
            出.append(f"    for (int32_t i = 0; i < {量}; i++) p->空[i] = {量} - 1 - i;")
            出.append(f"    p->顶 = {量};")
            出.append("}")
            出.append(f"static inline int32_t {名}_取({名} *p) {{")
            出.append("    if (p->顶 <= 0) return -1;")
            出.append("    int32_t 槽 = p->空[--p->顶];")
            出.append(f"    memset(&p->存[槽], 0, sizeof({元}));   /* 拿到的格子一定是干净的 */")
            出.append("    return 槽;")
            出.append("}")
            出.append(f"static inline void {名}_回收({名} *p, int32_t i) {{")
            出.append(f"    if (i < 0 || i >= {量} || p->顶 >= {量}) return;")
            出.append("    p->空[p->顶++] = i;")
            出.append("}")
            出.append(f"static inline void {名}_清空({名} *p) {{")
            出.append(f"    for (int32_t i = 0; i < {量}; i++) p->空[i] = {量} - 1 - i;")
            出.append(f"    p->顶 = {量};")
            出.append("}")
            出.append(f"static inline int32_t {名}_用量({名} *p) {{ return {量} - p->顶; }}")
            出.append("")
        return 出

    def _收类(self, n):
        父名 = self.注解(n.父类)
        if 父名 and 父名.startswith("实例:"):
            父名 = 父名[3:]
        类 = {
            "编号": len(self.类),
            "名": n.名,
            "父类": 父名,
            "字段": {},
            "序": {},
            "默认": {},
            "方法": {},
            "属性": {},
            "宿主": {},
            "节点": n,
        }
        self.类[n.名] = 类      # 先占个位：方法可能返回自己的类型（`复制() -> 缓冲`）
        if 父名:
            上 = self.类.get(父名)
            if 上 is None:
                raise 后端不支持(
                    f"`{n.名}` 的父类 `{父名}` 得是本文件里先定义的类")
            类["字段"] = dict(上["字段"])
            类["序"] = dict(上["序"])
            类["默认"] = dict(上["默认"])
            类["方法"] = dict(上["方法"])
            类["属性"] = dict(上["属性"])
            类["宿主"] = dict(上["宿主"])
        for 成员 in n.成员:
            if 成员.种类 == "字段":
                型 = self.注解(成员.类型) or "任意"
                类["序"][成员.名] = len(类["字段"])
                类["字段"][成员.名] = 型
                类["默认"][成员.名] = getattr(成员, "默认", None)
            elif 成员.种类 == "属性":
                型 = self.注解(成员.类型) or "任意"
                类["属性"][成员.名] = {
                    "类型": 型,
                    "取": getattr(成员, "取", None),
                    "设": getattr(成员, "设", None),
                    "设参": getattr(成员, "设参", None),
                    "编号": 类["编号"],
                }
                类["宿主"][成员.名] = 类["编号"]
            elif 成员.种类 == "方法":
                参数表 = []
                for 参 in 成员.参数:
                    型 = self.注解(参.get("类型"))
                    if 型 is None:
                        raise 后端不支持(
                            f"`{n.名}.{成员.名}` 的参数 `{参['名']}` 要写类型")
                    参数表.append((参["名"], 型, 参.get("默认")))
                返回 = self.注解(成员.返回类型) or "空"
                if 成员.名 == "构造":
                    返回 = "实例:" + n.名
                elif 返回 == "空" and _有返回值(成员.体):
                    返回 = "任意"
                类["方法"][成员.名] = (返回, 参数表, 成员)
        for 方法名, (返回, 参数表, 成员) in 类["方法"].items():
            for 新名, 新型 in _自身字段(成员.体, {参[0]: 参[1] for 参 in 参数表}):
                if 新名 not in 类["字段"]:
                    类["序"][新名] = len(类["字段"])
                    类["字段"][新名] = 新型
                    类["默认"][新名] = None

    def _类前置(self):
        头 = []
        for 枚 in self.枚举.values():
            头.append(f"typedef struct {{ int64_t 标签; const char *名; "
                      f"zy_值 载荷; }} zy_枚_{枚['编号']};")
        头.append("")
        if not self.类:
            return 头
        出 = list(头)
        出.append(f"#define ZY_槽数 {max(1, len(self.方法槽))}")
        for 类 in self.类.values():          # 结构先出，类字段可能要嵌结构
            if not 类.get("是结构"):
                continue
            i = 类["编号"]
            出.append(f"typedef struct zys_{i} zys_{i};")
            出.append("")
        出.append("")
        for 类 in self.类.values():
            if not 类.get("是结构"):
                continue
            i = 类["编号"]
            字段 = []
            for 名, 型 in 类["字段"].items():
                字段.append(f"    {self.C型(型)} f{类['序'][名]};   /* {名} */")
            出.append(f"struct zys_{i} {{   /* 结构 %s */" % 类["名"])
            出.extend(字段)
            出.append("};")
            出.append("")
        for 类 in self.类.values():
            if 类.get("是结构"):
                continue
            i = 类["编号"]
            出.append(f"typedef struct zyc_{i} zyc_{i};")
            出.append("")
            字段 = ["    const zy_类 *类型;"]
            for 名, 型 in 类["字段"].items():
                字段.append(f"    {self.C型(型)} f{类['序'][名]};   /* {名} */")
            出.append("struct zyc_%d {   /* 类 %s */" % (i, 类["名"]))
            出.extend(字段)
            出.append("};")
            出.append(f"static void *zyc_{i}_槽[ZY_槽数];")
            出.append(f"static const char *zyc_{i}_文(zyc_{i} *自己);")
            出.append(f'static const zy_类 zyc_{i}_类 = {{"{类["名"]}", '
                      f"zyc_{i}_槽, ZY_槽数, "
                      f"(const char *(*)(void *))zyc_{i}_文}};")
            出.append("")
            for 名, 信息 in 类["属性"].items():
                if 信息["编号"] != i:
                    continue
                型C = self.C型(信息["类型"])
                出.append(f"static {型C} zyc_{i}_p_{名}(zyc_{i} *自己);")
                if 信息["设"]:
                    出.append(f"static void zyc_{i}_s_{名}(zyc_{i} *自己, "
                              f"{型C} 值);")
            出.append("")
        return 出

    def _生成类(self):
        for 类 in self.类.values():
            if 类.get("是结构"):
                continue          # 结构没有方法表、没有类型指针、没有默认值函数
            self._生成一个类(类)
        # 「任意」值按名取字段：每个类配一个 switch(字段号) 的小函数
        for 类 in self.类.values():
            if 类.get("是结构"):
                continue
            i = 类["编号"]
            段 = [f"static zy_值 zyf_{i}(void *自, int64_t 号) {{",
                  f"    zyc_{i} *自己 = (zyc_{i} *)自;",
                  "    (void)自己;",
                  "    switch (号) {"]
            for 字段名, 型 in 类["字段"].items():
                值 = self.到值(f"自己->f{类['序'][字段名]}", 型)
                段.append(f"    case {self.字段槽[字段名]}: return {值};")
            for 属性名, 信息 in 类.get("属性", {}).items():
                if 信息["编号"] != i or 信息.get("取") is None:
                    continue          # 没写 `取` 的属性就是普通字段，上面已经出过了
                值 = self.到值(f"zyc_{i}_p_{属性名}(自己)", 信息["类型"])
                段.append(f"    case {self.字段槽[属性名]}: return {值};")
            段.append("    default: return ((zy_值){0});")
            段.append("    }")
            段.append("}")
            段.append("")
            self.类码.extend(段)

        # 「任意」值上调实例方法：每个类的每个方法槽配一个 (自, 个数, 参表) 入口
        原型 = []
        统一 = []
        for 类 in self.类.values():
            if 类.get("是结构"):
                continue
            i = 类["编号"]
            for 名, (返回, 参数表, 成员) in 类["方法"].items():
                if 名 == "构造" or 名 not in self.方法槽:
                    continue
                槽 = self.方法槽[名]
                包 = f"zyu_{i}_{槽}"
                原型.append(f"static zy_值 {包}(void *自, int64_t 个, "
                             f"const zy_值 *参);")
                行 = [f"static zy_值 {包}(void *自, int64_t 个, "
                      f"const zy_值 *参) {{", "    (void)个;"]
                实参 = [self.取值到型(f"参[{k}]", 型)
                        for k, (_参名, 型, _缺) in enumerate(参数表)]
                调用 = (f"zyc_{i}_m_{名}(自"
                        f"{', ' if 实参 else ''}{', '.join(实参)})")
                if 返回 == "空":
                    行.append(f"    {调用};")
                    行.append("    return zy_值整(0);")
                else:
                    行.append(f"    return {self.到值(调用, 返回)};")
                行.append("}")
                统一.extend(行)
                统一.append("")
        出 = list(原型)
        出.append("")
        出.append("static void zyc_注册(void) {")
        for 类 in self.类.values():
            if 类.get("是结构"):
                continue
            i = 类["编号"]
            出.append(f"    zy_根(zyc_{i}_槽, sizeof zyc_{i}_槽);")
        for 类 in self.类.values():
            if 类.get("是结构"):
                continue
            i = 类["编号"]
            for 名, (返回, 参数表, 成员) in 类["方法"].items():
                if 名 == "构造" or 名 not in self.方法槽:
                    continue
                出.append(f"    zyc_{i}_槽[{self.方法槽[名]}] = "
                          f"(void *)zyc_{i}_m_{名};")
        for 类 in self.类.values():
            if 类.get("是结构"):
                continue
            i = 类["编号"]
            for 名 in 类["方法"]:
                if 名 == "构造" or 名 not in self.方法槽:
                    continue
                出.append(f'    zy_统加({C串(类["名"])}, '
                          f'{self.方法槽[名]}, zyu_{i}_{self.方法槽[名]});')
            if 类["字段"]:
                出.append(f'    zy_字加({C串(类["名"])}, zyf_{i});')
            for 字段名 in 类["字段"]:
                出.append(f'    zy_字名加({C串(字段名)}, {self.字段槽[字段名]});')
            for 属性名 in 类.get("属性", {}):
                出.append(f'    zy_字名加({C串(属性名)}, {self.字段槽[属性名]});')
        出.append("}")
        出.append("")
        self.类码.extend(出)
        self.类码.extend(统一)
        self.类码.append("")

    def _生成一个类(self, 类):
        i = 类["编号"]
        出 = []
        出.append(f"static void zyc_{i}_默认(zyc_{i} *自己) {{   /* 字段默认值 */")
        for 字段名, 型 in 类["字段"].items():
            默认 = 类["默认"].get(字段名)
            字 = 基础默认.get(型, "0")
            if 字 == "0" and 型.startswith("列表"):
                字 = "zy_列表造((int64_t)0, (zy_值[]){})"
            elif 字 == "0" and 型.startswith("字典"):
                字 = "zy_字典新()"
            elif 字 == "0" and 型.startswith("集合"):
                字 = "zy_集合新()"
            if (默认 is not None and 默认.种类 == "取成员"
                    and 默认.对象.种类 == "标识符"
                    and 默认.对象.名 in self.枚举):
                字 = self.枚举值(默认.对象.名, 默认.名)
            elif 默认 is not None and 默认.种类 == "常量":
                值 = 默认.值
                if isinstance(值, bool):
                    字 = "1" if 值 else "0"
                elif isinstance(值, (int, float)):
                    字 = repr(值) if isinstance(值, float) else str(值)
                elif isinstance(值, str):
                    字 = C串(值)
                if 型 == "任意":     # `任意` 字段（库里的 `默认值 = ""`）要包成值
                    if isinstance(值, bool):
                        字 = f"zy_值布({'1' if 值 else '0'})"
                    elif isinstance(值, int):
                        字 = f"zy_值整({值})"
                    elif isinstance(值, float):
                        字 = f"zy_值小({值!r})"
                    elif isinstance(值, str):
                        字 = f"zy_值文({C串(值)})"
            出.append(f"    自己->f{类['序'][字段名]} = {字};   /* {字段名} */")
        出.append("}")
        出.append(f"static zyc_{i} *zyc_{i}_新(void) {{")
        出.append(f"    zyc_{i} *自己 = (zyc_{i} *)malloc(sizeof(zyc_{i}));")
        出.append('    if (!自己) zy_致命("内存不够");')
        出.append("    memset(自己, 0, sizeof *自己);")
        出.append(f"    自己->类型 = &zyc_{i}_类;")
        出.append(f"    zyc_{i}_默认(自己);")
        出.append("    return 自己;")
        出.append("}")
        出.append("")

        出.append(f"static const char *zyc_{i}_文(zyc_{i} *自己) {{")
        for 子 in self.类.values():
            if 子.get("父类") == 类["名"]:
                j = 子["编号"]
                出.append(f"    if (自己->类型 == &zyc_{j}_类) "
                          f"return zyc_{j}_文((zyc_{j} *)自己);")
        出.append("    zy_缓 b = zy_新缓();")
        出.append(f"    zy_缓写(&b, {C串('<' + 类['名'] + ' ')}) ;")
        序表 = sorted(类["序"].items(), key=lambda kv: kv[1])
        if not 序表:
            出.append('    zy_缓写(&b, "【】");')
        else:
            出.append('    zy_缓写(&b, "【");')
            for 位, (字段名, 序) in enumerate(序表):
                型 = 类["字段"][字段名]
                if 位:
                    出.append('    zy_缓写(&b, "，");')
                出.append(f"    zy_缓写(&b, {C串('“' + 字段名 + '”：')});")
                if 型 == "空":
                    出.append('    zy_缓写(&b, "空");')
                elif 型.startswith("实例:"):
                    出.append(f"    zy_缓写(&b, {C串(型[3:])});")
                else:
                    出.append(f"    zy_缓写(&b, zy_值文本({self.到值(f'自己->f{序}', 型)}));")
            出.append('    zy_缓写(&b, "】");')
        出.append('    zy_缓写(&b, ">");')
        出.append("    return zy_缓取(&b);")
        出.append("}")
        出.append("")

        for 方法名, (返回, 参数表, 成员) in 类["方法"].items():
            是构造 = 方法名 == "构造"
            头参 = "void *自己"
            参码 = [头参]
            for 参名, 型, _缺 in 参数表:
                参码.append(f"{self.C型(型)} {self.新号(参名)}")
            签名 = (f"static {self.C型(返回) if 返回 != '空' else 'void'} "
                    f"zyc_{i}_m_{方法名}({', '.join(参码)})")
            if 是构造:
                返回 = "实例:" + 类["名"]
                签名 = (f"static zyc_{i} *zyc_{i}_m_{方法名}"
                        f"({', '.join(参码)})")
            行 = self._方法体(类, 参码[1:], 参数表, 成员.体, 返回, True)
            出.append(签名 + " {")
            出.extend(行)
            出.append("}")
            出.append("")

        for 名, 信息 in 类["属性"].items():
            if 信息["编号"] != i:
                continue
            型 = 信息["类型"]
            型C = self.C型(型)
            if 信息["取"] is not None:
                行 = self._方法体(类, [], [], 信息["取"], 型, True)
                出.append(f"static {型C} zyc_{i}_p_{名}(zyc_{i} *自己) {{")
                出.extend(行)
                出.append("}")
                出.append("")
            if 信息["设"] is not None:
                设参 = 信息["设参"] or "值"
                行 = self._方法体(类, [f"{型C} 值"], [(设参, 型)],
                                  信息["设"], "空", True)
                出.append(f"static void zyc_{i}_s_{名}(zyc_{i} *自己, "
                          f"{型C} 值) {{")
                出.extend(行)
                出.append("}")
                出.append("")
        self.类码 = self.类码 + 出

    def _方法体(self, 类, 参码, 参数表, 体, 返回, 有自己):
        """生成一个方法/构造/属性访问器的函数体。"""
        i = 类["编号"]
        旧变, 旧返, 旧缩 = dict(self.变量), self.返回型, self.缩进
        旧栈, 旧界 = list(self.收尾栈), list(self.循环界)
        旧类 = getattr(self, "当前类", None)
        旧在函数 = getattr(self, "在函数", False)
        self.在函数 = True
        self.变量 = {}
        self.返回型 = 返回
        self.缩进 = 1
        self.收尾栈, self.循环界 = [], []
        self.当前类 = 类
        行 = []
        if 有自己:
            自己码 = f"((zyc_{i} *)(自己))"
            self.变量["自身"] = [自己码, "实例:" + 类["名"]]
            # 裸名字段：方法体里 `余额 = 值` 必须写到实例上，
            # 不能当成新的局部变量（以前属性 setter 就是这样丢写的）
            for 字段名, 字段型 in 类["字段"].items():
                self.变量[字段名] = [f"{自己码}->f{类['序'][字段名]}", 字段型]
        for 参, C参 in zip(参数表, 参码):
            self.变量[参[0]] = [C参.split()[-1], 参[1]]
        try:
            self._预声明(体, 行)
            for s in 体:
                行.extend(self.语句(s))
            if 返回.startswith("实例:"):
                行.append("    return 自己;")
            elif 返回 == "任意":
                行.append("    return zy_值整(0);")
            elif 返回 != "空":
                行.append("    " + f"return {基础默认.get(返回, '0')};")
            elif 类["方法"] and False:
                pass
        finally:
            self.变量, self.返回型, self.缩进 = 旧变, 旧返, 旧缩
            self.收尾栈, self.循环界 = 旧栈, 旧界
            self.当前类 = 旧类
            self.在函数 = 旧在函数
        if 返回 == "空" and 类 is not None:
            pass
        return 行

    def _自身调用(self, 名, e, 类):
        方法 = 类["方法"].get(名)
        if 方法 is None:
            raise 后端不支持(f"类 `{类['名']}` 没有方法 `{名}`")
        返回, 参数表 = 方法[0], 方法[1]
        实参 = self._补实参(参数表, e)
        i = 类["编号"]
        参型 = ", ".join(self.C型(参[1]) for 参 in 参数表)
        返回C = self.C型(返回) if 返回 != "空" else "void"
        指针 = f"{返回C} (*)(void *{', ' if 参型 else ''}{参型})"
        码 = (f"(({指针})((zy_头 *)(自己))->类型->方法[{self.方法槽[名]}])"
              f"((void *)(自己){', ' if 实参 else ''}{', '.join(实参)})")
        return 码, 返回

    def _父构造(self, e, 父类):
        i = 父类["编号"]
        构造 = 父类["方法"].get("构造")
        if 构造 is None:
            return "0", "空"
        返回, 参数表, 成员 = 构造
        实参 = self._补实参(参数表, e)
        return (f"zyc_{i}_m_构造((zyc_{i} *)(自己)"
                f"{', ' if 实参 else ''}{', '.join(实参)})"), "空"

    def _造对象(self, e, 类):
        i = 类["编号"]
        构造 = 类["方法"].get("构造")
        if 构造 is None:
            return f"zyc_{i}_新()", "实例:" + 类["名"]
        返回, 参数表, 成员 = 构造
        实参 = self._补实参(参数表, e)
        return (f"zyc_{i}_m_构造(zyc_{i}_新()"
                f"{', ' if 实参 else ''}{', '.join(实参)})"), "实例:" + 类["名"]

# ---------------------------------------------------------------- 内置


# 生成器需要、但运行库里没有的补丁函数（只在用到时拼进 C 源）
辅助C = r"""
/* ---------------- 生成器补丁：容器等值 / 字典条目 / 字典并 ---------------- */

static int zy_列表等(zy_列表 *a, zy_列表 *b) {
    if (a == b) return 1;
    if (!a || !b) return 0;
    if (a->n != b->n) return 0;
    for (int64_t i = 0; i < a->n; i++)
        if (!zy_同值(a->a[i], b->a[i])) return 0;
    return 1;
}

static int zy_元组等(zy_元组 *a, zy_元组 *b) {
    if (a == b) return 1;
    if (!a || !b) return 0;
    if (a->n != b->n) return 0;
    for (int64_t i = 0; i < a->n; i++)
        if (!zy_同值(a->a[i], b->a[i])) return 0;
    return 1;
}

static void zy_字典并(zy_字典 *d, zy_字典 *b) {
    zy_列表 *键 = zy_字典键(b);
    for (int64_t i = 0; i < 键->n; i++) {
        zy_值 k = 键->a[i];
        zy_字典增(d, k, zy_字典取(b, k));
    }
}

static zy_列表 *zy_字典条目(zy_字典 *d) {
    zy_列表 *键 = zy_字典键(d);
    zy_列表 *出 = zy_列表新();
    for (int64_t i = 0; i < 键->n; i++) {
        zy_值 项[2];
        项[0] = 键->a[i];
        项[1] = zy_字典取(d, 键->a[i]);
        zy_列表增(出, zy_值元组(zy_元组造(2, 项)));
    }
    return 出;
}

static zy_列表 *zy_列表倒(zy_列表 *l) {
    zy_列表 *出 = zy_列表复(l);
    zy_列表反(出);
    return 出;
}
"""


# ---------------------------------------------------------------- 高阶函数

闭包辅助C = r"""
/* -------------- 高阶函数：映射 / 筛选 / 归约 / 带键排序 -------------- */

typedef zy_值 (*zy_闭型)(void *环, zy_值 甲, zy_值 乙);

static zy_列表 *zy_映射(zy_列表 *l, zy_闭型 f, void *环) {
    zy_列表 *出 = zy_列表新();
    for (int64_t i = 0; i < l->n; i++)
        zy_列表增(出, f(环, l->a[i], (zy_值){0}));
    return 出;
}

static zy_列表 *zy_筛选(zy_列表 *l, zy_闭型 f, void *环) {
    zy_列表 *出 = zy_列表新();
    for (int64_t i = 0; i < l->n; i++)
        if (zy_布值(f(环, l->a[i], (zy_值){0}))) zy_列表增(出, l->a[i]);
    return 出;
}

static zy_值 zy_归约(zy_列表 *l, zy_闭型 f, zy_值 初, int 有初, void *环) {
    zy_值 累计 = 初;
    int64_t 起 = 0;
    if (!有初) {
        if (l->n == 0) zy_致命("空列表做 `归约` 必须给初值");
        累计 = l->a[0];
        起 = 1;
    }
    for (int64_t i = 起; i < l->n; i++) 累计 = f(环, 累计, l->a[i]);
    return 累计;
}

static zy_列表 *zy_排序副(zy_列表 *l, int 倒序) {
    zy_列表 *r = zy_列表复(l);
    zy_列表排(r, 倒序);
    return r;
}

static zy_列表 *zy_排序键副(zy_列表 *l, int 倒序, zy_闭型 f, void *环) {
    zy_列表 *r = zy_列表复(l);
    int64_t n = r->n;
    if (n < 2) return r;
    zy_值 *键 = (zy_值 *)malloc(sizeof(zy_值) * (size_t)n);
    if (!键) zy_致命("内存不够");
    for (int64_t i = 0; i < n; i++) 键[i] = f(环, r->a[i], (zy_值){0});
    zy_按键排(r, 键, n, 倒序);
    free(键);
    return r;
}
"""


def _没这个内置函数(名, 生成器=None):
    if 名 in ("试转整数", "试转小数"):
        return "任意"
    return 后端不支持(f"C 后端还没有内置函数 `{名}`")


内置返回型表 = {
    "长度": "整数",
    "并行求和": "整数", "并行最大": "整数", "并行最小": "整数",
    "周期计数": "整数", "CPU周期": "整数",
    "厂商串": "文本", "CPU厂商": "文本",
    "求和": "任意",
    "最大值": "任意",
    "最小值": "任意",
    "最大": "任意",
    "最小": "任意",
    "平均值": "小数",
    "平均": "小数",
    "取整": "整数",
    "向下取整": "整数",
    "向上取整": "整数",
    "四舍五入": "小数",
    "随机整数": "整数",
    "随机小数": "小数",
    "随机选择": "任意",
    "随机打乱": "列表",
    "输入": "文本",
    "读取行": "文本",
    "类型": "文本",
    "文本": "文本",
    "整数": "整数",
    "小数": "小数",
    "布尔": "布尔",
    "范围": "列表",
    "区间": "列表",
    "列表": "列表",
    "元组": "元组",
    "字典": "字典",
    "反转": "列表",
    "是否空": "布尔",
    "同一": "布尔",
    "兜底": "任意",
    "断言": "空",
    "退出": "空",
    "显示": "空",
    "检视": "文本",
}


def 内置返回型(名, n, 生成器):
    # 类方法里裸调同类方法（`分组(表键)`）：先把返回型交给类表算，
    # 不然会被当成「未知内置函数」，报错还指在别人身上。
    当 = getattr(生成器, "当前类", None)
    if 当 is not None and 名 in 当["方法"] and 名 != "构造":
        return 当["方法"][名][0]
    目标 = getattr(n, "目标", None)
    if getattr(目标, "种类", None) == "标识符":
        # `任意` 值当函数调（`迭函(迭项)`）：返回型算不出，按任意走
        变 = 生成器.变量.get(名) or 生成器.全局.get(名)
        if 变 is not None and 变[1] == "任意":
            return "任意"
        if 名 in 生成器.函数:
            return 生成器.函数[名][1]
        if 名 in 生成器.外部函数:
            return 生成器.外部函数[名][1]
    if 名 in ("区间", "范围"):
        return "列表<整数>"
    if 名 in ("随机打乱", "去重", "拷贝") and 生成器.式型(n.参数[0]) == "整列":
        return "列表<整数>"
    if 名 in ("反转", "随机打乱", "排序", "去重", "拷贝"):
        return 生成器.式型(n.参数[0]) if n.参数 else "列表"
    if 名 in ("带序号", "enumerate"):
        元 = 生成器.元型(生成器.式型(n.参数[0])) if n.参数 else "任意"
        return f"列表<元组<整数，{元}>>"
    if 名 in ("映射", "筛选"):
        return "列表"
    if 名 == "归约":
        return 生成器.式型(n.参数[1]) if len(n.参数) > 1 else "任意"
    if 名 in ("试转整数", "试转小数"):
        return "任意"
    if 名 == "兜底":
        if len(n.参数) > 1:
            return 生成器.式型(n.参数[1])
        return 生成器.式型(n.参数[0]) if n.参数 else "任意"
    if 名 in 内置返回型表:
        return 内置返回型表[名]
    if 名 == "绝对值":
        return 生成器.式型(n.参数[0]) if n.参数 else "整数"
    if 名 == "列表":
        return 生成器.式型(n) if n.参数 else "列表"
    if 名 == "集合":
        if not n.参数:
            return "集合"
        内 = 生成器.式型(n.参数[0])
        if 内.startswith("列表<"):
            return f"集合<{内[3:-1]}>"
        if 内.startswith("集合"):
            return 内
        return "集合"
    if 名 in ("位与", "位或", "位异或", "左移", "右移", "取反"):
        return "整数"
    if 名 == "连接":
        return "文本"
    raise _没这个内置函数(名, 生成器)


def _参值表(g, e):
    参 = []
    for a in e.参数:
        代码, 型 = g.式(a)
        参.append((代码, 型))
    值 = []
    for 码, 型 in 参:
        # 定长数组是裸指针，不进「值」体系，也不当 GC 根
        值.append("((zy_值){0})" if g.拆数组(型) is not None
                  else g.到值(码, 型))
    return 参, 值


_纯数值型 = ("整数", "小数", "布尔", "空")


def _纯数值(型):
    """这个类型在内存里是不是纯数字（不含任何堆指针）。"""
    return 型 in _纯数值型


_归序 = [0]


def _并行归约(名, 参, g):
    """`并行求和(表)` / `并行最大(表)` / `并行最小(表)`

    每片算一个局部结果放进 `槽[线]`，主线程再合起来——
    全程不加锁，结果也一定是确定的（求和是加法，最大/最小是取极值）。
    """
    if len(参) != 1:
        raise 后端不支持(f"`{名}` 只要一个实参（列表 或 定长数组）")
    码, 型 = 参[0]
    _归序[0] += 1
    号 = _归序[0]
    临 = f"zy_归{号}_a"
    槽 = f"zy_归{号}_槽"
    片 = f"zy_归{号}_片"
    主 = f"zy_归{号}"

    if 型 == "整列":
        集合C = "zy_整列"
        总长 = f"{临}->n"
        元素 = f"{临}->a[i]"
        取元素 = ""
    elif 型.startswith("数组<"):
        元素型, 长码 = g.拆数组(型)
        if 元素型 != "整数":
            raise 后端不支持(f"`{名}` 只认整数数组，这里是「{元素型}」")
        集合C = "int64_t"
        总长 = f"{长码}LL"
        元素 = f"{临}[i]"
        取元素 = ""
    elif 型 == "列表" or 型.startswith("列表<"):
        集合C = "zy_列表"
        总长 = f"{临}->n"
        取元素 = "        {0} = zy_值整(zy_列表取({1}, i));\n".format("V", 临)
        元素 = "V"
    else:
        raise 后端不支持(
            f"`{名}` 只认 `列表<整数>` 和 `定长数组`，这里是「{型}」")

    初值 = {"并行求和": "0", "并行最大": "(-9223372036854775807LL - 1)",
            "并行最小": "9223372036854775807LL"}[名]
    合并 = {"并行求和": "总 += {槽}[k];",
            "并行最大": "if ({槽}[k] > 总) 总 = {槽}[k];",
            "并行最小": "if ({槽}[k] < 总) 总 = {槽}[k];"}[名].format(槽=槽)

    if 取元素:
        循环内 = ["        int64_t v = zy_值整(zy_列表取(%s, i));" % 临]
    else:
        循环内 = [f"        int64_t v = {元素};"]
    累加 = {"并行求和": "       局 += v;",
            "并行最大": "       if (v > 局) 局 = v;",
            "并行最小": "       if (v < 局) 局 = v;"}[名]

    g.用线程 = True
    g.并行码.append(f"static int64_t {槽}[ZY_最多线];")
    g.并行码.append(f"static {集合C} *{临} = NULL;")
    g.并行码.append(f"static void {片}(int 线, int64_t 起, int64_t 止) {{")
    g.并行码.append(f"    int64_t 局 = ({初值});")
    g.并行码.append("    for (int64_t i = 起; i < 止; i++) {")
    g.并行码.extend(循环内)
    g.并行码.append(累加)
    g.并行码.append("    }")
    g.并行码.append(f"    {槽}[线] = 局;")
    g.并行码.append("}")
    g.并行码.append(f"static int64_t {主}({集合C} *l) {{")
    g.并行码.append(f"    {临} = l;")
    g.并行码.append(f"    int 线数 = zy_并行带({片}, (int64_t)({总长}));")
    g.并行码.append(f"    int64_t 总 = ({初值});")
    g.并行码.append("    for (int k = 0; k < 线数; k++) {")
    g.并行码.append("    " + 合并)
    g.并行码.append("    }")
    g.并行码.append("    return 总;")
    g.并行码.append("}")
    return f"{主}(({集合C} *)({码}))", "整数"


def 内置调用(名, e, g):
    参, 参值 = _参值表(g, e)

    if 名 in ("并行求和", "并行最大", "并行最小"):
        return _并行归约(名, 参, g)

    if 名 in ("试转整数", "试转小数"):
        码, 型 = 参[0]
        文码 = g.到文(码, 型)
        函数 = "zy_试整" if 名 == "试转整数" else "zy_试小"
        return f"{函数}({文码})", "任意"

    if 名 in ("位与", "位或", "位异或", "左移", "右移"):
        符 = {"位与": "&", "位或": "|", "位异或": "^",
              "左移": "<<", "右移": ">>"}[名]
        左码, 左型 = 参[0]
        右码, 右型 = 参[1]
        if 左型 == "整数" and 右型 == "整数":
            函数 = {"<<": "zy_左移", ">>": "zy_右移"}.get(符)
            if 函数:
                return f"{函数}(({左码}), ({右码}))", "整数"
            return f"(({左码}) {符} ({右码}))", "整数"
        return (f'zy_值算({self.到值(左码, 左型)}, '
                f'{self.到值(右码, 右型)}, "{符}")'), "任意"

    if 名 in ("周期计数", "CPU周期"):
        return "zy_周期计数()", "整数"

    if 名 in ("厂商串", "CPU厂商"):
        return "zy_厂商串()", "文本"

    if 名 in ("位计数", "前导零", "尾零", "字节翻转"):
        码, 型 = 参[0]
        if 型 != "整数":
            raise 后端不支持(
                f"`{名}` 要整数实参，这里是「{型}」"
                "（先在构建工程里给它标上 `整数`）")
        整码 = g.到型(码, 型, "整数")
        if 名 == "位计数":
            return f"((int64_t)__builtin_popcountll((uint64_t)({整码})))", "整数"
        if 名 == "前导零":
            return (f"((int64_t)((uint64_t)({整码}) ? "
                    f"__builtin_clzll((uint64_t)({整码})) : 64))"), "整数"
        if 名 == "尾零":
            return (f"((int64_t)((uint64_t)({整码}) ? "
                    f"__builtin_ctzll((uint64_t)({整码})) : 64))"), "整数"
        return f"((int64_t)__builtin_bswap64((uint64_t)({整码})))", "整数"

    if 名 == "取反":
        码, 型 = 参[0]
        if 型 == "整数":
            return f"(~({码}))", "整数"
        return f"zy_整值(~zy_整值({self.到值(码, 型)}))", "整数"

    if 名 == "集合":
        if not 参:
            return "zy_集合新()", "集合"
        代码, 型 = 参[0]
        if 型.startswith("列表"):
            return (f"zy_集合造(({代码})->n, ({代码})->a)",
                    "集合<" + (元素型(型) or "任意") + ">")
        if 型.startswith("元组"):
            return (f"zy_集合造(({代码})->n, ({代码})->a)", "集合")
        if 型 == "文本":
            return (f"zy_集合造(zy_文拆字({代码})->n, zy_文拆字({代码})->a)",
                    "集合<文本>")
        if 型.startswith("集合"):
            return f"zy_集合复({代码})", 型
        raise 后端不支持(f"`集合` 收不了「{型}」，先转成列表")

    if 名 == "求和" and g.是整列(参[0][1]):
        return f"zy_整列和({参[0][0]})", "整数"
    if 名 == "长度":
        代码, 型 = 参[0]
        if g.是整列(型):
            return f"((zy_整列 *)({代码}))->n", "整数"
        if 型 == "文本":
            return f"zy_文长({代码})", "整数"
        if 型.startswith("数组<"):
            数组 = g.拆数组(型)
            if 数组 is not None:
                return str(数组[1]), "整数"
        if 型.startswith("列表"):
            return f"((zy_列表 *)({代码}))->n", "整数"
        if 型.startswith("字典"):
            return f"((zy_字典 *)({代码}))->n", "整数"
        if 型.startswith("元组"):
            return f"((zy_元组 *)({代码}))->n", "整数"
        if 型.startswith("集合"):
            return f"((zy_字典 *)({代码}))->n", "整数"
        if 型 == "任意":
            return f"zy_量值({参值[0]})", "整数"
        # 数值/布尔这类「量不出长度」的类型：解释器是**运行期**报
        # 「`长度` 不能用于「整数」」，构建期不该比它更早、更狠地拒掉——
        # 否则同一份源码在解释器里能跑、在原生端连编译都过不去，
        # 两套引擎的可运行性就不一样了。这里生成一句运行期检查，两边报同一句话、同一个码。
        return f"zy_量值({g.到值(代码, 型)})", "整数"
    if 名 == "文本":
        return g.到文(*参[0]), "文本"
    if 名 == "整数":
        代码, 型 = 参[0]
        if 型 == "任意":
            return f"zy_狭整({代码})", "整数"
        if 型 == "文本":
            return f"zy_文整数({代码})", "整数"
        if 型 == "小数":
            # 硬转 double→int64 越界是 UB；`整数(小数("1e300"))` 会安静地给 INT64_MIN
            return f"zy_小转整({代码})", "整数"
        return f"((int64_t)({代码}))", "整数"
    if 名 == "小数":
        代码, 型 = 参[0]
        if 型 == "任意":
            return f"zy_狭小({代码})", "小数"
        if 型 == "文本":
            return f"zy_文小数({代码})", "小数"
        return f"((double)({代码}))", "小数"
    if 名 == "布尔":
        代码, 型 = 参[0]
        if 型 == "任意":
            return f"zy_狭布({代码})", "布尔"
        return f"(({代码}) != 0)", "布尔"
    if 名 in ("位与", "位或", "位异或", "左移", "右移"):
        符 = {"位与": "&", "位或": "|", "位异或": "^",
              "左移": "<<", "右移": ">>"}[名]
        函数 = {"<<": "zy_左移", ">>": "zy_右移"}.get(符)
        if 函数:
            return f"{函数}(({参[0][0]}), ({参[1][0]}))", "整数"
        return f"(({参[0][0]}) {符} ({参[1][0]}))", "整数"
    if 名 == "取反":
        return f"(~({参[0][0]}))", "整数"
    if 名 == "连接":
        列码, 列型 = 参[0]
        if not 列型.startswith("列表"):
            raise 后端不支持(f"`连接` 要一个列表，这里是「{列型}」")
        隔 = 参[1][0] if len(参) > 1 else '""'
        return f"zy_连接({列码}, {隔})", "文本"
    if 名 == "类型":
        代码, 型 = 参[0]
        if 型 and 型.replace("（带载荷）", "") in g.枚举:
            return C串(型.replace("（带载荷）", "")), "文本"
        return f"zy_值型名({g.到值(代码, 型)})", "文本"
    if 名 == "检视":
        return f"zy_值文本({g.到值(*参[0])})", "文本"
    if 名 == "绝对值":
        代码, 型 = 参[0]
        if 型 == "小数":
            return f"fabs({代码})", "小数"
        return f"({代码} < 0 ? zy_整反({代码}) : ({代码}))", "整数"
    if 名 == "取整":
        return f"((int64_t)({参[0][0]}))", "整数"
    if 名 == "向下取整":
        return f"((int64_t)floor({参[0][0]}))", "整数"
    if 名 == "向上取整":
        return f"((int64_t)ceil({参[0][0]}))", "整数"
    if 名 == "四舍五入":
        代码 = 参[0][0]
        位 = 参[1][0] if len(参) > 1 else "0"
        return f"zy_四舍五入值({代码}, {位})", "小数"
    if 名 in ("范围", "区间"):
        if len(参) >= 3:
            return f"zy_区间步({参[0][0]}, {参[1][0]}, {参[2][0]})", "列表<整数>"
        if len(参) == 2:
            return f"zy_区间({参[0][0]}, {参[1][0]})", "列表<整数>"
        return f"zy_区间(0, {参[0][0]})", "列表<整数>"
    if 名 == "随机整数":
        return f"zy_随机整数({参[0][0]}, {参[1][0]})", "整数"
    if 名 == "随机小数":
        return f"zy_随机小数({参[0][0]}, {参[1][0]})", "小数"
    if 名 == "随机选择":
        return f"zy_随机选择({参[0][0]})", "任意"
    if 名 == "随机打乱":
        return f"zy_随机打乱({参[0][0]})", 参[0][1]
    if 名 == "元组":
        if not 参:
            return "zy_元组造(0, NULL)", "元组"
        代码, 型 = 参[0]
        if 型.startswith("列表"):
            return f"zy_列表转元组({代码})", "元组"
        if 型.startswith("元组"):
            return f"zy_元组复({代码})", "元组"
        if 型 == "文本":
            return f"zy_列表转元组(zy_文拆字({代码}))", "元组"
        raise 后端不支持(f"`元组` 收不了「{型}」，先转成列表")
    if 名 == "列表":
        if not 参:
            return "zy_列表新()", "列表"
        代码, 型 = 参[0]
        if 型.startswith("元组"):
            return f"zy_元组转列表({代码})", "列表"
        if 型.startswith("列表"):
            return f"zy_列表复({代码})", 型
        if 型 == "文本":
            return f"zy_文拆字({代码})", "列表<文本>"
        if 型.startswith("集合"):
            return f"zy_集合列({代码})", "列表"
        if 型.startswith("字典"):
            return f"zy_字典键({代码})", "列表"
        raise 后端不支持(f"`列表` 收不了「{型}」")
    if 名 == "字典":
        if not 参:
            return "zy_字典新()", "字典"
        代码, 型 = 参[0]
        if 型.startswith("字典"):
            return f"zy_字典复({代码})", 型
        raise 后端不支持(f"`字典` 收不了「{型}」")
    if 名 in ("带序号", "enumerate"):
        列码, 列型, 元 = 参[0][0], 参[0][1], g.元型(参[0][1])
        起 = 参[1][0] if len(参) > 1 else "0"
        return (f"zy_带序号({列码}, {起})"), f"列表<元组<整数，{元}>>"
    if 名 == "输入":
        提示 = 参[0][0] if 参 else '""'
        return f"zy_问行({提示})", "文本"
    if 名 == "读取行":
        return "zy_读行()", "文本"
    if 名 == "求和" and 参[0][1] == "整列":
        return f"zy_整列和({参[0][0]})", "整数"
    if 名 in ("最大值", "最大", "最小值", "最小"):
        型 = 参[0][1]
        元 = "整数" if 型 == "整列" else 元素型(型)
        码 = f"zy_最值({参[0][0]}, {1 if 名 in ('最大值', '最大') else 0})"
        # 元素型是具体的（整数/小数/文本）就把类型带出去，别退化成「任意」
        if 元 in ("整数", "小数", "文本", "布尔"):
            return g.取值到型(码, 元), 元
        return 码, "任意"
    if 名 == "求和":
        return f"zy_求和值({参[0][0]})", "任意"
    if 名 in ("平均值", "平均"):
        return f"zy_平均值({参[0][0]})", "小数"
    if 名 == "反转":
        if g.是整列(参[0][1]):
            return f"zy_整列后倒({参[0][0]})", "整列"
        return f"zy_列表倒({参[0][0]})", 参[0][1]
    if 名 == "是否空":
        代码, 型 = 参[0]
        if 型 == "文本":
            return f"(({代码})[0] == 0)", "布尔"
        if 型.startswith("列表"):
            return f"(({代码})->n == 0)", "布尔"
        if 型.startswith("字典"):
            return f"(({代码})->n == 0)", "布尔"
        if 型.startswith("元组"):
            return f"(({代码})->n == 0)", "布尔"
        raise 后端不支持(f"C 后端不会判「{型}」是否空")
    if 名 == "同一":
        return f"zy_同值({参值[0]}, {参值[1]})", "布尔"
    if 名 == "兜底":
        甲码, 甲型 = 参[0]
        if len(参) < 2:
            raise 后端不支持("`兜底` 要两个参数：可能为空的值 + 兜底值")
        兜码, 兜型 = 参[1]
        if 甲型 != "任意":
            return f"({甲码})", 甲型
        域 = {"整数": "i", "小数": "d", "布尔": "b", "文本": "s"}.get(兜型)
        if 域 is None:
            raise 后端不支持(
                f"`兜底` 的后备值要是 整数/小数/布尔/文本，这里是「{兜型}」")
        return (f"((({甲码}).kind == ZY_空 ? ({兜码}) : ({甲码}).{域}))", 兜型)
    raise _没这个内置函数(名)


列表增名 = {"追加", "后追加", "append", "添加", "加入", "push", "extend"}
列表弹名 = {"弹出", "pop"}


def 内置方法(名, 对象, 对象型, e, g):
    """列表 / 字典 / 文本 / 元组 的成员方法。"""
    参, 参值 = _参值表(g, e)

    if g.是整列(对象型):
        空 = "zy_值整(0)"
        if 名 in ("追加", "append", "添加", "加入", "push"):
            return (f"zy_整列加({对象}, {g.到型(参[0][0], 参[0][1], '整数')}), "
                    f"{空}"), "空"
        if 名 == "后追加":
            return (f"zy_整列后加({对象}, "
                    f"{g.到型(参[0][0], 参[0][1], '整数')})"), "整列"
        if 名 in ("插入", "insert"):
            return (f"zy_整列插({对象}, {g.到型(参[0][0], 参[0][1], '整数')}, "
                    f"{g.到型(参[1][0], 参[1][1], '整数')}), {空}"), "空"
        if 名 in ("清除", "清空", "clear"):
            return f"zy_整列清({对象}), {空}", "空"
        if 名 in ("反转", "reverse"):
            return f"zy_整列倒({对象}), {空}", "空"
        if 名 == "后反转":
            return f"zy_整列后倒({对象})", "整列"
        if 名 in ("排序", "sort"):
            倒序 = "1" if (参 and 参[0][1] == "布尔" and "真" in 参[0][0]) else "0"
            return f"zy_整列排({对象}, {倒序}), {空}", "空"
        if 名 == "后排序":
            倒序 = "1" if (参 and 参[0][1] == "布尔" and "真" in 参[0][0]) else "0"
            return f"zy_整列后排({对象}, {倒序})", "整列"
        if 名 in ("包含", "contains", "含"):
            return f"zy_整列含({对象}, {g.到型(参[0][0], 参[0][1], '整数')})", "布尔"
        if 名 in ("查找", "index"):
            return f"zy_整列查({对象}, {g.到型(参[0][0], 参[0][1], '整数')})", "整数"
        if 名 in ("计数", "count"):
            return f"zy_整列计({对象}, {g.到型(参[0][0], 参[0][1], '整数')})", "整数"
        if 名 in ("移除", "remove"):
            return (f"zy_整列删({对象}, {g.到型(参[0][0], 参[0][1], '整数')}), "
                    f"{空}"), "空"
        if 名 in ("弹出", "pop"):
            if 参:
                return (f"zy_整列弹({对象}, 1, "
                        f"{g.到型(参[0][0], 参[0][1], '整数')})"), "整数"
            return f"zy_整列弹({对象}, 0, 0)", "整数"
        if 名 in ("复制", "copy"):
            return f"zy_整列复({对象})", "整列"
        if 名 == "连接":
            隔 = 参[0][0] if 参 else '""'
            return f"zy_整列连文({对象}, {隔})", "文本"
        if 名 in ("长度", "len"):
            return f"(({对象})->n)", "整数"
        raise 后端不支持(f"C 后端不会对「整列」调 `{名}`")

    if 对象型.startswith("列表"):
        元素 = 元素型(对象型)
        if 名 in ("追加", "append", "添加", "加入", "push", "后追加"):
            return f"zy_列表增({对象}, {参值[0]}), zy_值整(0)", "空"
        if 名 == "扩展" or 名 == "extend":
            来 = 参[0][0]
            if 参[0][1] == "任意":
                来 = f'zy_任列({来}, "扩展")'      # 来自 `任意`（上级.全部()）
            return f"zy_列表扩({对象}, {来}), zy_值整(0)", "空"
        if 名 in 列表弹名:
            if 参:
                return f"zy_列表弹({对象}, 1, {参[0][0]})", "任意"
            return f"zy_列表弹({对象}, 0, 0)", "任意"
        if 名 in ("插入", "insert"):
            return (f"zy_列表插({对象}, {参[0][0]}, {参值[1]}), "
                    f"zy_值整(0)"), "空"
        if 名 in ("清除", "清空", "clear"):
            return f"zy_列表清({对象}), zy_值整(0)", "空"
        if 名 in ("反转", "reverse"):
            return f"zy_列表反({对象}), zy_值整(0)", "空"
        if 名 == "后反转":
            return f"zy_列表反({对象}), zy_值整(0)", "空"
        if 名 in ("排序", "sort"):
            if 参:
                return (f"zy_列表排({对象}, 0), zy_值整(0)"), "空"
            return f"zy_列表排({对象}, 0), zy_值整(0)", "空"
        if 名 == "后排序":
            return f"zy_列表排({对象}, 1), zy_值整(0)", "空"
        if 名 in ("包含", "contains"):
            return f"zy_列表含({对象}, {参值[0]})", "布尔"
        if 名 in ("查找", "index"):
            return f"zy_列表找({对象}, {参值[0]})", "整数"
        if 名 in ("计数", "count"):
            return f"zy_列表数({对象}, {参值[0]})", "整数"
        if 名 in ("移除", "remove"):
            return f"zy_列表移({对象}, {参值[0]}), zy_值整(0)", "空"
        if 名 in ("复制", "copy"):
            return f"zy_列表复({对象})", 对象型
        if 名 == "连接":
            隔 = 参[0][0] if 参 else '""'
            return f"zy_连接文({对象}, {隔})", "文本"
        if 名 in ("长度", "len"):
            return f"(({对象})->n)", "整数"
        raise 后端不支持(f"C 后端还没有列表方法 `{名}`")

    if 对象型 == "集合" or 对象型.startswith("集合<"):
        if 名 in ("增", "添加", "加", "加入", "add"):
            return f"zy_集合增({对象}, {参值[0]}), zy_值整(0)", "空"
        if 名 in ("含", "包含", "has"):
            return f"zy_集合含({对象}, {参值[0]})", "布尔"
        if 名 in ("移除", "删", "删除", "remove"):
            return f"zy_集合删({对象}, {参值[0]}), zy_值整(0)", "空"
        if 名 in ("清空", "清除", "clear"):
            return f"zy_字典清({对象}), zy_值整(0)", "空"
        if 名 in ("复制", "copy"):
            return f"zy_集合复({对象})", 对象型
        if 名 in ("长度", "len"):
            return f"(({对象})->n)", "整数"
        raise 后端不支持(f"C 后端还没有集合方法 `{名}`")

    if 对象型.startswith("字典"):
        内 = (对象型[3:-1] if 对象型.startswith("字典<")
              else "任意，任意").replace(",", "，")
        段 = 顶层切(内)
        键型 = 段[0] if len(段) > 1 else "任意"
        值型 = 段[-1] if len(段) > 1 else "任意"
        if 名 in ("键", "keys"):
            return f"zy_字典键({对象})", f"列表<{键型}>"
        if 名 in ("值", "values"):
            return f"zy_字典值({对象})", f"列表<{值型}>"
        if 名 in ("条目", "items"):
            return (f"zy_字典条目({对象})",
                    f"列表<元组<{键型}，{值型}>>")
        if 名 in ("含", "包含", "has"):
            return f"zy_字典含({对象}, {参值[0]})", "布尔"
        if 名 in ("移除", "删除", "remove"):
            return f"zy_字典删({对象}, {参值[0]}), zy_值整(0)", "空"
        if 名 in ("清除", "清空", "clear"):
            return f"zy_字典清({对象}), zy_值整(0)", "空"
        if 名 in ("复制", "copy"):
            return f"zy_字典复({对象})", 对象型
        if 名 in ("取值", "get"):
            默认 = 参值[1] if len(参值) > 1 else "zy_值整(0)"
            取 = f"zy_字典取值({对象}, {参值[0]}, {默认})"
            return g.取值到型(取, 值型), 值型
        if 名 in ("设置", "update"):
            if 参[0][1].startswith("字典"):
                return f"zy_字典并({对象}, {参[0][0]}), zy_值整(0)", "空"
            return f"zy_字典增({对象}, {参值[0]}, {参值[1]}), zy_值整(0)", "空"
        if 名 in ("长度", "len"):
            return f"(({对象})->n)", "整数"
        raise 后端不支持(f"C 后端还没有字典方法 `{名}`")

    if 对象型 == "文本":
        if 名 in ("长度", "len"):
            return f"zy_文长({对象})", "整数"
        if 名 in ("去空白", "strip"):
            return f"zy_文去空({对象}, 1, 1)", "文本"
        if 名 in ("去左空白", "lstrip"):
            return f"zy_文去空({对象}, 1, 0)", "文本"
        if 名 in ("去右空白", "rstrip"):
            return f"zy_文去空({对象}, 0, 1)", "文本"
        if 名 in ("分割", "split"):
            if not 参:
                return f"zy_文分割空白({对象})", "列表<文本>"
            return f"zy_文分割({对象}, {参[0][0]})", "列表<文本>"
        if 名 in ("分割行", "splitlines"):
            return f"zy_文分割行({对象})", "列表<文本>"
        if 名 in ("替换", "replace"):
            return f"zy_文替({对象}, {参[0][0]}, {参[1][0]})", "文本"
        if 名 in ("查找", "find", "index"):
            return f"zy_文找({对象}, {参[0][0]})", "整数"
        if 名 in ("包含", "contains"):
            return f"zy_文含({对象}, {参[0][0]})", "布尔"
        if 名 in ("开头", "startswith"):
            return f"zy_文头({对象}, {参[0][0]})", "布尔"
        if 名 in ("结尾", "endswith"):
            return f"zy_文尾({对象}, {参[0][0]})", "布尔"
        if 名 in ("重复", "repeat"):
            return f"zy_文复({对象}, {参[0][0]})", "文本"
        if 名 in ("补齐", "ljust", "rjust"):
            宽 = 参[0][0] if 参 else "0"
            填 = 参[1][0] if len(参) > 1 else '" "'
            if 名 == "ljust":
                右 = "0"
            elif 名 == "rjust":
                右 = "1"
            elif len(参) > 2 and e.参数[2].种类 == "常量":
                右 = "0" if e.参数[2].值 == "左" else "1"
            else:
                右 = "1"
            return f"zy_文补({对象}, {宽}, {填}, {右})", "文本"
        if 名 in ("大写", "upper"):
            return f"zy_文大小({对象}, 1)", "文本"
        if 名 in ("小写", "lower"):
            return f"zy_文大小({对象}, 0)", "文本"
        raise 后端不支持(f"C 后端还没有文本方法 `{名}`")

    if 对象型.startswith("元组"):
        内 = 对象型[3:-1] if 对象型.startswith("元组<") else ""
        元 = 顶层切(内) if 内 else []
        if 名 in ("长度", "len"):
            return f"(({对象})->n)", "整数"
        if 名 in ("查找", "index"):
            return f"zy_元组找({对象}, {参值[0]})", "整数"
        raise 后端不支持(f"C 后端还没有元组方法 `{名}`")

    if 对象型 == "请求":
        if 名 in ("路径", "path"):
            return f"zy_网路径({对象})", "文本"
        if 名 in ("方法", "method"):
            return f"zy_网方法({对象})", "文本"
        if 名 in ("查询", "query"):
            if not 参:
                raise 后端不支持("`查询` 要写参数：请.查询(\"名字\")")
            return f"zy_网查({对象}, {g.到文(参[0][0], 参[0][1])})", "文本"
        if 名 in ("头", "header"):
            if not 参:
                raise 后端不支持("`头` 要写参数：请.头(\"User-Agent\")")
            return f"zy_网头({对象}, {g.到文(参[0][0], 参[0][1])})", "文本"
        if 名 in ("正文", "体", "body"):
            return f"zy_网体({对象})", "文本"
        if 名 == "体长":
            return f"zy_网体长({对象})", "整数"
        if 名 == "回":
            if len(参) < 2:
                raise 后端不支持("`回` 要写 `请.回(状态, 类型, 正文)` 三个参数")
            正文 = (g.到文(参[2][0], 参[2][1]) if len(参) > 2 else '""')
            类型 = g.到文(参[1][0], 参[1][1]) if len(参) > 1 else '""'
            return (f"zy_网回({对象}, (int){g.到型(参[0][0], 参[0][1], '整数')}, "
                    f"{类型}, {正文}), zy_值整(0)"), "空"
        if 名 in ("回文本", "回文"):
            return (f"zy_网回文({对象}, {g.到文(参[0][0], 参[0][1])}), "
                    f"zy_值整(0)"), "空"
        if 名 == "回页面":
            return (f"zy_网回页({对象}, {g.到文(参[0][0], 参[0][1])}), "
                    f"zy_值整(0)"), "空"
        if 名 == "回JSON":
            值码 = g.到值(参[0][0], 参[0][1])
            return (f"zy_网回JSON({对象}, {值码}), zy_值整(0)"), "空"
        if 名 == "回文件":
            return (f"zy_网回文件({对象}, {g.到文(参[0][0], 参[0][1])}), "
                    f"zy_值整(0)"), "空"
        if 名 == "回静态文件":
            if not 参:
                raise 后端不支持("`回静态文件` 要写 `请.回静态文件(相对路径, \"根目录\")`")
            根 = g.到文(参[1][0], 参[1][1]) if len(参) > 1 else '""'
            return (f"zy_网回静态文件({对象}, {g.到文(参[0][0], 参[0][1])}, {根}), "
                    f"zy_值整(0)"), "空"
        if 名 in ("关闭", "close"):
            return f"zy_网关套({对象}), zy_值整(0)", "空"
        raise 后端不支持(f"C 后端还没有请求方法 `{名}`（可用：路径 方法 查询 头 "
                        f"正文 体长 回 回文本 回页面 回JSON 回文件 回静态文件 关闭）")

    if 对象型 == "任意":
        号 = 任意成员号(名)
        if 号 is not None:
            if 参:
                参码 = "(zy_值[]){" + ", ".join(
                    g.到值(x[0], x[1]) for x in 参) + "}"
            else:
                参码 = "NULL"
            return (f"zy_任调({对象}, {号}, {参码}, {len(参)})", "任意")
        raise 后端不支持(
            "`任意` 上的 `" + 名 + "` 没有运行期分派。"
            "这个值进过列表或字典，C 后端只知道它是「任意」，不知道它到底是什么。"
            "两条路：① 给变量标类型（如 `表：字典<文本，整数> = 取到的`）走静态快路径；"
            "② 去掉 `构建工程` 交给解释器跑，结果一样，只是慢一些。"
            "已接的分派：长度 条目 键 值 含 取值 取 追加 分割 替换 开头 结尾 "
            "去空白 大写 小写 查找 复制 移除 清空 设置 拼接"
            "去空白 大写 小写 查找 复制 移除 清空 设置 拼接")

    raise 后端不支持(f"C 后端不会对「{对象型!r}」调 `{名}`")



# ---------------------------------------------------------------- 入口


def 生成(树, 文件="<未知>", 源码="", 精确行号=False):
    return 生成器(树, 文件, 源码, 精确行号=精确行号).生成()


def _清旧构建临时():
    r"""把一天前的 `zy_build_*` 临时目录扫掉。

    编译失败时会故意留着临时 .c 给人复现，但留多了就是垃圾，所以每次构建
    顺手清一遍超过 24 小时的（正在被别的进程用的删不掉就跳过，无所谓）。
    """
    import glob as _glob
    import shutil as _shutil
    import tempfile as _tempfile
    import time as _time
    底 = _tempfile.gettempdir()
    界 = _time.time() - 24 * 3600
    for 路 in _glob.glob(os.path.join(底, "zy_build_*")):
        try:
            if os.path.isdir(路) and os.path.getmtime(路) < 界:
                _shutil.rmtree(路, ignore_errors=True)
        except OSError:
            pass


def 构建(树, 文件="<未知>", 源码="", 输出=None, 调试=False,
         允许溢出=False, 资源=None, 无控制台=False,
         激进=False, 优化=None, 严格限制=False, 留汇编=False,
         精确行号=False):
    gcc = 找编译器()
    if gcc is None:
        提示 = {
            "nt": "装一个 MinGW-w64（推荐 MSYS2，装完 pacman -S mingw-w64-ucrt-x86_64-gcc），"
                  "然后双击工作树里的 一键配置.bat —— 它会自己把 gcc 找出来写进启动脚本，"
                  "不用你手动配 PATH；也可以跑 幼雅 环境 --修。",
            "darwin": "终端跑 `xcode-select --install` 装上 clang",
        }.get(os.name if os.name == "nt" else
              ("darwin" if sys.platform == "darwin" else "linux"),
              "用包管理器装 gcc：Debian/Ubuntu 上 `sudo apt install build-essential`，"
              "装完跑一次 幼雅 环境 --修")
        raise 后端不支持("没找到 C 编译器（cc / gcc / clang 都没有）。" + 提示)

    码 = 生成(树, 文件, 源码, 精确行号=精确行号)
    if 输出:
        基 = 输出[:-4] if 输出.lower().endswith(".exe") else 输出
    else:
        基 = os.path.splitext(文件)[0]
    C文件 = 基 + ".c"
    可执行 = 基 + (".exe" if os.name == "nt" else "")
    _父 = os.path.dirname(C文件)
    if _父 and not os.path.isdir(_父):
        os.makedirs(_父, exist_ok=True)      # --输出 指到还不存在的子目录
    with open(C文件, "w", encoding="utf-8", newline="\n") as f:
        f.write(码)

    import tempfile
    _清旧构建临时()
    目 = tempfile.mkdtemp(prefix="zy_build_")
    临基 = os.path.join(目, "zy")
    临C = 临基 + ".c"
    临exe = 临基 + (".exe" if os.name == "nt" else "")
    with open(临C, "w", encoding="utf-8", newline="\n") as f:
        f.write(码)
    # 优化档：`构建工程` 是要速度的文件，默认就上 -O3；
    # --激进 再加机器指令集、LTO、循环展开——只在本机跑才建议用。
    if not 优化:
        档 = ["-O3"] if getattr(树, "构建工程", False) else ["-O2"]
    elif isinstance(优化, str):
        档 = [优化]
    else:
        档 = list(优化)
    # 0.12.44：`优化` 是外部传进来的字符串，直接拼进 gcc 命令等于让人往命令行里
    # 塞 `-o /etc/xxx` 这类东西。这里只放行编译器档位/常见调优前缀，别的一律报错。
    档 = _核优化档(档)
    if 调试:
        档 = 档 + ["-g"]          # --调试 / -g：留着符号，gdb 能对着源码断点
    if 激进:
        档 = ["-O3", "-march=native", "-flto", "-funroll-loops",
              "-fomit-frame-pointer"]
    参数 = [gcc] + 档 + ["-o", 临exe, 临C, "-lm"]
    if "_ZY_图像" in 码:
        参数.append("-lz")           # 图像模块要 zlib（PNG 的 DEFLATE）
    if "_ZY_网络" in 码 and os.name == "nt":
        参数.append("-lws2_32")      # Windows 的套接字在 winsock2 里
    if "_ZY_线程" in 码 and os.name != "nt":
        参数.append("-pthread")      # `并行 遍历` 要 pthread
    if 资源 and os.path.isfile(资源):
        参数.append(资源)          # windres 编出来的图标 / 版本信息
    if 无控制台 and os.name == "nt":
        参数.append("-mwindows")
    if 严格限制:
        参数.append("-DZY_严格限制=1")
    if not 允许溢出:
        参数.append("-DZY_溢出允许=0")
    else:
        参数.append("-DZY_溢出允许=1")
    if 留汇编:
        # 把编译器真正吐出的汇编留下来（想看「C 到底编成什么」时用）
        汇参 = [gcc] + 档 + ["-S", "-o", 基 + ".s", 临C, "-lm"]
        if 严格限制:
            汇参.append("-DZY_严格限制=1")
        汇参.append("-DZY_溢出允许=%d" % (1 if 允许溢出 else 0))
        subprocess.run(汇参, capture_output=True, text=True, encoding="utf-8")
    r = subprocess.run(参数, capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if r.returncode != 0:
        # 0.12.44：以前先把临时 .c 删掉、再在报错里把这个已经不存在的路径打出来，
        # 用户照着去找什么都没有。现在临时文件留着（本来就写在 .c 旁边的
        # `zyc_sources` 目录里也不一样——那是给人看的），清理交给 finally。
        痕迹 = 临C
        raise 后端不支持("gcc 编译失败（临时文件没删：" + 痕迹 + "，可直接拿它复现）：\n"
                         + (r.stderr or r.stdout))
    if not os.path.exists(临exe):
        raise 后端不支持("gcc 说成功了，却没生成可执行文件：" + 临exe)
    try:
        os.replace(临exe, 可执行)
    except OSError:
        # 临时目录在 /tmp、目标在别的挂载点时，跨设备 rename 会 EXDEV（Linux 常见）
        import shutil as _shutil
        _shutil.move(临exe, 可执行)
    try:
        os.remove(临C)
        os.rmdir(目)
    except OSError:
        pass
    return 可执行, C文件, gcc


def _归类表C():
    """把 错误.py 的 码条目 / 码段 直接生成成 C 表。

    为什么不在 运行时C.py 里手抄一份：报错归类最容易「两边慢慢走偏」，
    抄一次改一次就分叉了。这里让 C 后端在构建时从 Python 端同一张表生成，
    解释器改关键词、C 侧下次构建自动跟上。
    """
    from .错误 import 码条目, 码段
    最宽 = max((len(词们) for _码, _类, 词们, _ in 码条目), default=0)
    行 = [
        "/* 错误码归类表：由 zwyy/错误.py 的 码条目 生成，构建时自动重算，别手改 */",
        "typedef struct { const char *码; const char *类; const char *词[%d]; } zy_码项;"
        % max(1, 最宽),
        "static const char *zy_码段(const char *类别) {",
        '    if (!strcmp(类别, "词法错误")) return "ZY1000";',
        '    if (!strcmp(类别, "语法错误")) return "ZY2000";',
        '    if (!strcmp(类别, "类型错误")) return "ZY3000";',
        '    if (!strcmp(类别, "名称错误")) return "ZY3100";',
        '    if (!strcmp(类别, "导入错误")) return "ZY4000";',
        '    if (!strcmp(类别, "运行错误")) return "ZY5000";',
        '    if (!strcmp(类别, "断言失败")) return "ZY5500";',
        '    if (!strcmp(类别, "未实现")) return "ZY6000";',
        '    return "ZY9000";',
        "}",
        "",
        "static int zy_码命中(const zy_码项 *项, const char *文) {",
        "    for (int i = 0; i < %d && 项->词[i]; i++)" % max(1, 最宽),
        "        if (strstr(文, 项->词[i])) return 1;",
        "    return 0;",
        "}",
        "",
        "static const zy_码项 zy_码表[] = {",
    ]
    for 码, 类, 词们, _说明 in 码条目:
        词 = ", ".join(C串(w) for w in 词们) or "NULL"
        行.append('    {%s, %s, {%s}},   /* %s */' % (C串(码), C串(类), 词, 类))
    行.append("};")
    行.append("")
    行.append("static const char *zy_归类码(const char *类型名, const char *描述) {")
    行.append("    const int 项数 = (int)(sizeof zy_码表 / sizeof zy_码表[0]);")
    行.append("    for (int i = 0; i < 项数; i++)")
    行.append("        if (!strcmp(zy_码表[i].类, 类型名) && zy_码命中(&zy_码表[i], 描述))")
    行.append("            return zy_码表[i].码;")
    行.append("    /* 跨类可抢：只有关键词够具体的几个码才允许跨类别 */")
    行.append("    static const char *可抢[] = {%s, NULL};"
             % ", ".join(C串(c) for c in ("ZY3101", "ZY3102", "ZY3002")))
    行.append("    for (int i = 0; i < 项数; i++) {")
    行.append("        if (!strcmp(zy_码表[i].类, 类型名) || !zy_码命中(&zy_码表[i], 描述)) continue;")
    行.append("        for (int k = 0; 可抢[k]; k++)")
    行.append("            if (!strcmp(zy_码表[i].码, 可抢[k])) return zy_码表[i].码;")
    行.append("    }")
    行.append("    return zy_码段(类型名);")
    行.append("}")
    行.append("")
    return "\n".join(行)


def 整数字面C(值):
    """整数常量落成 C 表达式。

    - `-9223372036854775808`（INT64_MIN）在 C 里写不出来：C 会把 `-9223372036854775808`
      读成「对 9223372036854775808 取负」，而那个正数已经溢出，字面量本身是 unsigned。
      所以拆成 `(-9223372036854775807 - 1)`。
    - 超出 int64 范围的字面量（比如 `显示 9223372036854775808`）在解释器里是**运行期**
      报「整数溢出：超出 64 位整数的范围」；这里生成同一句运行期检查，而不是构建期拒绝，
      否则同一份源码在两套引擎上的可运行性不一样。
    """
    if 值 == -(2 ** 63):
        return "(-9223372036854775807 - 1)"
    if -(2 ** 63) <= 值 <= 2 ** 63 - 1:
        return str(值)
    return f"zy_整超({C串(str(值))})"
