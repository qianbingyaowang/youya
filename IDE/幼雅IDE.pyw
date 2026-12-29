# -*- coding: utf-8 -*-
"""幼雅 IDE —— 幼雅（.zwyy）的桌面编辑器。

纯 tkinter，零第三方依赖。双击就能写代码：
    F5      运行（解释器，改完不用存盘，跑的是编辑器里的内容）
    Ctrl+B  构建原生程序（C 后端 + gcc -O2）并运行
    F6      语法 + 类型检查
    Ctrl+S  保存   Ctrl+O 打开   Ctrl+F 查找   Ctrl+/ 注释切换
"""

import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox

根目录 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
启动器 = os.path.join(根目录, "幼雅.py")
示例目录 = os.path.join(根目录, "示例")
文档目录 = os.path.join(根目录, "文档")
配置路径 = os.path.join(根目录, "IDE", "配置.json")
可执行后缀 = ".exe" if os.name == "nt" else ""


def _幼雅命令(*参数):
    """起子进程跑幼雅：带 `-u` 强制不缓冲，IDE 才能边跑边一条条显示。"""
    return [sys.executable, "-u", 启动器, *参数]


def _词字符(字):
    return bool(re.match(r"[0-9A-Za-z_\u4e00-\u9fff]", 字 or " "))


def _逐字命中(文, 词, 区分大小写=True, 全词=False):
    """普通查找：返回所有命中起点（偏移）。全词=前后都得是词边界，abc 不匹配 abcd。"""
    if not 词:
        return []
    针 = 词 if 区分大小写 else 词.lower()
    料 = 文 if 区分大小写 else 文.lower()
    出, 起 = [], 0
    while True:
        偏 = 料.find(针, 起)
        if 偏 < 0:
            return 出
        if 全词:
            前 = 文[偏 - 1] if 偏 > 0 else ""
            后 = 文[偏 + len(词)] if 偏 + len(词) < len(文) else ""
            if _词字符(前) or _词字符(后):
                起 = 偏 + 1
                continue
        出.append(偏)
        起 = 偏 + len(词)


def _找定义位置(全文, 词, 当前偏移):
    """在本文件里找「词」的定义行：先往上找最近一处，找不到就往下第一处。"""
    if not 词:
        return None
    名 = re.escape(词)
    尾 = r"(?![0-9A-Za-z_\u4e00-\u9fff])"
    模式 = re.compile(
        r"^[ \t]*(?:类|结构|枚举|函数|方法|局函数|定义|常量)[ \t]+" + 名 + 尾 + r"|"
        r"^[ \t]*[A-Za-z\u4e00-\u9fff_][^\s#]*[ \t]+" + 名 + r"[ \t]*[:=][ \t]|"
        r"^[ \t]*" + 名 + r"[ \t]*[:=][ \t]", re.M)
    命中 = [m.start() for m in 模式.finditer(全文) if m.start() != 当前偏移]
    if not 命中:
        return None
    上 = [p for p in 命中 if p < 当前偏移]
    return 上[-1] if 上 else 命中[0]


def _解码(原字节):
    """把文件字节读成 (文本, 编码名, 换行风格)。UTF-8(BOM) → UTF-8 → GBK，全不行就带替换读。"""
    for 试, 名 in (("utf-8-sig", "UTF-8"), ("utf-8", "UTF-8"), ("gbk", "GBK")):
        try:
            return 原字节.decode(试).replace("\r\n", "\n").replace("\r", "\n"), 名, \
                   ("CRLF" if b"\r\n" in 原字节[:4096] else "LF")
        except UnicodeDecodeError:
            continue
    return 原字节.decode("utf-8", errors="replace").replace("\r\n", "\n"), "UTF-8", "LF"


def _打开系统(路径):
    """用系统默认程序打开文件 / 目录，三平台都走通。"""
    if os.name == "nt":
        os.startfile(路径)                          # noqa: S606
        return
    if sys.platform == "darwin":
        subprocess.Popen(["open", 路径])
        return
    subprocess.Popen(["xdg-open", 路径])

# ---------------------------------------------------------------- 主题（0.11.0）
# 每套主题给的是同一组键，`色` 是「当前这套」的活字典：切换时原地清空再灌新值，
# 所以文件里所有 色["…"] 的写法一行都不用改。
_黑底 = {
    "背景": "#1e1e1e", "前景": "#d4d4d4", "工具栏": "#252526", "边框": "#3c3c3c",
    "行号": "#858585", "行号当前": "#c6c6c6", "注释": "#6a9955", "文本": "#ce9178",
    "数字": "#b5cea8", "关键字": "#569cd6", "类型": "#4ec9b0", "内置": "#dcdcaa",
    "桥": "#c586c0", "当前行": "#2a2a2a", "py底": "#191f2b", "c底": "#1b2016",
    "c关键字": "#c586c0", "错误行": "#3a2020", "错误号": "#ff8080", "选中": "#264f78",
    "命中": "#613214", "当前命中": "#9e6a03", "面板": "#181818", "面板行": "#cfcfcf",
    "成功": "#4ec9b0", "失败": "#f48771", "标题": "#569cd6", "提示": "#d7ba7d",
    "菜单底": "#252526", "菜单字": "#cccccc", "状态栏": "#007acc",
    "钮": "#0e639c", "钮亮": "#1177bb", "钮字": "#ffffff", "括号": "#ffd700",
    "缩进线": "#2f2f2f", "书签": "#c586c0",
}

主题表 = {
    "黑": dict(_黑底),
    "白": {
        "背景": "#ffffff", "前景": "#1f1f1f", "工具栏": "#f3f3f3", "边框": "#d0d0d0",
        "行号": "#a0a0a0", "行号当前": "#303030", "注释": "#008000", "文本": "#a31515",
        "数字": "#098658", "关键字": "#0000ff", "类型": "#267f99", "内置": "#795e26",
        "桥": "#af00db", "当前行": "#eef5ff", "py底": "#f4f8ff", "c底": "#f6fff2",
        "c关键字": "#af00db", "错误行": "#ffe5e5", "错误号": "#cc0000", "选中": "#add6ff",
        "命中": "#ffe9a8", "当前命中": "#ffd24a", "面板": "#f7f7f7", "面板行": "#303030",
        "成功": "#107c10", "失败": "#c42b1c", "标题": "#0b63b5", "提示": "#8a6d00",
        "菜单底": "#f3f3f3", "菜单字": "#1f1f1f", "状态栏": "#0b63b5",
        "钮": "#0b63b5", "钮亮": "#1a7fd4", "钮字": "#ffffff", "括号": "#b8860b",
        "缩进线": "#e4e4e4", "书签": "#af00db",
    },
    "宣纸": {
        "背景": "#f7f1e1", "前景": "#3a3226", "工具栏": "#ece1c9", "边框": "#d8caac",
        "行号": "#b3a48a", "行号当前": "#6b5c42", "注释": "#8a7a55", "文本": "#8b3a1e",
        "数字": "#4c6b3c", "关键字": "#6b4b8a", "类型": "#2f6b6b", "内置": "#8a6a1e",
        "桥": "#a04a80", "当前行": "#efe3c4", "py底": "#f3eddb", "c底": "#f2eddd",
        "c关键字": "#a04a80", "错误行": "#f0d6cc", "错误号": "#a3301e", "选中": "#e3d3b0",
        "命中": "#ead9a8", "当前命中": "#dcc27a", "面板": "#efe6d2", "面板行": "#3a3226",
        "成功": "#3f6b3f", "失败": "#a3301e", "标题": "#6b4b8a", "提示": "#8a6a1e",
        "菜单底": "#ece1c9", "菜单字": "#3a3226", "状态栏": "#8a6a1e",
        "钮": "#8a6a1e", "钮亮": "#a8842c", "钮字": "#fffaf0", "括号": "#a3301e",
        "缩进线": "#e6dcc4", "书签": "#a04a80",
    },
    "深蓝": {
        "背景": "#0f1b2b", "前景": "#cfe3ff", "工具栏": "#132539", "边框": "#1f3b57",
        "行号": "#5c7f9e", "行号当前": "#a9c9e8", "注释": "#5f8fa0", "文本": "#e8b57a",
        "数字": "#8fd6a8", "关键字": "#5fa8ff", "类型": "#4fd6c9", "内置": "#ffe08a",
        "桥": "#c08cf0", "当前行": "#18293c", "py底": "#0d2038", "c底": "#102a24",
        "c关键字": "#c08cf0", "错误行": "#3b1f28", "错误号": "#ff8fa3", "选中": "#1f4f7a",
        "命中": "#4a3c10", "当前命中": "#7a6114", "面板": "#0b1522", "面板行": "#c2d6ea",
        "成功": "#4fd6a0", "失败": "#ff7b85", "标题": "#5fa8ff", "提示": "#e0c777",
        "菜单底": "#132539", "菜单字": "#cfe3ff", "状态栏": "#1f5f8f",
        "钮": "#1f5f8f", "钮亮": "#2a76ad", "钮字": "#ffffff", "括号": "#ffd700",
        "缩进线": "#16283a", "书签": "#c08cf0",
    },
    "护眼绿": {
        "背景": "#c7edcc", "前景": "#1f2f24", "工具栏": "#b3e0bb", "边框": "#9ccc9f",
        "行号": "#5f8f6a", "行号当前": "#26402c", "注释": "#4a7c59", "文本": "#8b3a1e",
        "数字": "#1f5c3a", "关键字": "#1a5276", "类型": "#0f6b5c", "内置": "#6b4b00",
        "桥": "#7a3060", "当前行": "#d9f2de", "py底": "#dcefe6", "c底": "#e2f0dd",
        "c关键字": "#7a3060", "错误行": "#f0d0c8", "错误号": "#a3301e", "选中": "#a5d6ac",
        "命中": "#ffe08a", "当前命中": "#f5c542", "面板": "#b9e2c0", "面板行": "#1f3326",
        "成功": "#1f6b33", "失败": "#a3301e", "标题": "#1a5276", "提示": "#6b4b00",
        "菜单底": "#b3e0bb", "菜单字": "#1f2f24", "状态栏": "#1f6b33",
        "钮": "#1f6b33", "钮亮": "#2a8a44", "钮字": "#ffffff", "括号": "#a3301e",
        "缩进线": "#b0d8b6", "书签": "#7a3060",
    },
    "高对比": {
        "背景": "#000000", "前景": "#ffffff", "工具栏": "#101010", "边框": "#666666",
        "行号": "#888888", "行号当前": "#ffffff", "注释": "#a8a8a8", "文本": "#ffe066",
        "数字": "#00ff88", "关键字": "#00e5ff", "类型": "#ff7ae5", "内置": "#ffff66",
        "桥": "#ff9cff", "当前行": "#1a1a1a", "py底": "#001018", "c底": "#001a00",
        "c关键字": "#ff9cff", "错误行": "#3a0000", "错误号": "#ff5050", "选中": "#004080",
        "命中": "#555500", "当前命中": "#888800", "面板": "#0a0a0a", "面板行": "#ffffff",
        "成功": "#00ff66", "失败": "#ff5050", "标题": "#00e5ff", "提示": "#ffe066",
        "菜单底": "#101010", "菜单字": "#ffffff", "状态栏": "#00306b",
        "钮": "#00306b", "钮亮": "#0055a8", "钮字": "#ffffff", "括号": "#ff5050",
        "缩进线": "#2a2a2a", "书签": "#ff9cff",
    },
}

主题名们 = ["黑", "白", "宣纸", "深蓝", "护眼绿", "高对比"]

色 = dict(主题表["黑"])


def 取主题(名):
    """给一个主题的完整配色（认不出来的名字退回「黑」）。"""
    return dict(主题表.get(名) or 主题表["黑"])

关键字 = frozenset("""
下一位 不可变 与 且 中 中断 产出 从 以及 任意 作为 使用 假 停止 再若 写入 函数 则 匹配
协议 取 只读 否则 声明 预声明 特殊声明 构建工程 如果 定义 导入 导出 属于 属性 常 常量 并且 延迟 循环 情形 成员 或
或者 打印 扩展 抛出 断言 新 是 显示 最后 最终 构建 构造 枚举 每个 测试 父类 真 私有 空
符合 类 纯 继承 继续 编译期 自身 设 试错 跳出 跳过 输出 返回 遍历 重写 重抛 错误返回
静态 非 帮助 汇编 内联 热 冷 非零 偶 奇 无符号 紧凑 不越界 不重叠 并行
""".split())

类型名 = frozenset("""
整数 小数 文本 布尔 列表 字典 集合 元组 任意 空 错误 函数 模块 类 枚举 协议 实例 可空
""".split())

内置名 = frozenset("""
输入 输入整数 输入小数 输入是否 长度 类型 整数 小数 文本 布尔 试转整数 试转小数 绝对值
取整 向下取整 向上取整 四舍五入 最小 最大 求和 平均 并行求和 并行最大 并行最小 列表 元组 字典 集合 区间 带序号 映射
筛选 归约 排序 反转 连接 是否空 同一 兜底 检视 断言 退出 完成 时间 文件 数学 随机 系统
编码 正则 界面 网络 并发 数据库 服务 图像 声音 智能
""".split())

py关键字 = frozenset("""
and as assert async await break class continue def del elif else except False finally for from
global if import in is lambda None nonlocal not or pass raise return True try while with yield
self print len range int float str list dict set tuple open
""".split())

令牌 = re.compile(
    r'(?P<注释>#.*)'
    r'|(?P<文本>"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\')'
    r'|(?P<数字>\d+(?:\.\d+)?)'
    r'|(?P<词>[A-Za-z_\u4e00-\u9fff][A-Za-z0-9_\u4e00-\u9fff]*)'
)

# 桥指令（0.9.1）：导入幼雅 / 导出幼雅，整段一个颜色，别被拆成「导入」+「幼雅」
桥指令 = re.compile(r'(?<![\w\u4e00-\u9fff])(?:导入幼雅|导出幼雅)(?![\w\u4e00-\u9fff])')

# `声明` + `c … end` 里的 C（0.9.2）：只做「看着舒服」的粗着色，不当解析器
c关键字 = frozenset("""
auto break case char const continue default do double else enum extern float for goto
if inline int long register restrict return short signed sizeof static struct switch
typedef union unsigned void volatile while include define ifdef ifndef endif pragma
printf fprintf sprintf snprintf malloc free memcpy memset strlen strcmp strcpy
int64_t uint64_t size_t bool true false NULL
""".split())

c令牌 = re.compile(
    r'(?P<注释>//.*|/\*.*?\*/)'
    r'|(?P<文本>"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\')'
    r'|(?P<数字>\d+(?:\.\d+)?[fFlLuU]*)'
    r'|(?P<词>[A-Za-z_][A-Za-z0-9_]*)'
)

模板 = '''# 幼雅程序 · F5 运行 · Ctrl+B 构建原生程序
显示 "你好，幼雅！"

数字们 = [3, 1, 4, 1, 5, 9, 2, 6]
显示 "排序后：{排序(数字们)}"
显示 "合计：{求和(数字们)}"
'''


def 读版本():
    try:
        with open(os.path.join(根目录, "zwyy", "__init__.py"), encoding="utf-8") as f:
            m = re.search(r'版本\s*=\s*"([^"]+)"', f.read())
            return m.group(1) if m else "?"
    except OSError:
        return "?"


默认设置 = {
    "主题": "黑",
    "字号": 12,
    "字体": "Consolas",
    "缩进宽": 4,
    "Tab转空格": True,
    "自动换行": False,
    "显示行号": True,
    "当前行高亮": True,
    "工具栏": True,
    "工具栏图标": False,          # 默认不要图标，用户自己在设置里开
    "迷你地图": False,
    "括号匹配": True,
    "自动配对": True,
    "缩进线": False,
    "保存去尾空格": True,
    "保存备份": True,             # 覆盖已有文件前，先留一份 .bak
    "自动保存草稿": True,         # 每 60 秒把没存的内容写一份草稿，崩了/断电还能捞回来
    "全词匹配": False,            # 查找默认不要求全词
    "状态栏字数": True,
    "大纲": False,                # 左侧大纲视图，默认收起
    "补全": True,                 # 关键词补全（拼音/中文前缀）
    "补全权重": {},               # 实际用过的次数，越用越靠前
    "最近文件": [],
}

# 大纲视图认这些声明（行首，允许缩进）
大纲模式 = [
    (re.compile(r"^(?P<缩>\s*)(?:函数|方法|局函数)\s+(?P<名>[^\s（(：:=]+)"), "函数"),
    (re.compile(r"^(?P<缩>\s*)类\s+(?P<名>[^\s（(：:=]+)"), "类"),
    (re.compile(r"^(?P<缩>\s*)协议\s+(?P<名>[^\s（(：:=]+)"), "协议"),
    (re.compile(r"^(?P<缩>\s*)枚举\s+(?P<名>[^\s（(：:=]+)"), "枚举"),
    (re.compile(r"^(?P<缩>\s*)常量\s+(?P<名>[^\s=＝：:]+)"), "常量"),
    (re.compile(r"^(?P<缩>\s*)常\s+(?P<名>[^\s=＝：:]+)"), "常量"),
    (re.compile(r"^(?P<缩>\s*)声明\s+(?P<名>\S+)"), "桥"),
]

# ---------------------------------------------------------------- 关键词补全（0.12.1）
# 词库由 tools\生成补全表.py 从 关键字集 + 帮助 表生成：一条是
# [名字, 全拼, 首字母, 类别, 权重]；拼音只在生成时算，运行时不依赖 pypinyin。
补全表路径 = os.path.join(根目录, "IDE", "补全表.json")
补全露几行 = 4                       # 弹层最多露 4 行，多的滚
补全词形 = re.compile(r"[A-Za-z\u3400-\u9fff]+$")
补全模块头 = re.compile(r"([A-Za-z\u3400-\u9fff]+)\.$")
补全导航键 = ("Down", "Up", "Prior", "Next", "Return", "Tab", "Escape")


def 混色(甲, 乙, 比=0.5):
    """把两个 #rrggbb 按比例混一下（比=0 全是乙，1 全是甲）。"""
    try:
        甲 = 甲.lstrip("#"); 乙 = 乙.lstrip("#")
        a = [int(甲[i:i + 2], 16) for i in (0, 2, 4)]
        b = [int(乙[i:i + 2], 16) for i in (0, 2, 4)]
        return "#%02x%02x%02x" % tuple(int(a[i] * 比 + b[i] * (1 - 比)) for i in range(3))
    except (ValueError, IndexError):
        return 甲


class 细滚动条(tk.Canvas):
    """自己画的细滚动条：Windows 原生滚动条不认颜色，深浅主题下会很扎眼。"""

    def __init__(self, 父, 方向="竖", 命令=None, 粗细=12, 底=None, **kw):
        self.方向 = 方向
        self.命令 = 命令
        self._首, self._末 = 0.0, 1.0
        底 = 底 or 色["背景"]
        if 方向 == "竖":
            super().__init__(父, width=粗细, bd=0, highlightthickness=0,
                             bg=底, cursor="arrow", **kw)
        else:
            super().__init__(父, height=粗细, bd=0, highlightthickness=0,
                             bg=底, cursor="arrow", **kw)
        self.bind("<Configure>", lambda e: self._画())
        self.bind("<Button-1>", self._按)
        self.bind("<B1-Motion>", self._按)
        self.bind("<Button-4>", lambda e: self._滚(-1))
        self.bind("<Button-5>", lambda e: self._滚(1))

    # Text 的 yscrollcommand/xscrollcommand 会调 set(首, 末)
    def set(self, 首, 末):
        try:
            self._首, self._末 = float(首), float(末)
        except (TypeError, ValueError):
            return
        self._画()

    def _画(self):
        self.delete("all")
        if self._末 - self._首 >= 0.999:      # 全都看得见，不画滑块（比原生的干净）
            return
        粗 = int(self.cget("width" if self.方向 == "竖" else "height") or 12)
        竖 = self.方向 == "竖"
        长 = max(1, self.winfo_height() if 竖 else self.winfo_width())
        起 = int(self._首 * 长)
        止 = int(self._末 * 长)
        if 止 - 起 < 24:
            止 = 起 + 24
            if 止 > 长:
                止, 起 = 长, max(0, 长 - 24)
        self.create_rectangle(1 if 竖 else 起, 起 if 竖 else 1,
                              粗 - 1 if 竖 else 止, 止 if 竖 else 粗 - 1,
                              outline="", fill=混色(色["行号"], 色["背景"], 0.55))

    def _按(self, event):
        if not self.命令:
            return
        竖 = self.方向 == "竖"
        长 = max(1, self.winfo_height() if 竖 else self.winfo_width())
        位 = (event.y if 竖 else event.x) / 长
        半 = max(0.0, (self._末 - self._首) / 2)
        self.命令("moveto", max(0.0, min(1.0, 位 - 半)))
        return "break"

    def _滚(self, 步):
        if self.命令:
            self.命令("scroll", 步 * 3, "units")


class 幼雅IDE(tk.Tk):
    def __init__(self):
        super().__init__()
        self.版本 = 读版本()
        self.路径 = None
        self.脏 = False
        self.错误行集合 = set()
        self.书签 = set()
        self.跳转表 = {}
        self.当前进程 = None
        self.开始时刻 = 0.0
        self.队列 = queue.Queue()
        self.字号 = 12
        self.缩进 = "    "
        self.字体 = "Consolas"
        self._高亮待办 = None
        self._迷你待办 = None
        self.查找命中 = []
        self.查找序号 = -1
        self.多光标 = []
        self._大纲待办 = None
        self.补全源 = None            # 词库，第一次用到才读
        self.补全项们 = []
        self.补全框 = None
        self.补全列表 = None
        self.设置 = dict(默认设置)
        # 当前文件的两件「物理属性」：状态栏显示，保存时按原样写回
        self.文件编码 = "UTF-8"
        self.文件换行 = "LF"
        self._草稿文件 = None

        self.title("幼雅 IDE")
        self.minsize(820, 500)
        self.configure(bg=色["背景"])

        self._读配置()
        self.字号 = int(self.设置["字号"])
        self.字体 = self.设置["字体"]
        self.缩进 = " " * int(self.设置["缩进宽"])
        self._定窗口()
        try:
            self.iconbitmap(os.path.join(os.path.dirname(os.path.abspath(__file__)), "幼雅.ico"))
        except Exception:                               # noqa: BLE001
            pass
        self._建菜单()
        self._建工具栏()
        self._建状态栏()
        self._建主体()
        self._绑快捷键()
        self._新文件(询问=False)
        self._套用主题(self.设置["主题"], 静默=True)
        self._更标题()
        self.protocol("WM_DELETE_WINDOW", self._退出)
        self.after(60, self._处理队列)
        self.after(700, self._查草稿)
        self.after(4000, self._自动保存开始)

    # ------------------------------------------------------------ 配置
    def _读配置(self):
        self.尺寸 = None
        try:
            with open(配置路径, encoding="utf-8") as f:
                c = json.load(f)
        except (OSError, ValueError, TypeError):
            return
        if not isinstance(c, dict):
            return
        for 键, 值 in c.items():
            if 键 in 默认设置:
                self.设置[键] = 值
        try:
            self.设置["字号"] = max(8, min(28, int(self.设置["字号"])))
        except (ValueError, TypeError):
            self.设置["字号"] = 12
        if c.get("宽") and c.get("高"):
            try:
                self.尺寸 = (int(c["宽"]), int(c["高"]))
            except (ValueError, TypeError):
                self.尺寸 = None

    def _定窗口(self):
        """窗口大小按屏幕算，永远不出屏、不遮状态栏。"""
        屏宽 = self.winfo_screenwidth()
        屏高 = self.winfo_screenheight()
        宽, 高 = self.尺寸 or (1180, 780)
        宽 = max(820, min(宽, int(屏宽 * 0.94)))
        高 = max(500, min(高, 屏高 - 150))
        x = max(0, (屏宽 - 宽) // 2)
        y = max(0, (屏高 - 高) // 2 - 24)
        self.geometry(f"{宽}x{高}+{x}+{y}")

    def _写配置(self):
        try:
            os.makedirs(os.path.dirname(配置路径), exist_ok=True)
            宽 = max(820, self.winfo_width())
            高 = max(500, self.winfo_height())
            数据 = dict(self.设置)
            数据["字号"] = int(self.字号)
            数据["字体"] = self.字体
            数据["宽"] = 宽
            数据["高"] = 高
            with open(配置路径, "w", encoding="utf-8") as f:
                json.dump(数据, f, ensure_ascii=False, indent=2)
        except OSError:
            pass

    # ------------------------------------------------------------ 欢迎（0.12.38）
    def _欢迎页(self):
        """第一次打开 IDE 见到的三选一：新建 / 看样例 / 体检。

        新手最怕的是「空白编辑器 + 一排看不懂的菜单」。这页只给三件事，
        右下角可以勾掉，勾了就再也不出现（写进 IDE/配置.json 的 欢迎 键）。
        """
        窗 = tk.Toplevel(self)
        窗.title("欢迎用幼雅")
        窗.transient(self)
        窗.resizable(False, False)
        窗.configure(bg=色["背景"])
        宽, 高 = 560, 380
        try:
            窗.geometry(f"{宽}x{高}+{self.winfo_rootx() + 120}+{self.winfo_rooty() + 90}")
        except Exception:                      # noqa: BLE001
            pass

        tk.Label(窗, text="幼雅 · 用中文写程序", bg=色["背景"], fg=色["前景"],
                 font=(self.字体, 20, "bold")).pack(pady=(26, 4))
        tk.Label(窗, text=f"版本 {self.版本}", bg=色["背景"], fg=色["行号"],
                 font=(self.字体, 10)).pack()
        tk.Label(窗, text="第一次用，从这三件事里挑一件就行：", bg=色["背景"],
                 fg=色["前景"], font=(self.字体, 11)).pack(pady=(18, 10))

        条 = tk.Frame(窗, bg=色["背景"])
        条.pack()

        def 钮(文, 说明, 干):
            框 = tk.Frame(条, bg=色["工具栏"], padx=10, pady=8)
            框.pack(side="left", padx=6)
            tk.Button(框, text=文, width=12, font=(self.字体, 12, "bold"),
                      command=干).pack()
            tk.Label(框, text=说明, bg=色["工具栏"], fg=色["行号"],
                     font=(self.字体, 9), wraplength=120, justify="left").pack(pady=(6, 0))

        def 看样例():
            窗.destroy()
            样例 = os.path.join(示例目录, "第一个程序.zwyy")
            if os.path.exists(样例):
                self._打开(样例)
                self._运行()
            else:
                self.状态.config(text="示例文件被删了：重开一次 IDE 会自动补回来。")

        def 体检():
            窗.destroy()
            self._环境体检()

        钮("新建程序", "在 工程/ 里开一个\n能直接 F5 的工程", lambda: (窗.destroy(), self._新文件()))
        钮("看一个样例", "打开示例并运行，\n看看中文代码长什么样", 看样例)
        钮("体检一下", "机器跑不跑得动、\n缺什么，一眼看清", 体检)

        不显 = tk.BooleanVar(value=False)
        tk.Checkbutton(窗, text="以后不再显示这一页", variable=不显, bg=色["背景"],
                       fg=色["行号"], selectcolor=色["背景"], activebackground=色["背景"],
                       font=(self.字体, 9)).pack(pady=(18, 2))

        def 关掉():
            if 不显.get():
                self.设置["欢迎"] = False
                self._写配置()
            窗.destroy()

        tk.Button(窗, text="先自己看看", command=关掉).pack()
        窗.protocol("WM_DELETE_WINDOW", 关掉)
        窗.lift()

    # ------------------------------------------------------------ 界面
    def _建菜单(self):
        条 = tk.Menu(self)
        self.菜条 = 条

        文件 = tk.Menu(条, tearoff=0)
        文件.add_command(label="新建（工程文件）", accelerator="Ctrl+N", command=self._新文件)
        涂鸦 = tk.Menu(文件, tearoff=0)
        for 档, 岁 in (("幼儿", "8–12 岁"), ("少年", "13–17 岁"), ("青年", "18–22 岁")):
            涂鸦.add_command(label=f"{档}（{岁}）",
                            command=lambda 档=档: self._新建涂鸦页(档))
        文件.add_cascade(label="新建涂鸦页", menu=涂鸦)
        文件.add_command(label="打开…", accelerator="Ctrl+O", command=self._打开)
        文件.add_command(label="重新载入", accelerator="Ctrl+R", command=self._重载)
        文件.add_command(label="保存", accelerator="Ctrl+S", command=self._保存)
        文件.add_command(label="另存为…", accelerator="Ctrl+Shift+S", command=lambda: self._保存(另存=True))
        文件.add_separator()
        self.最近菜单 = tk.Menu(文件, tearoff=0)
        self._填最近菜单()
        文件.add_cascade(label="最近打开", menu=self.最近菜单)
        self.示例菜单 = tk.Menu(文件, tearoff=0)
        self._填示例菜单()
        文件.add_cascade(label="打开示例", menu=self.示例菜单)
        文件.add_separator()
        文件.add_command(label="在资源管理器里看", command=self._打开所在目录)
        文件.add_separator()
        文件.add_command(label="退出", command=self._退出)
        条.add_cascade(label="文件", menu=文件)
        self.文件菜单 = 文件

        编辑 = tk.Menu(条, tearoff=0)
        编辑.add_command(label="撤销", accelerator="Ctrl+Z", command=lambda: self.编辑.event_generate("<<Undo>>"))
        编辑.add_command(label="重做", accelerator="Ctrl+Y", command=lambda: self.编辑.event_generate("<<Redo>>"))
        编辑.add_separator()
        编辑.add_command(label="查找", accelerator="Ctrl+F", command=lambda: self._查找条(替换=False))
        编辑.add_command(label="替换", accelerator="Ctrl+H", command=lambda: self._查找条(替换=True))
        编辑.add_command(label="正则替换面板", accelerator="Ctrl+Shift+H",
                         command=self._开正则面板)
        编辑.add_command(label="跳到行…", accelerator="Ctrl+G", command=self._跳行)
        编辑.add_separator()
        编辑.add_command(label="复制当前行", accelerator="Ctrl+D", command=self._复制当前行)
        编辑.add_command(label="删除当前行", accelerator="Ctrl+Shift+K", command=self._删除当前行)
        编辑.add_command(label="上移行", accelerator="Alt+↑", command=lambda: self._移行(-1))
        编辑.add_command(label="下移行", accelerator="Alt+↓", command=lambda: self._移行(1))
        编辑.add_separator()
        编辑.add_command(label="注释 / 取消注释", accelerator="Ctrl+/", command=self._切换注释)
        编辑.add_command(label="格式化", accelerator="Shift+Alt+F", command=self._格式化)
        编辑.add_separator()
        编辑.add_command(label="书签：切换", accelerator="Ctrl+F2", command=self._切换书签)
        编辑.add_command(label="书签：下一个", accelerator="F2", command=lambda: self._跳书签(1))
        编辑.add_command(label="书签：上一个", accelerator="Shift+F2", command=lambda: self._跳书签(-1))
        编辑.add_command(label="书签：全部清掉", command=self._清书签)
        编辑.add_separator()
        编辑.add_command(label="多光标：Ctrl+点击加减 / Esc 清掉", command=self._清多光标)
        编辑.add_separator()
        编辑.add_command(label="字号 +", accelerator="Ctrl+=", command=lambda: self._调字号(1))
        编辑.add_command(label="字号 −", accelerator="Ctrl+-", command=lambda: self._调字号(-1))
        条.add_cascade(label="编辑", menu=编辑)
        self.编辑菜单 = 编辑

        视图 = tk.Menu(条, tearoff=0)
        self.主题菜单 = tk.Menu(视图, tearoff=0)
        self.主题变量 = tk.StringVar(value=self.设置["主题"])
        for 名 in 主题名们:
            self.主题菜单.add_radiobutton(
                label=名, value=名, variable=self.主题变量,
                command=lambda n=名: self._套用主题(n))
        视图.add_cascade(label="主题", menu=self.主题菜单)
        视图.add_command(label="换一套主题（轮换）", accelerator="Ctrl+Alt+T",
                         command=self._轮换主题)
        视图.add_separator()
        self.开关变量 = {}
        for 键, 文字 in (("显示行号", "显示行号"), ("当前行高亮", "当前行高亮"),
                         ("工具栏", "显示工具栏"), ("工具栏图标", "工具栏图标（表情）"),
                         ("迷你地图", "迷你地图"), ("自动换行", "自动换行"),
                         ("括号匹配", "括号匹配高亮"), ("自动配对", "括号/引号自动配对"),
                         ("缩进线", "缩进参考线"), ("状态栏字数", "状态栏显示字数"),
                         ("大纲", "大纲视图（左侧结构树）"),
                         ("保存去尾空格", "保存时去掉行尾空格"), ("Tab转空格", "Tab 转空格")):
            v = tk.BooleanVar(value=bool(self.设置.get(键, False)))
            self.开关变量[键] = v
            视图.add_checkbutton(label=文字, variable=v,
                                 command=lambda k=键: self._改开关(k))
        视图.add_separator()
        视图.add_command(label="输出面板：显示/收起", accelerator="Ctrl+`", command=self._切输出面板)
        视图.add_command(label="大纲：刷新", accelerator="Ctrl+Shift+O", command=self._更大纲)
        视图.add_command(label="专注模式（只留编辑区）", accelerator="F11", command=self._切专注)
        视图.add_separator()
        视图.add_command(label="设置…", accelerator="Ctrl+,", command=self._开设置)
        条.add_cascade(label="视图", menu=视图)
        self.视图菜单 = 视图

        运行 = tk.Menu(条, tearoff=0)
        运行.add_command(label="运行（解释器）", accelerator="F5", command=self._运行)
        运行.add_command(label="构建原生程序并运行", accelerator="Ctrl+B", command=self._构建)
        运行.add_command(label="检查（语法 + 类型）", accelerator="F6", command=self._检查)
        运行.add_command(label="格式化", accelerator="Shift+Alt+F", command=self._格式化)
        运行.add_separator()
        运行.add_command(label="停止", accelerator="Ctrl+.", command=self._停止)
        运行.add_command(label="清空输出", command=self._清输出)
        条.add_cascade(label="运行", menu=运行)
        self.运行菜单 = 运行

        工具 = tk.Menu(条, tearoff=0)
        工具行 = tk.Menu(工具, tearoff=0)
        工具行.add_command(label="升序排序", command=lambda: self._行工具("升序"))
        工具行.add_command(label="降序排序", command=lambda: self._行工具("降序"))
        工具行.add_command(label="长度排序", command=lambda: self._行工具("长度"))
        工具行.add_command(label="去重（保序）", command=lambda: self._行工具("去重"))
        工具行.add_command(label="反转行序", command=lambda: self._行工具("反转"))
        工具行.add_command(label="去掉空行", command=lambda: self._行工具("去空行"))
        工具行.add_command(label="去掉行尾空格", command=lambda: self._行工具("去尾空格"))
        工具行.add_command(label="合并成一行", command=lambda: self._行工具("合一行"))
        工具.add_cascade(label="行处理", menu=工具行)
        工具文 = tk.Menu(工具, tearoff=0)
        工具文.add_command(label="转大写", command=lambda: self._文工具("大写"))
        工具文.add_command(label="转小写", command=lambda: self._文工具("小写"))
        工具文.add_command(label="首字母大写", command=lambda: self._文工具("首字母"))
        工具文.add_command(label="全角转半角", command=lambda: self._文工具("全角→半角"))
        工具文.add_command(label="半角转全角", command=lambda: self._文工具("半角→全角"))
        工具文.add_command(label="中文逗号句号转英文", command=lambda: self._文工具("标点转英文"))
        工具.add_cascade(label="文字处理", menu=工具文)
        工具编 = tk.Menu(工具, tearoff=0)
        工具编.add_command(label="Base64 编码", command=lambda: self._文工具("b64编"))
        工具编.add_command(label="Base64 解码", command=lambda: self._文工具("b64解"))
        工具编.add_command(label="URL 编码", command=lambda: self._文工具("url编"))
        工具编.add_command(label="URL 解码", command=lambda: self._文工具("url解"))
        工具编.add_command(label="JSON 格式化", command=lambda: self._文工具("json整"))
        工具编.add_command(label="JSON 压缩", command=lambda: self._文工具("json压"))
        工具编.add_command(label="转义 / 反转义（\\n 之类）", command=lambda: self._文工具("转义"))
        工具.add_cascade(label="编码转换", menu=工具编)
        工具.add_separator()
        工具.add_command(label="统计（行/字/词）", accelerator="Ctrl+Shift+C", command=self._统计)
        工具.add_command(label="探测编码…", command=self._探测编码)
        工具.add_command(label="换行符：LF / CRLF 互换…", command=self._换行符)
        工具.add_separator()
        AI = tk.Menu(工具, tearoff=0)
        AI.add_command(label="复制《幼雅知识包》到剪贴板", command=self._复制知识包)
        AI.add_command(label="把当前文件发给 AI 看…", command=self._发给智能)
        AI.add_separator()
        AI.add_command(label="设 DeepSeek 钥匙…", command=self._设智能键)
        AI.add_command(label="看 AI 厂商 / 钥匙状态", command=self._看智能厂商)
        AI.add_command(label="打开 AI 配置文件所在目录", command=self._开智能配置目录)
        工具.add_cascade(label="AI（智能库）", menu=AI)
        工具.add_command(label="闻声转义（涂鸦页 / 助写页）…", accelerator="Ctrl+Alt+T",
                        command=self._闻声转义)
        工具.add_separator()
        工具.add_command(label="打开配置文件夹", command=self._开配置目录)
        工具.add_command(label="环境体检 / 一键配置…", command=self._环境体检)
        工具.add_command(label="重置窗口大小", command=self._重置窗口)
        条.add_cascade(label="工具", menu=工具)
        self.工具菜单 = 工具

        帮助 = tk.Menu(条, tearoff=0)
        帮助.add_command(label="查帮助…", command=self._查帮助, accelerator="F1")
        帮助.add_command(label=f"内置库手册（{self._帮助条数()} 个名字）",
                         command=lambda: self._开文档("内置库.md"))
        帮助.add_separator()
        帮助.add_command(label="语法速查", command=lambda: self._开文档("语法速查.md"))
        帮助.add_command(label="C 后端说明", command=lambda: self._开文档("C后端.md"))
        帮助.add_command(label="变更日志", command=lambda: self._开文档("变更日志.md"))
        帮助.add_separator()
        帮助.add_command(label="快捷键", command=self._快捷键说明)
        帮助.add_command(label="关于幼雅", command=self._关于)
        条.add_cascade(label="帮助", menu=帮助)
        self.帮助菜单 = 帮助
        self.bind_all("<F1>", lambda e: self._查帮助())

        self.config(menu=条)

    def _帮助条数(self):
        """帮助里到底有多少个名字——数一遍，别写死。"""
        try:
            sys.path.insert(0, 根目录)
            from zwyy.帮助 import 全部
            return len(全部())
        except Exception:                               # noqa: BLE001
            return 0

    def _填最近菜单(self):
        if not hasattr(self, "最近菜单"):
            return
        self.最近菜单.delete(0, "end")
        有 = False
        for p in list(self.设置.get("最近文件") or [])[:12]:
            if os.path.exists(p):
                有 = True
                self.最近菜单.add_command(
                    label=os.path.basename(p), command=lambda x=p: self._打开(x))
        if not 有:
            self.最近菜单.add_command(label="（还没有）", state="disabled")

    def _记最近(self, 路径):
        们 = [p for p in (self.设置.get("最近文件") or []) if p != 路径]
        们.insert(0, 路径)
        self.设置["最近文件"] = 们[:12]
        self._填最近菜单()
        self._写配置()

    def _填示例菜单(self):
        self.示例菜单.delete(0, "end")
        有 = False
        if os.path.isdir(示例目录):
            for 名 in sorted(os.listdir(示例目录)):
                if 名.endswith(".zwyy"):
                    有 = True
                    self.示例菜单.add_command(
                        label=名[:-5], command=lambda p=os.path.join(示例目录, 名): self._打开(p))
        if not 有:
            self.示例菜单.add_command(label="（示例目录是空的）", state="disabled")

    def _建工具栏(self):
        """工具栏：图标可以在设置里开（默认关，纯文字更清爽）。"""
        if hasattr(self, "工具栏") and self.工具栏.winfo_exists():
            self.工具栏.destroy()
        self.工具栏 = tk.Frame(self, bg=色["工具栏"], height=36)
        if hasattr(self, "分割") and self.分割.winfo_exists():
            self.工具栏.pack(side="top", fill="x", before=self.分割)
        else:
            self.工具栏.pack(side="top", fill="x")
        if not self.设置.get("工具栏", True):
            self.工具栏.pack_forget()
        图标 = bool(self.设置.get("工具栏图标", False))
        条 = self.工具栏
        self._钮(条, ("📄 " if 图标 else "") + "新建", self._新文件)
        self._钮(条, ("📂 " if 图标 else "") + "打开", self._打开)
        self._钮(条, ("💾 " if 图标 else "") + "保存", self._保存)
        tk.Frame(条, bg=色["边框"], width=1).pack(side="left", fill="y", padx=6, pady=6)
        self._钮(条, "▶ 运行", self._运行, 强调=True)
        self._钮(条, ("🔨 " if 图标 else "⚙ ") + "构建", self._构建)
        self._钮(条, ("✅ " if 图标 else "✓ ") + "检查", self._检查)
        self.停止钮 = self._钮(条, "■ 停止", self._停止)
        self.停止钮.config(state="disabled")
        tk.Frame(条, bg=色["边框"], width=1).pack(side="left", fill="y", padx=6, pady=6)
        self._钮(条, ("🧹 " if 图标 else "") + "格式化", self._格式化)
        self._钮(条, ("💬 " if 图标 else "") + "注释", self._切换注释)
        self._钮(条, ("🎨 " if 图标 else "") + "主题", self._轮换主题)
        self._钮(条, ("⚙ " if 图标 else "") + "设置", self._开设置)

    def _钮(self, 父, 文字, 命令, 强调=False):
        b = tk.Button(父, text=文字, command=命令, bd=0, relief="flat",
                      bg=色["钮"] if 强调 else 色["工具栏"],
                      fg=色["钮字"] if 强调 else 色["菜单字"],
                      activebackground=色["钮亮"] if 强调 else 色["边框"],
                      activeforeground=色["钮字"] if 强调 else 色["菜单字"], padx=10, pady=3,
                      font=("Microsoft YaHei UI", 9), cursor="hand2")
        b.pack(side="left", padx=2, pady=5)
        return b

    # ------------------------------------------------------------ 主题与设置
    def _套用主题(self, 名, 静默=False):
        """换主题：换完把整个界面按新配色重搭一遍（编辑内容原地保留）。"""
        新 = 取主题(名)
        if not 静默 and 新 == dict(色):
            self._状态(f"已经是「{名}」")
            return
        色.clear()
        色.update(新)
        self.设置["主题"] = 名
        if hasattr(self, "主题变量"):
            try:
                self.主题变量.set(名)
            except tk.TclError:
                pass
        if hasattr(self, "编辑"):
            self._重建界面()
        else:
            self.configure(bg=色["背景"])
        self._写配置()
        if not 静默:
            self._状态(f"主题：{名}")

    def _轮换主题(self):
        现 = self.设置.get("主题", "黑")
        i = (主题名们.index(现) + 1) % len(主题名们) if 现 in 主题名们 else 0
        self._套用主题(主题名们[i])

    def _重建界面(self):
        文 = self.编辑.get("1.0", "end-1c")
        插 = self.编辑.index("insert")
        尘 = self.脏
        for 件 in ("工具栏", "分割", "状态栏"):
            w = getattr(self, 件, None)
            if w is not None and w.winfo_exists():
                w.destroy()
        try:
            self.config(menu="")
        except tk.TclError:
            pass
        self.configure(bg=色["背景"])
        self._建菜单()
        self._建工具栏()
        self._建状态栏()
        self._建主体()
        self._绑快捷键()
        self.编辑.insert("1.0", 文)
        self.编辑.edit_reset()
        self.编辑.mark_set("insert", 插)
        self.脏 = 尘
        self._高亮()
        self._更光标()
        self._更标题()

    def _应用开关(self):
        """把「设置里的开关」落到界面上。"""
        if self.设置.get("显示行号", True):
            self.行号.grid()
        else:
            self.行号.grid_remove()
        if self.设置.get("迷你地图", False):
            self.地图.grid()
            self._画迷你地图()
        else:
            self.地图.grid_remove()
        if self.设置.get("大纲", False):
            self.大纲.pack(side="left", fill="y", before=self.编辑.master)
            self._更大纲()
        else:
            self.大纲.pack_forget()
        if self.设置.get("工具栏", True):
            self.工具栏.pack(side="top", fill="x", before=self.分割)
        else:
            self.工具栏.pack_forget()
        self.编辑.configure(wrap="word" if self.设置.get("自动换行", False) else "none")
        self.编辑.configure(tabs=(f"{int(self.设置.get('缩进宽', 4))}c",))
        self._高亮()

    def _改开关(self, 键):
        self.设置[键] = bool(self.开关变量[键].get())
        if 键 == "工具栏图标":
            self._建工具栏()
            self._应用开关()
        elif 键 == "工具栏":
            self._应用开关()
        else:
            self._应用开关()
        self._写配置()
        self._状态(f"{键}：{'开' if self.设置[键] else '关'}")

    def _开设置(self):
        """设置面板：所有开关都在这里，改完立刻生效、自动记住。"""
        窗 = tk.Toplevel(self)
        窗.title("幼雅 IDE · 设置")
        窗.configure(bg=色["背景"])
        窗.transient(self)
        窗.resizable(False, False)
        窗.grab_set()

        def 标(父, 文, 行):
            tk.Label(父, text=文, bg=色["背景"], fg=色["前景"], anchor="w",
                     font=("Microsoft YaHei UI", 9)).grid(row=行, column=0, sticky="w",
                                                          padx=(12, 8), pady=4)

        体 = tk.Frame(窗, bg=色["背景"])
        体.pack(padx=6, pady=8)

        标(体, "主题", 0)
        主题框 = tk.OptionMenu(体, self.主题变量, *主题名们,
                             command=lambda v: self._套用主题(v))
        主题框.config(bg=色["工具栏"], fg=色["前景"], bd=0, highlightthickness=0,
                      font=("Microsoft YaHei UI", 9))
        主题框["menu"].config(bg=色["工具栏"], fg=色["前景"])
        主题框.grid(row=0, column=1, sticky="we", pady=4)

        标(体, "字号", 1)
        字号框 = tk.Spinbox(体, from_=8, to=28, width=6, bg=色["工具栏"], fg=色["前景"],
                          bd=0, buttonbackground=色["边框"], font=("Microsoft YaHei UI", 9))
        字号框.delete(0, "end")
        字号框.insert(0, str(self.字号))
        字号框.grid(row=1, column=1, sticky="w", pady=4)

        标(体, "字体", 2)
        字体框 = tk.Entry(体, width=18, bg=色["工具栏"], fg=色["前景"], bd=0,
                        insertbackground=色["前景"], font=("Microsoft YaHei UI", 9))
        字体框.insert(0, self.字体)
        字体框.grid(row=2, column=1, sticky="we", pady=4)

        标(体, "缩进宽度", 3)
        缩进框 = tk.Spinbox(体, from_=1, to=8, width=6, bg=色["工具栏"], fg=色["前景"],
                          bd=0, buttonbackground=色["边框"], font=("Microsoft YaHei UI", 9))
        缩进框.delete(0, "end")
        缩进框.insert(0, str(self.设置.get("缩进宽", 4)))
        缩进框.grid(row=3, column=1, sticky="w", pady=4)

        开关区 = tk.Frame(体, bg=色["背景"])
        开关区.grid(row=4, column=0, columnspan=2, sticky="we", pady=(8, 4))
        项 = [("工具栏图标", "工具栏上的表情图标"), ("工具栏", "显示工具栏"),
              ("显示行号", "左侧行号栏"), ("缩进点", "行号栏里显示缩进点"),
              ("当前行高亮", "光标所在行淡底"), ("迷你地图", "右侧整页缩略图"),
              ("自动换行", "长行折到下一行"), ("括号匹配", "光标旁括号自动配对高亮"),
              ("自动配对", "打左括号/引号自动补右"), ("状态栏字数", "状态栏显示字数"),
              ("保存去尾空格", "保存时清掉行尾空格"), ("Tab转空格", "Tab 插入空格而不是制表符"),
              ("保存备份", "覆盖保存前先留一份 .bak"),
              ("自动保存草稿", "每 60 秒存一份草稿，断电/崩溃后可恢复"),
              ("全词匹配", "查找默认要求整词一致（abc 不匹配 abcd）"),
              ("大纲", "左侧大纲视图（函数/类/枚举一览）"),
              ("补全", "关键词补全（打 xi 或 显 就提示，最多 4 行）")]
        变量 = {}
        for i, (键, 说明) in enumerate(项):
            v = tk.BooleanVar(value=bool(self.设置.get(键, False)))
            变量[键] = v
            勾 = tk.Checkbutton(开关区, text=说明, variable=v, bg=色["背景"], fg=色["前景"],
                                selectcolor=色["工具栏"], activebackground=色["背景"],
                                activeforeground=色["前景"], anchor="w",
                                font=("Microsoft YaHei UI", 9),
                                command=lambda k=键: self._设置面板改(k, 变量))
            勾.grid(row=i // 2, column=i % 2, sticky="w", padx=8, pady=2)

        def 应用():
            try:
                self.字号 = max(8, min(28, int(字号框.get())))
                self.设置["字号"] = self.字号
            except ValueError:
                pass
            字 = 字体框.get().strip() or "Consolas"
            self.字体 = 字
            self.设置["字体"] = 字
            try:
                self.设置["缩进宽"] = max(1, min(8, int(缩进框.get())))
            except ValueError:
                pass
            self.缩进 = " " * int(self.设置["缩进宽"])
            self.编辑.config(font=(self.字体, self.字号))
            self.行号.config(font=(self.字体, self.字号))
            self._配标签()
            self._应用开关()
            self._写配置()
            self._状态("设置已应用")

        def 关():
            for 键, v in 变量.items():
                self.设置[键] = bool(v.get())
            if getattr(self, "全词变量", None) is not None:
                self.全词变量.set(bool(self.设置.get("全词匹配", False)))
            self._应用开关()
            self._写配置()
            窗.destroy()

        钮区 = tk.Frame(窗, bg=色["背景"])
        钮区.pack(fill="x", pady=(0, 10))
        for 文字, 命令, 强 in (("应用", 应用, True), ("确定", 关, False),
                             ("恢复默认", self._恢复默认设置, False)):
            tk.Button(钮区, text=文字, command=命令, bd=0, padx=14, pady=4,
                      bg=色["钮"] if 强 else 色["工具栏"],
                      fg=色["钮字"] if 强 else 色["前景"],
                      activebackground=色["钮亮"], activeforeground=色["钮字"],
                      font=("Microsoft YaHei UI", 9), cursor="hand2").pack(side="right", padx=6)
        self.设置窗 = 窗

    def _设置面板改(self, 键, 变量):
        self.设置[键] = bool(变量[键].get())
        self._应用开关()
        self._写配置()

    def _恢复默认设置(self):
        if not messagebox.askyesno("恢复默认", "所有设置（含主题、字号）都恢复默认？", parent=self):
            return
        主题 = self.设置.get("主题", "黑")
        self.设置 = dict(默认设置)
        self.字号 = self.设置["字号"]
        self.字体 = self.设置["字体"]
        self.缩进 = " " * int(self.设置["缩进宽"])
        self.主题变量.set(self.设置["主题"])
        self._套用主题(self.设置["主题"], 静默=True)
        self.编辑.config(font=(self.字体, self.字号))
        self.行号.config(font=(self.字体, self.字号))
        self._配标签()
        self._应用开关()
        self._写配置()
        self._状态("已恢复默认设置")

    def _切输出面板(self):
        if len(self.分割.panes()) < 2:
            return
        下 = self.分割.panes()[1]
        if getattr(self, "_输出收起", False):
            self.分割.paneconfigure(下, minsize=90, height=getattr(self, "_输出高", 200))
            self._输出收起 = False
            self._状态("输出面板已展开")
        else:
            self._输出高 = max(120, int(self.分割.winfo_height() * 0.28))
            self.分割.paneconfigure(下, minsize=0)
            try:
                self.分割.sash_place(0, 0, max(40, self.分割.winfo_height() - 24))
            except tk.TclError:
                pass
            self._输出收起 = True
            self._状态("输出面板已收起（Ctrl+` 展开）")

    def _切专注(self):
        if getattr(self, "_专注", False):
            self._专注 = False
            if self.设置.get("工具栏", True):
                self.工具栏.pack(side="top", fill="x", before=self.分割)
            self.分割.paneconfigure(self.分割.panes()[1], minsize=90,
                                 height=getattr(self, "_输出高", 200))
            self._状态("退出专注模式")
        else:
            self._专注 = True
            self.工具栏.pack_forget()
            self.分割.paneconfigure(self.分割.panes()[1], minsize=0)
            try:
                self.分割.sash_place(0, 0, max(40, self.分割.winfo_height() - 24))
            except tk.TclError:
                pass
            self._状态("专注模式（F11 退出）")

    # ------------------------------------------------------------ 迷你地图
    def _画迷你地图(self):
        """右侧整页缩略：一行一根细横条，长度=这行长度；当前行标黄。"""
        c = getattr(self, "地图", None)
        if c is None or not c.winfo_exists():
            return
        if not self.设置.get("迷你地图", False):
            return
        c.delete("all")
        宽 = max(40, c.winfo_width() or 70)
        高 = max(40, c.winfo_height() or 400)
        文 = self.编辑.get("1.0", "end-1c")
        行们 = 文.split("\n")
        总 = max(1, len(行们))
        每 = max(1, 高 // 总) if 总 <= 高 else 1
        if 总 > 高:
            比例 = 高 / 总
        else:
            比例 = None
        最长 = max(1, max((len(x) for x in 行们), default=1))
        当前 = int(self.编辑.index("insert").split(".")[0])
        首 = self.编辑.yview()[0]
        for i, 行 in enumerate(行们, start=1):
            y = int((i - 1) * 比例) if 比例 else (i - 1) * 每
            if 比例 and i > 1 and y == int((i - 2) * 比例):
                continue
            if 行.strip():
                长 = max(2, int((len(行) / 最长) * 宽 * 0.92))
                颜 = 色["行号"]
                if 行.strip().startswith("#"):
                    颜 = 色["注释"]
                elif i in self.错误行集合:
                    颜 = 色["错误号"]
                c.create_rectangle(2, y, 2 + 长, y + max(1, (每 - 1) if not 比例 else 1),
                                   outline="", fill=颜)
        # 当前视口
        try:
            上, 下 = self.编辑.yview()
            c.create_rectangle(0, int(上 * 高), 宽, int(下 * 高),
                               outline=色["边框"], width=1)
        except tk.TclError:
            pass
        if 1 <= 当前 <= 总:
            y = int((当前 - 1) * 比例) if 比例 else (当前 - 1) * 每
            c.create_rectangle(0, y - 1, 宽, y + 2, outline="", fill=色["当前命中"])

    def _地图点击(self, event):
        文 = self.编辑.get("1.0", "end-1c")
        总 = max(1, len(文.split("\n")))
        高 = max(1, self.地图.winfo_height())
        行 = max(1, min(总, int(event.y / 高 * 总) + 1))
        self._跳转(行=行)
        return "break"

    def _排迷你地图(self):
        if self._迷你待办:
            self.after_cancel(self._迷你待办)
        self._迷你待办 = self.after(200, self._画迷你地图)

    # ------------------------------------------------------------ 主体
    def _建主体(self):
        self.分割 = tk.PanedWindow(self, orient="vertical", bg=色["边框"],
                                   sashwidth=5, bd=0, showhandle=False)
        self.分割.pack(fill="both", expand=True)

        # ---- 编辑区 ----
        上 = tk.Frame(self.分割, bg=色["背景"])
        self.分割.add(上, minsize=160, stretch="always")

        # 查找条（默认隐藏）
        self.查找框 = tk.Frame(上, bg=色["工具栏"])
        tk.Label(self.查找框, text="查找", bg=色["工具栏"], fg=色["菜单字"],
                 font=("Microsoft YaHei UI", 9)).pack(side="left", padx=(8, 4))
        self.查找输入 = tk.Entry(self.查找框, width=22, bg=色["面板"], fg=色["前景"], bd=0,
                               insertbackground=色["前景"], font=("Microsoft YaHei UI", 9))
        self.查找输入.pack(side="left", pady=5)
        self.查找输入.bind("<Return>", lambda e: self._找下一个())
        self.查找输入.bind("<KeyRelease>", lambda e: self._找下一个(从头=True))
        tk.Label(self.查找框, text="替换为", bg=色["工具栏"], fg=色["菜单字"],
                 font=("Microsoft YaHei UI", 9)).pack(side="left", padx=(10, 4))
        self.替换输入 = tk.Entry(self.查找框, width=22, bg=色["面板"], fg=色["前景"], bd=0,
                               insertbackground=色["前景"], font=("Microsoft YaHei UI", 9))
        self.替换输入.pack(side="left", pady=5)
        self.正则变量 = tk.BooleanVar(value=False)
        self.区分变量 = tk.BooleanVar(value=True)
        self.全词变量 = tk.BooleanVar(value=bool(self.设置.get("全词匹配", False)))
        tk.Checkbutton(self.查找框, text="正则", variable=self.正则变量,
                       command=lambda: self._找下一个(从头=True), bd=0,
                       bg=色["工具栏"], fg=色["菜单字"], selectcolor=色["工具栏"],
                       activebackground=色["工具栏"], activeforeground=色["前景"],
                       font=("Microsoft YaHei UI", 9)).pack(side="left", padx=(6, 0))
        tk.Checkbutton(self.查找框, text="区分大小写", variable=self.区分变量,
                       command=lambda: self._找下一个(从头=True), bd=0,
                       bg=色["工具栏"], fg=色["菜单字"], selectcolor=色["工具栏"],
                       activebackground=色["工具栏"], activeforeground=色["前景"],
                       font=("Microsoft YaHei UI", 9)).pack(side="left", padx=(4, 0))
        tk.Checkbutton(self.查找框, text="全词", variable=self.全词变量,
                       command=lambda: self._找下一个(从头=True), bd=0,
                       bg=色["工具栏"], fg=色["菜单字"], selectcolor=色["工具栏"],
                       activebackground=色["工具栏"], activeforeground=色["前景"],
                       font=("Microsoft YaHei UI", 9)).pack(side="left", padx=(4, 0))
        上按 = tk.Button(self.查找框, text="上一个", command=lambda: self._找上一个(), bd=0,
                       bg=色["边框"], fg=色["菜单字"], padx=8, font=("Microsoft YaHei UI", 9))
        上按.pack(side="left", padx=(6, 2))
        self.计数字 = tk.Label(self.查找框, text="", bg=色["工具栏"], fg=色["提示"],
                             font=("Microsoft YaHei UI", 9))
        self.计数字.pack(side="left", padx=(6, 0))
        换 = tk.Button(self.查找框, text="替换", command=self._替换一个, bd=0, bg=色["边框"],
                       fg=色["菜单字"], padx=8, font=("Microsoft YaHei UI", 9))
        换.pack(side="left", padx=(6, 2))
        全 = tk.Button(self.查找框, text="全部替换", command=self._替换全部, bd=0, bg=色["边框"],
                       fg=色["菜单字"], padx=8, font=("Microsoft YaHei UI", 9))
        全.pack(side="left", padx=2)
        关 = tk.Button(self.查找框, text="✕", command=self._关查找条, bd=0, bg=色["工具栏"],
                       fg=色["行号"], padx=6, font=("Microsoft YaHei UI", 9))
        关.pack(side="left", padx=4)
        self.替换标签们 = [self.替换输入, 换, 全]

        # 行号 + 文本 + 滚动条
        中间 = tk.Frame(上, bg=色["背景"])
        中间.rowconfigure(0, weight=1)
        中间.columnconfigure(1, weight=1)

        self.编辑 = tk.Text(
            中间, wrap="word" if self.设置.get("自动换行") else "none", undo=True, maxundo=-1,
            bd=0, padx=10, pady=6,
            bg=色["背景"], fg=色["前景"], insertbackground=色["前景"],
            selectbackground=色["选中"], font=(self.字体, self.字号),
            spacing1=1, spacing3=1, tabs=(f"{int(self.设置.get('缩进宽', 4))}c",), insertwidth=2)
        self.编辑.grid(row=0, column=1, sticky="nsew")

        self.行号 = tk.Text(
            中间, width=5, bd=0, padx=4, pady=6, wrap="none",
            bg=色["背景"], fg=色["行号"], font=(self.字体, self.字号),
            takefocus=0, cursor="arrow", state="disabled")
        self.行号.grid(row=0, column=0, sticky="ns")
        self.行号.bind("<Button-1>", self._号栏点击)

        self.竖条 = 细滚动条(中间, 方向="竖", 命令=self._滚编辑)
        self.竖条.grid(row=0, column=2, sticky="ns")

        # 迷你地图（默认收起，设置里开）
        self.地图 = tk.Canvas(中间, width=70, bg=色["面板"], bd=0,
                            highlightthickness=0)
        self.地图.grid(row=0, column=3, sticky="ns")
        self.地图.bind("<Button-1>", self._地图点击)
        self.地图.bind("<B1-Motion>", self._地图点击)
        self.地图.bind("<Configure>", lambda e: self._排迷你地图())
        self.地图.grid_remove()

        # 大纲（默认收起，设置/视图菜单里开）
        self.大纲 = tk.Frame(上, bg=色["面板"], width=196)
        self.大纲题 = tk.Label(self.大纲, text="大纲", bg=色["工具栏"], fg=色["菜单字"],
                             anchor="w", padx=8, font=("Microsoft YaHei UI", 9, "bold"))
        self.大纲题.pack(fill="x")
        self.大纲列表 = tk.Listbox(self.大纲, bd=0, highlightthickness=0, activestyle="none",
                                bg=色["面板"], fg=色["面板行"], selectbackground=色["选中"],
                                selectforeground=色["前景"], exportselection=False,
                                font=("Microsoft YaHei UI", 9))
        self.大纲列表.pack(fill="both", expand=True)
        self.大纲列表.bind("<<ListboxSelect>>", self._大纲点击)
        self.大纲行们 = {}

        self.横条 = 细滚动条(上, 方向="横", 命令=self.编辑.xview)
        self.横条.pack(side="bottom", fill="x")
        中间.pack(fill="both", expand=True)
        self.编辑.configure(xscrollcommand=self.横条.set, yscrollcommand=self._同步行号)
        self.中间 = 中间

        self._配标签()

        # ---- 输出区 ----
        下 = tk.Frame(self.分割, bg=色["面板"])
        self.分割.add(下, minsize=90)
        头 = tk.Frame(下, bg=色["工具栏"])
        头.pack(fill="x")
        tk.Label(头, text="输出", bg=色["工具栏"], fg=色["菜单字"],
                 font=("Microsoft YaHei UI", 9, "bold")).pack(side="left", padx=8, pady=3)
        self.输出状态 = tk.Label(头, text="", bg=色["工具栏"], fg=色["提示"],
                              font=("Microsoft YaHei UI", 9))
        self.输出状态.pack(side="left")
        for 文字, 命令 in (("清空", self._清输出), ("复制", self._复制输出)):
            tk.Button(头, text=文字, command=命令, bd=0, bg=色["工具栏"], fg=色["行号"],
                      activebackground=色["边框"], activeforeground=色["前景"],
                      font=("Microsoft YaHei UI", 9), padx=8).pack(side="right", padx=2)

        self.输出框 = tk.Text(下, wrap="word", bd=0, padx=8, pady=4, height=9,
                            bg=色["面板"], fg=色["面板行"], insertbackground=色["前景"],
                            font=(self.字体, 10), state="disabled")
        self.输出框.pack(fill="both", expand=True, side="left")
        出条 = 细滚动条(下, 方向="竖", 命令=self.输出框.yview, 底=色["面板"])
        出条.pack(side="right", fill="y")
        self.输出框.configure(yscrollcommand=出条.set)
        for 名, 颜 in (("成功", 色["成功"]), ("失败", 色["失败"]), ("标题", 色["标题"]),
                       ("提示", 色["提示"]), ("普通", 色["面板行"])):
            self.输出框.tag_configure(名, foreground=颜)
        self.输出框.tag_configure("可跳", foreground=色["错误号"], underline=True)
        self.输出框.bind("<Double-Button-1>", self._输出双击)
        self.输出区 = 下
        self._应用开关()

    def _配标签(self):
        w = self.编辑
        字 = (self.字体, self.字号)
        for 名, 颜 in (("注释", 色["注释"]), ("文本", 色["文本"]), ("数字", 色["数字"]),
                       ("关键字", 色["关键字"]), ("类型", 色["类型"]), ("内置", 色["内置"]),
                       ("py关键字", 色["关键字"]), ("py注释", 色["注释"]), ("py文本", 色["文本"]),
                       ("c注释", 色["注释"]), ("c文本", 色["文本"])):
            w.tag_configure(名, foreground=颜)
        w.tag_configure("关键字", font=(self.字体, self.字号, "bold"))
        w.tag_configure("桥", foreground=色["桥"], font=(self.字体, self.字号, "bold"))
        w.tag_configure("py底", background=色["py底"])
        w.tag_configure("c底", background=色["c底"])
        w.tag_configure("c关键字", foreground=色["c关键字"])
        w.tag_configure("错误行", background=色["错误行"])
        w.tag_configure("当前行", background=色["当前行"])
        w.tag_configure("命中", background=色["命中"])
        w.tag_configure("当前命中", background=色["当前命中"])
        w.tag_configure("多光标点", background=色["当前命中"])
        w.tag_configure("括号对", foreground=色["括号"], font=(self.字体, self.字号, "bold"))
        w.tag_configure("书签行", background=色["书签"])
        w.tag_configure("书签行", background=色["书签"])
        for 名 in ("书签行", "当前行", "错误行", "命中", "当前命中", "括号对"):
            w.tag_raise(名)
        w.configure(selectbackground=色["选中"], insertbackground=色["前景"],
                    bg=色["背景"], fg=色["前景"], font=字)

    def _建状态栏(self):
        self.状态栏 = tk.Frame(self, bg=色["状态栏"], height=22)
        self.状态栏.pack(side="bottom", fill="x")
        条 = self.状态栏
        self.状态 = tk.Label(条, text="就绪", bg=色["状态栏"], fg="#ffffff", anchor="w",
                            font=("Microsoft YaHei UI", 9), padx=8)
        self.状态.pack(side="left")
        # 这一页是「涂鸦页」还是「工程文件」：只看第 1 行，随时显示
        self.模式标 = tk.Label(条, text="工程文件", bg=色["状态栏"], fg="#ffffff",
                            font=("Microsoft YaHei UI", 9), padx=10)
        self.模式标.pack(side="left")
        self.字数标签 = tk.Label(条, text="", bg=色["状态栏"], fg="#ffffff",
                             font=("Microsoft YaHei UI", 9), padx=10)
        self.字数标签.pack(side="right")
        self.光标标签 = tk.Label(条, text="行 1, 列 1", bg=色["状态栏"], fg="#ffffff",
                             font=("Consolas", 9), padx=10)
        self.光标标签.pack(side="right")
        # 文件的两个物理属性：编码、换行。别人给的文件是 GBK / CRLF，保存时要按原样写回
        self.换行标 = tk.Label(条, text="LF", bg=色["状态栏"], fg="#ffffff",
                            font=("Consolas", 9), padx=6)
        self.换行标.pack(side="right")
        self.编码标 = tk.Label(条, text="UTF-8", bg=色["状态栏"], fg="#ffffff",
                            font=("Consolas", 9), padx=6)
        self.编码标.pack(side="right")
        tk.Label(条, text=f"幼雅 {self.版本}", bg=色["状态栏"], fg="#ffffff",
                 font=("Microsoft YaHei UI", 9), padx=10).pack(side="right")
        self.主题标签 = tk.Label(条, text=f"主题 {self.设置.get('主题', '黑')}",
                             bg=色["状态栏"], fg="#ffffff",
                             font=("Microsoft YaHei UI", 9), padx=10)
        self.主题标签.pack(side="right")

    # ------------------------------------------------------------ 快捷键
    def _绑快捷键(self):
        b = self.编辑.bind
        b("<KeyRelease>", self._当按键)
        b("<ButtonRelease-1>", self._当按键)
        b("<Return>", self._回车)
        b("<Tab>", self._Tab)
        b("<Shift-Tab>", self._反Tab)
        b("<Control-MouseWheel>", self._滚缩放)
        b("<Key>", self._自动配对, add="+")
        b("<KeyPress>", self._多光标键)
        b("<Control-Button-1>", self._多光标切换)
        b("<BackSpace>", self._退格配对, add="+")
        b("<KeyRelease>", self._补全键, add="+")
        b("<Key>", self._补全数字, add="+")
        b("<Down>", self._补全下)
        b("<Up>", self._补全上)
        b("<Button-1>", lambda e: self._补全藏())
        b("<Button-3>", self._右键菜单)
        self.bind_all("<F12>", lambda e: self._跳到定义())
        self.bind_all("<Control-n>", lambda e: self._新文件())
        self.bind_all("<Control-o>", lambda e: self._打开())
        self.bind_all("<Control-s>", lambda e: self._保存())
        self.bind_all("<Control-Shift-S>", lambda e: self._保存(另存=True))
        self.bind_all("<Control-r>", lambda e: self._重载())
        self.bind_all("<F5>", lambda e: self._运行())
        self.bind_all("<Control-b>", lambda e: self._构建())
        self.bind_all("<F6>", lambda e: self._检查())
        self.bind_all("<Control-period>", lambda e: self._停止())
        self.bind_all("<Control-f>", lambda e: self._查找条(替换=False))
        self.bind_all("<Control-h>", lambda e: self._查找条(替换=True))
        self.bind_all("<Control-Shift-H>", lambda e: self._开正则面板())
        self.bind_all("<Control-Shift-O>", lambda e: self._更大纲())
        self.bind_all("<Control-g>", lambda e: self._跳行())
        self.bind_all("<Control-slash>", lambda e: self._切换注释())
        self.bind_all("<Control-equal>", lambda e: self._调字号(1))
        self.bind_all("<Control-minus>", lambda e: self._调字号(-1))
        self.bind_all("<Control-Shift-F>", lambda e: self._格式化())
        self.bind_all("<Control-comma>", lambda e: self._开设置())
        self.bind_all("<Control-Alt-t>", lambda e: self._轮换主题())
        self.bind_all("<Control-d>", lambda e: self._复制当前行())
        self.bind_all("<Control-Shift-k>", lambda e: self._删除当前行())
        self.bind_all("<Control-Shift-C>", lambda e: self._统计())
        self.bind_all("<Alt-Up>", lambda e: self._移行(-1))
        self.bind_all("<Alt-Down>", lambda e: self._移行(1))
        self.bind_all("<Control-F2>", lambda e: self._切换书签())
        self.bind_all("<F2>", lambda e: self._跳书签(1))
        self.bind_all("<Shift-F2>", lambda e: self._跳书签(-1))
        self.bind_all("<F11>", lambda e: self._切专注())
        self.bind_all("<Control-grave>", lambda e: self._切输出面板())
        self.bind_all("<Escape>", lambda e: self._按Esc())

    # ------------------------------------------------------------ 编辑器事件
    def _滚编辑(self, *a):
        self.编辑.yview(*a)

    def _同步行号(self, 首, 末):
        self.竖条.set(首, 末)
        self.行号.yview_moveto(首)

    def _当按键(self, event=None):
        self._更行号()
        self._更光标()
        self._排高亮()
        self._括号匹配()
        self._排迷你地图()
        if self.多光标:
            self._画多光标()
        self._排大纲()

    # ------------------------------------------------------------ 关键词补全（0.12.1）
    def _补全数据(self):
        if self.补全源 is None:
            原 = []
            try:
                with open(补全表路径, encoding="utf-8") as f:
                    原 = json.load(f)
            except (OSError, ValueError, TypeError):
                原 = []
            self.补全源 = [r for r in 原
                          if isinstance(r, list) and len(r) >= 5 and isinstance(r[0], str)]
        return self.补全源

    def _补全可见(self):
        return bool(self.补全框 is not None and self.补全框.winfo_ismapped())

    def _补全在字串里(self, 前):
        """光标前那段里，如果正处在文本 / 注释中，就别补全。"""
        在文 = False
        转 = False
        for ch in 前:
            if 转:
                转 = False
                continue
            if ch == "\\":
                转 = True
                continue
            if ch in "\"'":
                在文 = not 在文
                continue
            if ch == "#" and not 在文:
                return True
        return 在文

    def _补全词(self):
        光标 = self.编辑.index("insert")
        行首 = 光标.split(".")[0] + ".0"
        前 = self.编辑.get(行首, 光标)
        m = 补全词形.search(前)
        return (m.group(0) if m else ""), 前

    def _补全候选(self, 词, 前缀):
        权重 = self.设置.get("补全权重") or {}
        项 = []
        低 = 词.lower()
        for 行 in self._补全数据():
            名, 全, 首, 类别, 基 = 行[0], 行[1], 行[2], 行[3], 行[4]
            分全 = 行[5] if len(行) > 5 else 全
            分首 = 行[6] if len(行) > 6 else 首
            if 前缀:
                if not 名.startswith(前缀 + "."):
                    continue
                分 = 名.split(".", 1)[1]
            else:
                if "." in 名:
                    continue
                分 = 名
            if 词:
                if 分.startswith(词):
                    pass
                elif 词.isascii() and (分全.startswith(低) or 分首.startswith(低)):
                    pass
                else:
                    continue
            用 = int(权重.get(名, 0) or 0)
            句 = 行[7] if len(行) > 7 else ""
            项.append((-(int(基) + 24 * 用), len(名), 名, 类别, 句))
        项.sort()
        return [(名, 类别, 句) for _, _, 名, 类别, 句 in 项]

    def _补全键(self, event=None):
        if event is not None and event.keysym in ("Down", "Up", "Prior", "Next"):
            return
        try:
            self._补全刷新()
        except tk.TclError:
            pass

    def _补全刷新(self):
        if not self.设置.get("补全", True):
            self._补全藏()
            return
        词, 前 = self._补全词()
        if not 词 or len(词) > 12 or self._补全在字串里(前):
            self._补全藏()
            return
        头 = 前[:len(前) - len(词)]
        m = 补全模块头.search(头)
        前缀 = m.group(1) if m else ""
        项们 = self._补全候选(词, 前缀)
        if not 项们:
            self._补全藏()
            return
        b = self.编辑.bbox("insert")
        if not b:
            self._补全藏()
            return
        self.补全项们 = 项们
        self._建补全框()
        列 = self.补全列表
        列.configure(bg=色["面板"], fg=色["面板行"], selectbackground=色["选中"],
                    selectforeground="#ffffff", font=(self.字体, self.字号))
        self.补全框.configure(bg=色["边框"])
        列.delete(0, "end")
        for i, (名, 类别, 句) in enumerate(项们):
            尾 = "   · " + 类别 if 类别 and "." in 名 else ""
            if 句:
                尾 += "   " + (句 if len(句) <= 22 else 句[:21] + "…")
            列.insert("end", f"{i + 1:>2} {名}" + 尾)
        高 = min(len(项们), 补全露几行)
        列.configure(height=高)
        列.selection_clear(0, "end")
        列.selection_set(0)
        列.activate(0)
        最宽 = max(len(项[0]) + (len(项[2]) + 6 if 项[2] else 0) for 项 in 项们)
        宽 = max(160, int((min(最宽, 46) + 9) * self.字号 * 1.15) + 18)
        x = self.编辑.winfo_rootx() + b[0]
        y = self.编辑.winfo_rooty() + b[1] + b[3] + 2
        屏宽 = self.winfo_screenwidth()
        屏高 = self.winfo_screenheight()
        x = max(0, min(x, 屏宽 - 宽 - 8))
        if y + 高 * (self.字号 + 8) > 屏高 - 40:
            y = max(0, y - b[3] - 高 * (self.字号 + 8) - 6)
        if len(项们) > 补全露几行:
            self.补全滚.pack(side="right", fill="y")
            y = y
        else:
            self.补全滚.pack_forget()
        self.补全框.geometry(f"{宽}x{高 * (self.字号 + 10) + 4}+{x}+{y}")
        self.补全框.deiconify()
        self.补全框.lift()

    def _建补全框(self):
        if self.补全框 is not None:
            return
        框 = tk.Toplevel(self)
        框.wm_overrideredirect(True)
        框.attributes("-topmost", True)
        框.configure(bg=色["边框"])
        列 = tk.Listbox(框, height=补全露几行, activestyle="none", exportselection=False,
                        highlightthickness=0, borderwidth=0, bd=0,
                        bg=色["面板"], fg=色["面板行"], font=(self.字体, self.字号))
        滚 = tk.Scrollbar(框, orient="vertical", command=列.yview, width=10, bd=0)
        列.configure(yscrollcommand=滚.set)
        列.pack(side="left", fill="both", expand=True)
        列.bind("<ButtonRelease-1>", lambda e: self._补全落())
        列.bind("<MouseWheel>", lambda e: (列.yview_scroll(-1 if e.delta > 0 else 1, "units"), "break")[1])
        self.补全框, self.补全列表, self.补全滚 = 框, 列, 滚

    def _补全藏(self):
        if self.补全框 is not None:
            try:
                self.补全框.withdraw()
            except tk.TclError:
                pass
        self.补全项们 = []

    def _补全移(self, 步):
        if not self._补全可见():
            return None
        列 = self.补全列表
        总数 = 列.size()
        if not 总数:
            return "break"
        选中 = 列.curselection()
        位 = (int(选中[0]) if 选中 else -1) + 步
        位 = max(0, min(总数 - 1, 位))
        列.selection_clear(0, "end")
        列.selection_set(位)
        列.activate(位)
        列.see(位)
        return "break"

    def _补全下(self, event=None):
        return self._补全移(1)

    def _补全上(self, event=None):
        return self._补全移(-1)

    def _补全数字(self, event):
        """弹层开着时敲 1～9（0 = 第 10 个）就收下那一项；回车还是换行。"""
        if not self._补全可见():
            return None
        字 = getattr(event, "char", "") or ""
        if len(字) != 1 or 字 not in "0123456789":
            return None
        位 = 10 if 字 == "0" else int(字)
        if 位 > len(self.补全项们):
            return None
        return self._补全落(位 - 1)

    def _补全落(self, 位=None):
        """把候选写进正文，并给它加一点「常用度」。位置不给就用高亮那一项。"""
        if not self._补全可见() or not self.补全项们:
            return None
        if 位 is None:
            选中 = self.补全列表.curselection()
            位 = int(选中[0]) if 选中 else 0
        if 位 < 0 or 位 >= len(self.补全项们):
            return "break"
        名 = self.补全项们[位][0]
        # 位置一律以「此刻」的光标为准，而且先把起点解析成绝对下标再动文本。
        # 坑：写成 "3.2-2c" 这种相对式子，等词被删掉后 Tk 会重新解析——
        # 行短了就把位置钳到行尾，再往上一行退，于是插到上一次的位置、甚至插进字符串里。
        词, 前 = self._补全词()
        if self._补全在字串里(前):
            self._补全藏()
            return "break"
        光标 = self.编辑.index("insert")
        起点 = self.编辑.index("%s-%dc" % (光标, len(词))) if 词 else 光标
        self.编辑.delete(起点, 光标)
        self.编辑.insert(起点, 名)
        终点 = self.编辑.index("%s+%dc" % (起点, len(名)))
        self.编辑.mark_set("insert", 终点)
        self.编辑.see("insert")
        权重 = self.设置.get("补全权重")
        if not isinstance(权重, dict):
            权重 = {}
        权重[名] = int(权重.get(名, 0) or 0) + 1
        self.设置["补全权重"] = 权重
        self._补全藏()
        self._写配置()
        self._当按键()
        self._状态("补全：" + 名)
        return "break"

    def _按Esc(self):
        if self._补全可见():
            self._补全藏()
            return
        if self.查找框.winfo_ismapped():
            self._关查找条()
            return
        if self.多光标:
            self._清多光标()
            self._状态("多光标已清掉")
            return

    def _开正则面板(self):
        self._查找条(替换=True)
        if hasattr(self, "正则变量"):
            self.正则变量.set(True)
        self._找下一个(从头=True)
        self._状态("正则替换面板：写模式，回车找下一个，\1 \2 可以回填分组")

    # ------------------------------------------------------------ 括号匹配 / 自动配对
    def _括号匹配(self):
        """光标前/后那个括号的「另一半」一起点亮。"""
        w = self.编辑
        w.tag_remove("括号对", "1.0", "end")
        if not self.设置.get("括号匹配", True):
            return
        配 = {"(": ")", ")": "(", "[": "]", "]": "[", "{": "}", "}": "{",
             "（": "）", "）": "（", "【": "】", "】": "【", "「": "」", "」": "「"}
        闭们 = set(")]}）】」")
        位 = w.index("insert")
        左位 = w.index("insert-1c")
        左 = w.get(左位, 位)
        右位 = 位
        右 = w.get(位, w.index("insert+1c"))
        目标对 = None
        if 左 in 配:
            目标对 = (左位, 左, -1)
        elif 右 in 配:
            目标对 = (右位, 右, 1)
        if 目标对 is None:
            return
        起位, 字, _方 = 目标对
        目标 = 配[字]
        向 = -1 if 字 in 闭们 else 1
        i = 1
        while i <= 3000:
            探 = f"{起位}{'+' if 向 > 0 else '-'}{i}c"
            try:
                探位 = w.index(探)
            except tk.TclError:
                break
            文 = w.get(探位, w.index(f"{探位}+1c"))
            if not 文 or 文 == "\n":
                break
            if 文 == 目标:
                w.tag_add("括号对", 起位, w.index(f"{起位}+1c"))
                w.tag_add("括号对", 探位, w.index(f"{探位}+1c"))
                break
            i += 1

    def _自动配对(self, event):
        if not self.设置.get("自动配对", True):
            return None
        if event.state & 0x4:                    # Ctrl 按下就不管
            return None
        配 = {"(": ")", "[": "]", "{": "}", "（": "）", "【": "】", "「": "」",
             '"': '"', "'": "'"}
        if event.char not in 配:
            return None
        w = self.编辑
        右 = 配[event.char]
        w.insert("insert", event.char + 右)
        w.mark_set("insert", "insert-1c")
        self._当按键()
        return "break"

    def _退格配对(self, event):
        if not self.设置.get("自动配对", True):
            return None
        w = self.编辑
        前 = w.get("insert-1c", "insert")
        后 = w.get("insert", "insert+1c")
        if (前, 后) in {("(", ")"), ("[", "]"), ("{", "}"), ("（", "）"), ("【", "】"),
                        ("「", "」"), ('"', '"'), ("'", "'")}:
            w.delete("insert-1c", "insert+1c")
            self._当按键()
            return "break"
        return None

    # ------------------------------------------------------------ 书签
    def _切换书签(self):
        行 = int(self.编辑.index("insert").split(".")[0])
        if 行 in self.书签:
            self.书签.discard(行)
            self._状态(f"去掉第 {行} 行书签")
        else:
            self.书签.add(行)
            self._状态(f"第 {行} 行加了书签（F2 跳）")
        self._高亮()

    def _跳书签(self, 方):
        if not self.书签:
            self._状态("还没有书签（Ctrl+F2 加）")
            return
        当前 = int(self.编辑.index("insert").split(".")[0])
        排 = sorted(self.书签)
        候 = [x for x in 排 if x > 当前] if 方 > 0 else [x for x in 排 if x < 当前]
        if not 候:
            候 = 排
        self._跳转(行=(候[0] if 方 > 0 else 候[-1]), 列=1)

    def _清书签(self):
        self.书签 = set()
        self._高亮()
        self._状态("书签已全部清掉")

    def _号栏点击(self, event):
        return "break"

    def _更行号(self):
        行数 = int(self.编辑.index("end-1c").split(".")[0])
        当前 = int(self.编辑.index("insert").split(".")[0])
        点 = self.设置.get("缩进点", False)
        源码 = None
        if 点:
            源码 = self.编辑.get("1.0", "end-1c").split("\n")
        文 = []
        for i in range(1, 行数 + 1):
            号 = f"{i:>4}"
            if 点:
                层 = 0
                if i - 1 < len(源码):
                    原 = 源码[i - 1]
                    缩 = len(原) - len(原.lstrip(" \t"))
                    层 = min(4, 缩 // max(1, int(self.设置.get("缩进宽", 4))))
                号 = " " * 层 + ("·" * 层) + f" {i:>3}" if 层 else f"{i:>5}"
            if i in self.书签:
                号 = "●" + 号[-4:]
            文.append(号)
        g = self.行号
        g.config(state="normal")
        g.delete("1.0", "end")
        g.insert("1.0", "\n".join(文))
        g.config(state="disabled")
        g.tag_remove("错误号", "1.0", "end")
        g.tag_remove("当前号", "1.0", "end")
        g.tag_configure("错误号", foreground=色["错误号"], background=色["错误行"])
        g.tag_configure("当前号", foreground=色["行号当前"])
        for 行 in self.错误行集合:
            g.tag_add("错误号", f"{行}.0", f"{行}.5")
        g.tag_add("当前号", f"{当前}.0", f"{当前}.5")
        g.yview_moveto(self.编辑.yview()[0])

    def _更光标(self):
        行, 列 = self.编辑.index("insert").split(".")
        选 = ""
        try:
            if self.编辑.tag_ranges("sel"):
                起, 止 = self.编辑.index("sel.first"), self.编辑.index("sel.last")
                选数 = int(self.编辑.count(起, 止, "chars")[0])
                if 选数:
                    选 = f" · 选中 {选数} 字"
        except (tk.TclError, IndexError, TypeError):
            选 = ""
        self.光标标签.config(text=f"行 {行}, 列 {int(列) + 1}{选}")
        if getattr(self, "编码标", None) is not None:
            self.编码标.config(text=self.文件编码)
            self.换行标.config(text=self.文件换行)
        if getattr(self, "字数标签", None) is not None and self.设置.get("状态栏字数", True):
            文 = self.编辑.get("1.0", "end-1c")
            行数 = 文.count("\n") + 1
            词数 = len(re.findall(r"[A-Za-z0-9_\u4e00-\u9fff]+", 文))
            self.字数标签.config(text=f"{len(文)} 字 · {行数} 行 · {词数} 词")
        elif getattr(self, "字数标签", None) is not None:
            self.字数标签.config(text="")

    def _排高亮(self):
        self.脏 = True
        self._更标题()
        if self._高亮待办:
            self.after_cancel(self._高亮待办)
        self._高亮待办 = self.after(120, self._高亮)

    def _高亮(self):
        self._高亮待办 = None
        self._更模式()
        w = self.编辑
        源码 = w.get("1.0", "end-1c")
        for 名 in ("注释", "文本", "数字", "关键字", "类型", "内置", "桥",
                   "py关键字", "py注释", "py文本", "py底",
                   "c关键字", "c注释", "c文本", "c底", "错误行", "当前行"):
            w.tag_remove(名, "1.0", "end")

        行们 = 源码.split("\n")
        在py = False
        在c = False
        上句尾 = True          # 上一行是不是语句开头（py / c 只认语句开头）
        for i, 行 in enumerate(行们, start=1):
            st = 行.strip()
            底 = f"{i}.0"
            if 在c:
                w.tag_add("c底", f"{i}.0", f"{i}.end")
                self._涂c行(行, i)
                if st == "end" or 行.rstrip().endswith(" end"):
                    在c = False
                    上句尾 = False
                continue
            if not 在py:
                if st.startswith("py") and (len(st) == 2 or st[2].isspace()) and 上句尾:
                    在py = True
                    w.tag_add("py底", f"{i}.0", f"{i}.end")
                    self._涂py行(行, i)
                    if 行.rstrip().endswith("end"):
                        在py = False
                    上句尾 = False
                    continue
                if 上句尾 and (st == "c" or (len(st) > 1 and st[0] == "c"
                                              and st[1].isspace())):
                    在c = True
                    w.tag_add("c底", f"{i}.0", f"{i}.end")
                    self._涂c行(行, i)
                    if 行.rstrip().endswith(" end"):
                        在c = False
                    上句尾 = False
                    continue
                上句尾 = (st == "" or not 行.rstrip().endswith(("：", ":", "\\")))
                self._涂行(行, i)
            else:
                w.tag_add("py底", f"{i}.0", f"{i}.end")
                self._涂py行(行, i)
                if 行.rstrip().endswith("end"):
                    在py = False
                    上句尾 = False

        for 行 in self.错误行集合:
            w.tag_add("错误行", f"{行}.0", f"{行}.end+1c")
        for 行 in self.书签:
            w.tag_add("书签行", f"{行}.0", f"{行}.end+1c")
        当前 = self.编辑.index("insert").split(".")[0]
        w.tag_add("当前行", f"{当前}.0", f"{当前}.end+1c")
        for 名 in ("书签行", "命中", "当前命中", "当前行", "括号对", "多光标点"):
            w.tag_raise(名)
        self._更行号()
        self._排迷你地图()

    def _涂行(self, 行, i):
        占用 = []          # 注释 / 字符串占掉的区间，桥指令不往里钻
        注释起 = None
        for m in 令牌.finditer(行):
            开, 闭 = f"{i}.{m.start()}", f"{i}.{m.end()}"
            if m.group("注释"):
                self.编辑.tag_add("注释", 开, 闭)
                if 注释起 is None:
                    注释起 = m.start()
                占用.append((m.start(), m.end()))
            elif m.group("文本"):
                self.编辑.tag_add("文本", 开, 闭)
                占用.append((m.start(), m.end()))
            elif m.group("数字"):
                self.编辑.tag_add("数字", 开, 闭)
            else:
                词 = m.group("词")
                if 词 in 关键字:
                    self.编辑.tag_add("关键字", 开, 闭)
                elif 词 in 类型名:
                    self.编辑.tag_add("类型", 开, 闭)
                elif 词 in 内置名:
                    self.编辑.tag_add("内置", 开, 闭)
        for m in 桥指令.finditer(行):
            if 注释起 is not None and m.start() > 注释起:
                break
            if any(起 <= m.start() < 止 for 起, 止 in 占用):
                continue
            self.编辑.tag_add("桥", f"{i}.{m.start()}", f"{i}.{m.end()}")

    def _涂py行(self, 行, i):
        占用 = []
        注释起 = None
        for m in 令牌.finditer(行):
            开, 闭 = f"{i}.{m.start()}", f"{i}.{m.end()}"
            if m.group("注释"):
                self.编辑.tag_add("py注释", 开, 闭)
                if 注释起 is None:
                    注释起 = m.start()
                占用.append((m.start(), m.end()))
            elif m.group("文本"):
                self.编辑.tag_add("py文本", 开, 闭)
                占用.append((m.start(), m.end()))
            elif m.group("数字"):
                self.编辑.tag_add("数字", 开, 闭)
            else:
                词 = m.group("词")
                if 词 in py关键字:
                    self.编辑.tag_add("py关键字", 开, 闭)
                elif 词 == "end":
                    self.编辑.tag_add("关键字", 开, 闭)
        for m in 桥指令.finditer(行):
            if 注释起 is not None and m.start() > 注释起:
                break
            if any(起 <= m.start() < 止 for 起, 止 in 占用):
                continue
            self.编辑.tag_add("桥", f"{i}.{m.start()}", f"{i}.{m.end()}")

    def _涂c行(self, 行, i):
        """`c` 段里的 C：关键字、注释、字符串、数字，粗着色就够用。

        桥指令例外（0.9.3）：`导入幼雅` / `导出幼雅` 整行紫色，和 py 段一个待遇。
        """
        if 桥指令.search(行):
            self.编辑.tag_add("桥", f"{i}.0", f"{i}.end")
            return
        for m in c令牌.finditer(行):
            开, 闭 = f"{i}.{m.start()}", f"{i}.{m.end()}"
            if m.group("注释"):
                self.编辑.tag_add("c注释", 开, 闭)
            elif m.group("文本"):
                self.编辑.tag_add("c文本", 开, 闭)
            elif m.group("数字"):
                self.编辑.tag_add("数字", 开, 闭)
            else:
                词 = m.group("词")
                if 词 in c关键字:
                    self.编辑.tag_add("c关键字", 开, 闭)
                elif 词 == "end":
                    self.编辑.tag_add("关键字", 开, 闭)

    def _回车(self, event):
        if self._补全可见():
            # 回车保持「换行」本意；真要收当前高亮那项就 Ctrl+回车，或者直接敲编号
            if event is not None and (getattr(event, "state", 0) & 0x4):
                return self._补全落()
            self._补全藏()
        行 = self.编辑.get("insert linestart", "insert")
        缩 = re.match(r"[ \t]*", 行).group(0)
        if 行.rstrip().endswith(("：", ":", "{")):
            缩 += self.缩进
        self.编辑.insert("insert", "\n" + 缩)
        self.编辑.see("insert")
        self._当按键()
        return "break"

    def _Tab(self, event):
        if self._补全可见():
            self._补全藏()
        if self.编辑.tag_ranges("sel"):
            self._缩进选中(加=True)
        else:
            self.编辑.insert("insert", self.缩进)
        self._当按键()
        return "break"

    def _反Tab(self, event):
        self._缩进选中(加=False)
        self._当按键()
        return "break"

    def _缩进选中(self, 加):
        首 = int(self.编辑.index("sel.first").split(".")[0])
        末 = int(self.编辑.index("sel.last").split(".")[0])
        for i in range(首, 末 + 1):
            行文 = self.编辑.get(f"{i}.0", f"{i}.end")
            if 加:
                self.编辑.insert(f"{i}.0", self.缩进)
            else:
                m = re.match(r"( {1,4}|\t)", 行文)
                if m:
                    self.编辑.delete(f"{i}.0", f"{i}.{m.end()}")

    def _滚缩放(self, event):
        self._调字号(1 if event.delta > 0 else -1)
        return "break"

    def _调字号(self, 差):
        self.字号 = max(8, min(28, self.字号 + 差))
        self.设置["字号"] = self.字号
        self.编辑.config(font=(self.字体, self.字号))
        self.行号.config(font=(self.字体, self.字号))
        self._配标签()
        self._高亮()
        self._状态(f"字号 {self.字号}")
        self._写配置()

    # ------------------------------------------------------------ 大纲视图
    def _扫大纲(self):
        行们 = []
        for 号, 行文 in enumerate(self.编辑.get("1.0", "end-1c").split("\n"), 1):
            for 式, 类型 in 大纲模式:
                m = 式.match(行文)
                if m:
                    层 = len(m.group("缩")) // max(1, int(self.设置.get("缩进宽", 4)))
                    m2 = m.group("名").strip()
                    if m2:
                        行们.append((f"{'  ' * 层}{m2}   ·{类型}", 号, len(行文) - len(行文.lstrip())))
                    break
        return 行们

    def _更大纲(self):
        if not hasattr(self, "大纲列表"):
            return
        行们 = self._扫大纲()
        self.大纲列表.delete(0, "end")
        self.大纲行们 = {}
        for 项, (文字, 号, 缩) in enumerate(行们):
            self.大纲列表.insert("end", f"{号:>5}  {文字}")
            self.大纲行们[项] = 号
        self.大纲题.config(text=f"大纲（{len(行们)}）")
        self._状态(f"大纲：{len(行们)} 个声明")

    def _排大纲(self):
        if not self.设置.get("大纲", False):
            return
        if getattr(self, "_大纲待办", None):
            try:
                self.after_cancel(self._大纲待办)
            except Exception:                      # noqa: BLE001
                pass
        self._大纲待办 = self.after(260, self._更大纲)

    def _大纲点击(self, event=None):
        选 = self.大纲列表.curselection()
        if not 选:
            return
        号 = self.大纲行们.get(选[0])
        if 号:
            self._跳转(行=号, 列=1)

    # ------------------------------------------------------------ 多光标
    def _多光标切换(self, event):
        w = self.编辑
        位 = w.index(f"@{event.x},{event.y}")
        位们 = list(self.多光标)
        if 位 in 位们:
            位们.remove(位)
        else:
            位们.append(位)
        self.多光标 = 位们
        self._画多光标()
        self._状态(f"多光标：{len(self.多光标)} 个（Ctrl+点击加减，Esc 清掉）")
        return "break"

    def _画多光标(self):
        w = self.编辑
        w.tag_remove("多光标点", "1.0", "end")
        当 = w.index("insert")
        for 位 in list(self.多光标):
            if 位 == 当:
                continue
            try:
                w.tag_add("多光标点", 位, f"{位}+1c")
            except tk.TclError:
                self.多光标.remove(位)

    def _清多光标(self):
        self.多光标 = []
        self._画多光标()

    def _多光标展开(self):
        """所有光标位（含主光标），按行分组。"""
        w = self.编辑
        组 = {}
        for 位 in [w.index("insert")] + list(self.多光标):
            try:
                行文, 列文 = 位.split(".")
                组.setdefault(int(行文), set()).add(int(列文))
            except ValueError:
                continue
        return 组

    def _多光标插(self, 文):
        w = self.编辑
        组 = self._多光标展开()
        新位 = []
        for 行 in sorted(组, reverse=True):
            for 列 in sorted(组[行], reverse=True):
                w.insert(f"{行}.{列}", 文)
                新位.append(f"{行}.{列 + len(文)}")
        if 新位:
            w.mark_set("insert", 新位[-1])
            self.多光标 = 新位[:-1]
        self._画多光标()

    def _多光标删(self, 向=-1):
        w = self.编辑
        组 = self._多光标展开()
        新位 = []
        for 行 in sorted(组, reverse=True):
            删过 = 0
            for 列 in sorted(组[行], reverse=True):
                起 = max(0, 列 + 向) if 向 < 0 else 列
                止 = 列 if 向 < 0 else 列 + 1
                if 起 != 止:
                    w.delete(f"{行}.{起}", f"{行}.{止}")
                新位.append(f"{行}.{max(0, 列 + 向)}" if 向 < 0 else f"{行}.{列}")
            (删过)
        if 新位:
            w.mark_set("insert", 新位[-1])
            self.多光标 = 新位[:-1]
        self._画多光标()

    def _多光标键(self, event):
        if not self.多光标:
            return None
        if event.state & 0x4 or event.state & 0x8:      # Ctrl / Alt 组合键不管
            return None
        键 = event.keysym
        if 键 == "BackSpace":
            self._多光标删(-1)
            return "break"
        if 键 == "Delete":
            self._多光标删(1)
            return "break"
        文 = event.char
        if not 文 or not 文.isprintable():
            return None
        if 文 == "\t":
            return None
        self._多光标插(文)
        return "break"

    # ------------------------------------------------------------ 查找替换
    def _查找条(self, 替换=True):
        self.查找框.pack(fill="x", before=self.编辑.master)
        if not 替换:
            self.替换输入.pack_forget()
            for 件 in self.替换标签们[1:]:
                件.pack_forget()
        else:
            self.替换输入.pack(side="left", pady=5)
            for 件 in self.替换标签们[1:]:
                件.pack(side="left", padx=2)
        self.查找输入.focus_set()
        self.查找输入.select_range(0, "end")

    def _关查找条(self):
        self.查找框.pack_forget()
        self.编辑.tag_remove("命中", "1.0", "end")
        self.编辑.tag_remove("当前命中", "1.0", "end")
        self.查找命中 = []
        self.编辑.focus_set()

    def _正则旗(self):
        旗 = re.MULTILINE
        if not self.区分变量.get() if hasattr(self, "区分变量") else False:
            旗 |= re.IGNORECASE
        return 旗

    def _全部命中(self, 词):
        """按当前模式（普通 / 正则）算出所有命中的 (起, 止)。"""
        if not 词:
            return []
        文 = self.编辑.get("1.0", "end-1c")
        行起 = [0]
        for i, 字 in enumerate(文):
            if 字 == "\n":
                行起.append(i + 1)
        import bisect

        def 到索引(偏):
            行 = bisect.bisect_right(行起, 偏) - 1
            return f"{行 + 1}.{偏 - 行起[行]}"

        if hasattr(self, "正则变量") and self.正则变量.get():
            try:
                式 = re.compile(词, self._正则旗())
            except re.error as e:
                self._状态(f"正则写错了：{e}")
                return []
            段 = [(m.start(), m.end()) for m in 式.finditer(文)]
        else:
            区分 = not (hasattr(self, "区分变量") and not self.区分变量.get())
            全词 = hasattr(self, "全词变量") and self.全词变量.get()
            段 = [(偏, 偏 + len(词)) for 偏 in _逐字命中(文, 词, 区分, 全词)]
        return [(到索引(a), 到索引(b)) for a, b in 段]

    def _找下一个(self, 从头=False):
        词 = self.查找输入.get()
        self.编辑.tag_remove("命中", "1.0", "end")
        self.编辑.tag_remove("当前命中", "1.0", "end")
        self.查找命中 = []
        if not 词:
            return
        self.查找命中 = self._全部命中(词)
        for 位, 末 in self.查找命中:
            self.编辑.tag_add("命中", 位, 末)
        if not self.查找命中:
            self._状态(f"没找到「{词}」")
            if hasattr(self, "计数字"):
                self.计数字.config(text="0 处")
            return
        self.查找序号 = 0 if 从头 else (self.查找序号 + 1) % len(self.查找命中)
        位, 末 = self.查找命中[self.查找序号]
        self.编辑.tag_add("当前命中", 位, 末)
        self.编辑.mark_set("insert", 位)
        self.编辑.see(位)
        if hasattr(self, "计数字"):
            self.计数字.config(text=f"{self.查找序号 + 1}/{len(self.查找命中)}")
        self._状态(f"「{词}」共 {len(self.查找命中)} 处，第 {self.查找序号 + 1} 处")

    def _找上一个(self):
        if not self.查找命中:
            self._找下一个(从头=True)
            return
        self.查找序号 = (self.查找序号 - 1) % len(self.查找命中)
        self.编辑.tag_remove("当前命中", "1.0", "end")
        位, 末 = self.查找命中[self.查找序号]
        self.编辑.tag_add("当前命中", 位, 末)
        self.编辑.mark_set("insert", 位)
        self.编辑.see(位)
        if hasattr(self, "计数字"):
            self.计数字.config(text=f"{self.查找序号 + 1}/{len(self.查找命中)}")

    def _替换一个(self):
        词, 换 = self.查找输入.get(), self.替换输入.get()
        if self.编辑.tag_ranges("当前命中"):
            首, 末 = self.编辑.tag_ranges("当前命中")
            原文 = self.编辑.get(首, 末)
            if hasattr(self, "正则变量") and self.正则变量.get() and 词:
                try:
                    新 = re.sub(词, 换, 原文, count=1, flags=self._正则旗())
                except re.error as e:
                    self._状态(f"正则写错了：{e}")
                    return
            else:
                新 = 换
            self.编辑.delete(首, 末)
            self.编辑.insert(首, 新)
        self._找下一个()

    def _替换全部(self):
        词, 换 = self.查找输入.get(), self.替换输入.get()
        if not 词:
            return
        文 = self.编辑.get("1.0", "end-1c")
        if hasattr(self, "正则变量") and self.正则变量.get():
            try:
                新文, 次数 = re.subn(词, 换, 文, flags=self._正则旗())
            except re.error as e:
                self._状态(f"正则写错了：{e}")
                return
            文 = 新文
        else:
            if hasattr(self, "区分变量") and not self.区分变量.get():
                次数 = len(re.findall(re.escape(词), 文, re.IGNORECASE))
                文 = re.sub(re.escape(词), 换.replace("\\", "\\\\"), 文,
                            flags=re.IGNORECASE)
            else:
                次数 = 文.count(词)
                文 = 文.replace(词, 换)
        if not 次数:
            self._状态("没有可替换的内容")
            return
        self.编辑.delete("1.0", "end")
        self.编辑.insert("1.0", 文)
        self.编辑.edit_reset()
        self._当按键()
        self._高亮()
        self._状态(f"已替换 {次数} 处")

    def _跳行(self):
        from tkinter import simpledialog
        行 = simpledialog.askstring("跳到行", "行号：", parent=self)
        if not 行:
            return
        try:
            n = max(1, int(行))
        except ValueError:
            return
        self._跳转(行=n, 列=1)

    def _跳转(self, 行=1, 列=1):
        行 = max(1, min(行, int(self.编辑.index("end-1c").split(".")[0])))
        self.编辑.mark_set("insert", f"{行}.{max(0, 列 - 1)}")
        self.编辑.see(f"{行}.0")
        self.编辑.focus_set()
        self._更光标()
        self._高亮()

    def _切换注释(self):
        try:
            首 = int(self.编辑.index("sel.first").split(".")[0])
            末 = int(self.编辑.index("sel.last").split(".")[0])
        except tk.TclError:
            首 = 末 = int(self.编辑.index("insert").split(".")[0])
        行们 = [self.编辑.get(f"{i}.0", f"{i}.end") for i in range(首, 末 + 1)]
        要加 = not all((l.strip() == "" or l.lstrip().startswith("#")) for l in 行们)
        for i in range(末, 首 - 1, -1):
            行文 = self.编辑.get(f"{i}.0", f"{i}.end")
            if 要加:
                空 = len(行文) - len(行文.lstrip())
                self.编辑.insert(f"{i}.{空}", "# ")
            else:
                p = 行文.find("#")
                if p >= 0:
                    删 = 2 if 行文[p:p + 2] == "# " else 1
                    self.编辑.delete(f"{i}.{p}", f"{i}.{p + 删}")
        self._当按键()
        self._高亮()

    # ------------------------------------------------------------ 文件
    def _更标题(self):
        名 = os.path.basename(self.路径) if self.路径 else "未命名.zwyy"
        星 = " •" if self.脏 else ""
        页, 档 = self._页面类型()
        型 = f"涂鸦页 · {档}" if 页 == "涂鸦页" else "工程文件"
        self.title(f"{名}{星} — {型} — 幼雅 IDE {self.版本}")
        self._更模式()

    def _页面类型(self):
        """只看第 1 行：有 `特殊声明` 就是涂鸦页，没有就是工程文件。"""
        try:
            from zwyy.助写 import 页面类型
            return 页面类型(self.编辑.get("1.0", "1.end"))
        except Exception:                      # noqa: BLE001
            return "工程文件", ""

    def _更模式(self):
        标 = getattr(self, "模式标", None)
        if 标 is None:
            return
        页, 档 = self._页面类型()
        if 页 == "涂鸦页":
            标.config(text=f"涂鸦页 · {档}", fg=色["成功"])
        else:
            标.config(text="工程文件", fg="#ffffff")

    def _新文件(self, 询问=True):
        if 询问 and not self._可丢弃():
            return
        self.编辑.delete("1.0", "end")
        self.编辑.insert("1.0", 模板)
        self.编辑.edit_reset()
        self.路径 = None
        self.脏 = False
        self.错误行集合 = set()
        self.书签 = set()
        self._更标题()
        self._高亮()
        self._状态("新建文件")
        self.编辑.focus_set()

    def _新建涂鸦页(self, 档="幼儿"):
        """孩子用的一页：第 1 行就是声明，写完就能一句一句被翻译。"""
        if not self._可丢弃():
            return
        self.编辑.delete("1.0", "end")
        self.编辑.insert("1.0", f"特殊声明 {档}\n\n我要在屏幕显示你好\n")
        self.编辑.edit_reset()
        self.路径 = None
        self.脏 = False
        self.错误行集合 = set()
        self.书签 = set()
        self._更标题()
        self._高亮()
        self._更模式()
        self._状态(f"新建涂鸦页（{档}）：想干什么就照说话写，我一行一行给你翻")
        self.编辑.focus_set()

    def _可丢弃(self):
        if not self.脏:
            return True
        r = messagebox.askyesnocancel("还没保存", "当前文件有改动，先保存吗？", parent=self)
        if r is None:
            return False
        if r:
            return self._保存()
        return True

    def _打开(self, 路径=None):
        if not self._可丢弃():
            return
        if 路径 is None:
            初 = 示例目录 if os.path.isdir(示例目录) else 根目录
            路径 = filedialog.askopenfilename(
                parent=self, title="打开幼雅程序", initialdir=初,
                filetypes=[("幼雅程序", "*.zwyy"), ("所有文件", "*.*")])
        if not 路径:
            return
        try:
            with open(路径, "rb") as f:
                原字节 = f.read()
        except OSError as e:
            messagebox.showerror("打不开", f"{路径}\n{e}", parent=self)
            return
        # 二进制/超大文件不硬塞进编辑框：以前拖进来就是满屏乱码 + 卡住
        if b"\x00" in 原字节[:4096]:
            messagebox.showinfo("这是二进制文件",
                                f"{os.path.basename(路径)} 不是文本（幼雅程序/文本才能编辑）。",
                                parent=self)
            return
        if len(原字节) > 8 * 1024 * 1024 and not messagebox.askyesno(
                "文件很大", f"{len(原字节) // 1024 // 1024} MB，打开可能有点卡，继续？",
                parent=self):
            return
        # 编码按三档试：UTF-8(BOM) → UTF-8 → GBK。Windows 上别人给的文件多半是 GBK，
        # 以前一律按 UTF-8 读，中文会读成乱码；读进来之后保存要按原样写回去。
        文, 编码, 换行 = _解码(原字节)
        self.文件编码 = 编码
        self.文件换行 = 换行
        self.编辑.delete("1.0", "end")
        self.编辑.insert("1.0", 文)
        self.编辑.edit_reset()
        self.路径 = 路径
        self.脏 = False
        self.错误行集合 = set()
        self.书签 = set()
        self._更标题()
        self._高亮()
        self._更光标()
        self._记最近(路径)
        self._状态(f"已打开 {os.path.basename(路径)}")
        self.编辑.focus_set()

    def _重载(self):
        """Ctrl+R：把磁盘上的文件重新读进来（外面改过它的时候用）。"""
        if not self.路径:
            self._状态("还没存过盘，没得重载")
            return
        if self.脏 and not messagebox.askyesno(
                "重新载入", "编辑区有改动，重新载入会丢掉它们。继续？", parent=self):
            return
        路径 = self.路径
        try:
            with open(路径, "rb") as f:
                原字节 = f.read()
        except OSError as e:
            messagebox.showerror("读不了", f"{路径}\n{e}", parent=self)
            return
        文, self.文件编码, self.文件换行 = _解码(原字节)
        self.编辑.delete("1.0", "end")
        self.编辑.insert("1.0", 文)
        self.编辑.edit_reset()
        self.脏 = False
        self.错误行集合 = set()
        self._更标题()
        self._高亮()
        self._状态("已重新载入")

    def _打开所在目录(self):
        目录 = os.path.dirname(self.路径) if self.路径 else 根目录
        try:
            _打开系统(目录)
        except Exception as e:                          # noqa: BLE001
            messagebox.showinfo("这里", f"{目录}\n（{e}）", parent=self)

    def _保存(self, 另存=False):
        路径 = self.路径
        if 另存 or not 路径:
            初 = 根目录
            if self.路径:
                初 = os.path.dirname(self.路径)
            elif os.path.isdir(os.path.join(os.path.expanduser("~"), "Desktop", "幼雅代码")):
                初 = os.path.join(os.path.expanduser("~"), "Desktop", "幼雅代码")
            路径 = filedialog.asksaveasfilename(
                parent=self, title="保存幼雅程序", initialdir=初,
                defaultextension=".zwyy", initialfile=os.path.basename(self.路径) if self.路径 else "未命名.zwyy",
                filetypes=[("幼雅程序", "*.zwyy"), ("所有文件", "*.*")])
            if not 路径:
                return False
        try:
            if self.设置.get("保存去尾空格", True):
                原 = self.编辑.get("1.0", "end-1c")
                净 = "\n".join(x.rstrip() for x in 原.split("\n"))
                if 净 != 原:
                    self.编辑.delete("1.0", "end")
                    self.编辑.insert("1.0", 净)
                    self.编辑.edit_reset()
            # 覆盖别人的文件之前先留一份 .bak（只留最近一次，不堆垃圾）
            if self.设置.get("保存备份", True) and os.path.exists(路径) and not 另存:
                try:
                    with open(路径, "rb") as 旧:
                        旧字节 = 旧.read()
                    with open(路径 + ".bak", "wb") as 备:
                        备.write(旧字节)
                except OSError:
                    pass        # 备份失败不能拦住保存本身
            # 换行按文件原样写回：CRLF 的文件保存后仍是 CRLF，不会整文件变成 LF
            with open(路径, "w", encoding="utf-8" if self.文件编码 != "GBK" else "gbk",
                      newline=("\r\n" if self.文件换行 == "CRLF" else "\n")) as f:
                f.write(self.编辑.get("1.0", "end-1c"))
        except OSError as e:
            messagebox.showerror("保存失败", f"{路径}\n{e}", parent=self)
            return False
        self.路径 = 路径
        self.脏 = False
        self._清草稿()
        self._更标题()
        self._记最近(路径)
        self._状态(f"已保存 {os.path.basename(路径)}")
        return True

    # ------------------------------------------------------------ 草稿与崩溃恢复（0.12.40）
    # 每 60 秒把没保存的内容写一份到 临时/自动保存/，下次开 IDE 时比对磁盘：
    # 磁盘上没有/不一样，就问一句「恢复吗」。断电、蓝屏、手滑关窗都能捞回来。
    def _草稿目录(self):
        目 = os.path.join(根目录, "临时", "自动保存")
        os.makedirs(目, exist_ok=True)
        return 目

    def _草稿路径(self):
        if self.路径:
            名 = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]", "_", self.路径)[-120:]
        else:
            名 = "未命名"
        return os.path.join(self._草稿目录(), 名 + ".json")

    def _写草稿(self):
        文 = self.编辑.get("1.0", "end-1c")
        if not 文.strip():
            return
        档 = {"路径": self.路径 or "", "文": 文, "编码": self.文件编码,
              "换行": self.文件换行, "时间": time.strftime("%Y-%m-%d %H:%M:%S")}
        try:
            with open(self._草稿路径(), "w", encoding="utf-8") as f:
                json.dump(档, f, ensure_ascii=False)
            self._草稿文件 = self._草稿路径()
        except OSError:
            pass

    def _清草稿(self):
        for 路 in (self._草稿文件, self._草稿路径(),
                   os.path.join(self._草稿目录(), "未命名.json")):
            try:
                if 路 and os.path.exists(路):
                    os.remove(路)
            except OSError:
                pass
        self._草稿文件 = None

    def _自动保存开始(self):
        if self.设置.get("自动保存草稿", True):
            self._自动保存一遍()

    def _自动保存一遍(self):
        try:
            if self.设置.get("自动保存草稿", True) and self.脏:
                self._写草稿()
        finally:
            self.after(60000, self._自动保存一遍)

    def _查草稿(self):
        目 = self._草稿目录()
        try:
            名们 = sorted(os.listdir(目))
        except OSError:
            return
        有 = []
        for 名 in 名们:
            if not 名.endswith(".json"):
                continue
            全 = os.path.join(目, 名)
            try:
                with open(全, "r", encoding="utf-8") as f:
                    档 = json.load(f)
            except (OSError, ValueError):
                continue
            路径, 文, 时刻 = 档.get("路径", ""), 档.get("文", ""), 档.get("时间", "")
            if not isinstance(文, str) or not 文.strip():
                continue
            盘 = None
            if 路径 and os.path.exists(路径):
                try:
                    with open(路径, "rb") as f:
                        盘 = _解码(f.read())[0]
                except OSError:
                    盘 = None
            if 盘 == 文:
                try:
                    os.remove(全)            # 早就正常存过盘了，草稿是多余的
                except OSError:
                    pass
                continue
            有.append((全, 路径, 文, 时刻))
        if not 有:
            return
        说 = "、".join(os.path.basename(p) if p else "未命名" for _, p, _, _ in 有[:5])
        if not messagebox.askyesno(
                "有没保存的草稿",
                f"上次没正常退出，留下了 {len(有)} 份草稿：\n{说}\n\n现在打开最后一份吗？",
                parent=self):
            return
        全, 路径, 文, 时刻 = 有[-1]
        self.编辑.delete("1.0", "end")
        self.编辑.insert("1.0", 文)
        self.编辑.edit_reset()
        self.路径 = 路径 or None
        self.脏 = True
        self._更标题()
        self._高亮()
        self._更光标()
        self._状态(f"已恢复草稿（{时刻}）")

    # ------------------------------------------------------------ 跳到定义 / 右键菜单（0.12.40）
    def _光标词(self):
        """光标所在的那个名字：中文/字母/数字/下划线连着的一串。"""
        位 = self.编辑.index("insert")
        行文 = self.编辑.get(f"{位} linestart", f"{位} lineend")
        列 = int(位.split(".")[1])
        字 = re.compile(r"[0-9A-Za-z_\u4e00-\u9fff]")
        起 = 列
        while 起 > 0 and 字.match(行文[起 - 1]):
            起 -= 1
        止 = 列
        while 止 < len(行文) and 字.match(行文[止]):
            止 += 1
        return 行文[起:止]

    def _跳到定义(self):
        词 = self._光标词()
        if not 词:
            self._状态("光标不在名字上")
            return
        全文 = self.编辑.get("1.0", "end-1c")
        行号 = int(self.编辑.index("insert").split(".")[0])
        当前 = sum(len(x) + 1 for x in 全文.split("\n")[:行号 - 1])
        目标 = _找定义位置(全文, 词, 当前)
        if 目标 is None:
            self._状态(f"本文件没找到「{词}」的定义")
            return
        行 = 全文.count("\n", 0, 目标) + 1
        self.编辑.mark_set("insert", f"{行}.0")
        self.编辑.see(f"{行}.0")
        self._状态(f"跳到「{词}」的定义：第 {行} 行")

    def _右键菜单(self, 事件):
        菜 = tk.Menu(self, tearoff=0)
        有选 = bool(self.编辑.tag_ranges("sel"))
        菜.add_command(label="撤销", accelerator="Ctrl+Z",
                     command=lambda: self.编辑.event_generate("<<Undo>>"))
        菜.add_command(label="重做", accelerator="Ctrl+Y",
                     command=lambda: self.编辑.event_generate("<<Redo>>"))
        菜.add_separator()
        菜.add_command(label="剪切", accelerator="Ctrl+X",
                     command=lambda: self.编辑.event_generate("<<Cut>>"))
        菜.add_command(label="复制", accelerator="Ctrl+C",
                     command=lambda: self.编辑.event_generate("<<Copy>>"))
        菜.add_command(label="粘贴", accelerator="Ctrl+V",
                     command=lambda: self.编辑.event_generate("<<Paste>>"))
        菜.add_separator()
        菜.add_command(label="查找选中", command=self._查找选中,
                     state=("normal" if 有选 else "disabled"))
        菜.add_command(label="跳到定义", accelerator="F12", command=self._跳到定义)
        菜.add_command(label="切换注释", accelerator="Ctrl+/", command=self._切换注释)
        菜.add_separator()
        菜.add_command(label="保存", accelerator="Ctrl+S", command=self._保存)
        try:
            菜.tk_popup(事件.x_root, 事件.y_root)
        finally:
            菜.grab_release()

    def _查找选中(self):
        选 = self.编辑.get("sel.first", "sel.last") if self.编辑.tag_ranges("sel") else ""
        self._查找条(替换=False)
        self.查找输入.delete(0, "end")
        self.查找输入.insert(0, 选.replace("\n", " "))
        self._找下一个(从头=True)

    # ------------------------------------------------------------ 运行
    def _环境(self):
        env = dict(os.environ)
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        路径 = env.get("PATH", "")
        for 候选 in (r"D:\dev\msys64\ucrt64\bin", r"C:\msys64\ucrt64\bin"):
            if os.path.isdir(候选) and 候选 not in 路径:
                路径 = 候选 + os.pathsep + 路径
        env["PATH"] = 路径
        return env

    def _临时源码(self):
        if self.路径:
            目录 = os.path.dirname(self.路径)
        else:
            目录 = os.path.join(os.path.expanduser("~"), "Desktop", "幼雅代码")
            os.makedirs(目录, exist_ok=True)
        路径 = os.path.join(目录, f"_ide_{os.getpid()}.zwyy")
        with open(路径, "w", encoding="utf-8", newline="\n") as f:
            f.write(self.编辑.get("1.0", "end-1c"))
        return 路径

    def _查帮助(self):
        """菜单「帮助 → 查帮助…」：问一个名字，把 `帮助 名字` 的内容打到输出面板。"""
        if self.当前进程 is not None:
            self._状态("上一次还在跑，先按停止")
            return
        from tkinter import simpledialog
        名 = simpledialog.askstring("幼雅 帮助",
                                    "查什么？（比如 显示 / 区间 / 时间.现在；留空看总览）",
                                    parent=self)
        if 名 is None:
            return
        名 = 名.strip()
        源代码 = "帮助" + ((" " + 名) if 名 else "") + "\n"
        临时 = os.path.join(tempfile.gettempdir(), f"幼雅帮助_{os.getpid()}.zwyy")
        try:
            with open(临时, "w", encoding="utf-8", newline="\n") as f:
                f.write(源代码)
        except OSError as e:
            messagebox.showerror("写临时文件失败", str(e), parent=self)
            return
        self._开跑条()
        self._执行(_幼雅命令("运行", 临时),
                  命令名=f"帮助 {名}" if 名 else "帮助（总览）", 清理=[临时])

    # ------------------------------------------------ 闻声转义（0.12.10）
    def _闻声转义(self):
        """双页面：左边是孩子说的话（涂鸦），右边是我们替他写正的代码（助写）。

        右页能一键换成编辑器里的代码、能存成「作品」文件 —— 那是他的成就。
        """
        sys.path.insert(0, 根目录)
        try:
            from zwyy.助写 import 转义, 页面类型
        except Exception as e:                       # noqa: BLE001
            messagebox.showerror("闻声转义", f"助写模块没加载上：{e}")
            return
        页, 档 = 页面类型(self.编辑.get("1.0", "1.end"))
        if 页 != "涂鸦页":
            要 = messagebox.askyesno(
                "这一页不是涂鸦页",
                "第 1 行没有 `特殊声明`，所以这一页是工程文件，我不改它。\n\n"
                "要把它变成涂鸦页吗？我会在第 1 行加上 `特殊声明 幼儿`，"
                "然后你想怎么写都行。",
                parent=self)
            if not 要:
                return
            self.编辑.insert("1.0", "特殊声明 幼儿\n\n")
            档 = "幼儿"
            self._更标题()
        窗 = tk.Toplevel(self)
        窗.title("闻声转义 · 涂鸦页 / 助写页")
        窗.geometry("1040x600")
        窗.transient(self)
        提示条 = tk.Label(窗, anchor="w", justify="left",
                         text="左边照你怎么说话写，右边是能跑的幼雅。第 1 行要写 "
                              "`特殊声明 幼儿`（或 少年 / 青年）。")
        提示条.pack(fill="x", padx=8, pady=(6, 2))
        格 = tk.Frame(窗)
        格.pack(fill="both", expand=True, padx=8)
        格.columnconfigure(0, weight=1, uniform="s")
        格.columnconfigure(1, weight=1, uniform="s")
        格.rowconfigure(1, weight=1)
        tk.Label(格, text="涂鸦页（你写的）", anchor="w").grid(row=0, column=0, sticky="ew")
        tk.Label(格, text="助写页（能跑的代码）", anchor="w").grid(row=0, column=1, sticky="ew")
        左 = tk.Text(格, wrap="word", undo=True, font=("Consolas", max(9, int(getattr(self, "字号", 12))), "normal"))
        右 = tk.Text(格, wrap="none", font=("Consolas", max(9, int(getattr(self, "字号", 12))), "normal"),
                     bg=色["面板"], fg=色["面板行"])
        左.grid(row=1, column=0, sticky="nsew", padx=(0, 4))
        右.grid(row=1, column=1, sticky="nsew", padx=(4, 0))

        def 停手了(event=None):
            """边写边看：停手 350 毫秒就重算变的那几行。"""
            左.edit_modified(False)
            待 = getattr(窗, "_待算", None)
            if 待:
                窗.after_cancel(待)
            窗._待算 = 窗.after(350, 转一下)

        左.bind("<<Modified>>", 停手了)
        原文 = self.文本.get("1.0", "end-1c")
        左.insert("1.0", 原文 if 原文.strip() else "特殊声明 幼儿\n\n我要在屏幕显示你好\n")
        状态 = tk.Label(窗, text="", anchor="w")
        状态.pack(fill="x", padx=8, pady=(2, 0))

        from zwyy.增量 import 增量助写
        引擎 = 增量助写()

        def 转一下():
            """只算变的那几行：孩子写一行，我们读一行。"""
            try:
                结果 = 引擎.喂(左.get("1.0", "end-1c"))
            except Exception as e:                   # noqa: BLE001
                状态.config(text=f"没转成：{type(e).__name__}: {e}")
                return
            新码 = 引擎.代码
            if 右.get("1.0", "end-1c") != 新码:
                右.delete("1.0", "end")
                右.insert("1.0", 新码)
            验 = 引擎.能跑吗()
            状态.config(text=f"重算 {结果['改了几行']} 行"
                              f"（{结果['耗时'] * 1000:.0f} ms）· "
                              + ("现在能跑" if 验["通过"] else "还差一点")
                              + (f"　要我兜底补：{('；'.join(验['补过']))}" if 验["补过"] else ""))

        def 放进编辑器():
            结果代码 = 右.get("1.0", "end-1c")
            self.文本.delete("1.0", "end")
            self.文本.insert("1.0", 结果代码)
            状态.config(text="已经换成助写后的代码 —— F5 就能跑。")
            窗.destroy()

        def 存作品():
            try:
                路径 = filedialog.asksaveasfilename(
                    parent=窗, defaultextension=".zwyy",
                    filetypes=[("幼雅程序", "*.zwyy"), ("所有文件", "*.*")],
                    initialfile="我的作品.zwyy")
                if not 路径:
                    return
                代码 = 右.get("1.0", "end-1c")
                尾 = "\n\n# ── 我原来写的样子 ──\n" + "".join(
                    "# " + 行 + "\n" for 行 in 左.get("1.0", "end-1c").splitlines())
                with open(路径, "w", encoding="utf-8", newline="\n") as f:
                    # `特殊声明` 得占第 1 行，所以代码在前，说明和涂鸦垫在后面
                    f.write(代码.strip() + "\n" + 尾
                            + "\n# —— 我的作品，幼雅助写替我写正的，直接能跑。\n")
                状态.config(text=f"作品存好了：{路径}")
            except Exception as e:                   # noqa: BLE001
                状态.config(text=f"没存成：{type(e).__name__}: {e}")

        条 = tk.Frame(窗)
        条.pack(fill="x", padx=8, pady=6)
        tk.Button(条, text="转一下（闻声转义）", command=转一下).pack(side="left")
        tk.Button(条, text="放进编辑器继续改", command=放进编辑器).pack(side="left", padx=6)
        tk.Button(条, text="存成我的作品…", command=存作品).pack(side="left")
        tk.Button(条, text="关闭", command=窗.destroy).pack(side="right")
        转一下()


    def _运行(self):
        if self.当前进程 is not None:
            self._状态("上一次还在跑，先按停止")
            return
        try:
            临时 = self._临时源码()
        except OSError as e:
            messagebox.showerror("写临时文件失败", str(e), parent=self)
            return
        self._开跑条()
        self._执行(_幼雅命令("运行", 临时),
                  命令名="运行（解释器）", 清理=[临时])

    def _构建(self):
        if self.当前进程 is not None:
            self._状态("上一次还在跑，先按停止")
            return
        try:
            临时 = self._临时源码()
        except OSError as e:
            messagebox.showerror("写临时文件失败", str(e), parent=self)
            return
        可执行 = os.path.join(tempfile.gettempdir(),
                              f"幼雅构建_{os.getpid()}{可执行后缀}")
        基 = 临时[:-5]
        self._开跑条()
        self._执行(_幼雅命令("构建", 临时, "--输出", 可执行, "--运行"),
                  命令名="构建原生程序（gcc -O2）",
                  清理=[临时, 基 + ".c", 基 + 可执行后缀, 可执行])

    def _开跑条(self):
        self.分割.paneconfigure(self.分割.panes()[1], minsize=90, height=200)

    def _执行(self, 命令, 命令名, 清理=()):
        self.输出(f"\n▶ {命令名}\n", "标题")
        self.输出状态.config(text="运行中…", fg=色["提示"])
        self.开始时刻 = time.time()

        def 跑():
            try:
                p = subprocess.Popen(命令, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, cwd=os.path.dirname(启动器),
                                     env=self._环境(), text=True, encoding="utf-8",
                                     errors="replace", bufsize=1)
            except Exception as e:                      # noqa: BLE001
                self.队列.put(("文本", f"启动失败：{e}\n", "失败"))
                self.队列.put(("完", 1, 清理))
                return
            self.队列.put(("进程", p, None))
            try:
                for 行 in p.stdout:
                    self.队列.put(("文本", 行, None))
            except Exception as e:                      # noqa: BLE001
                self.队列.put(("文本", f"读输出出错：{e}\n", "失败"))
            p.wait()
            self.队列.put(("完", p.returncode, 清理))

        threading.Thread(target=跑, daemon=True).start()

    def _停止(self):
        p = self.当前进程
        if p is None:
            self._状态("没有在跑的程序")
            return
        try:
            p.terminate()
            self._状态("已停止")
        except Exception as e:                          # noqa: BLE001
            self._状态(f"停止失败：{e}")

    def _处理队列(self):
        try:
            while True:
                种, 内容, 附 = self.队列.get_nowait()
                if 种 == "进程":
                    self.当前进程 = 内容
                    self.停止钮.config(state="normal")
                elif 种 == "文本":
                    self._写输出(内容)
                elif 种 == "检查":
                    self._写检查(内容)
                elif 种 == "ai":
                    self._写输出("—— AI 回答 ——\n")
                    self._写输出(内容 if 内容.endswith("\n") else 内容 + "\n")
                    self.输出状态.config(text="AI 已回", fg=色["成功"])
                    self._状态("AI 回答已到")
                elif 种 == "完":
                    self.当前进程 = None
                    self.停止钮.config(state="disabled")
                    用时 = time.time() - self.开始时刻
                    码 = 内容 or 0
                    if 码 == 0:
                        self.输出(f"✓ 结束 · {用时:.2f} 秒\n", "成功")
                        self.输出状态.config(text=f"✓ 成功 · {用时:.2f} 秒", fg=色["成功"])
                    elif 码 < 0:
                        self.输出(f"■ 已停止 · {用时:.2f} 秒\n", "提示")
                        self.输出状态.config(text="已停止", fg=色["提示"])
                    else:
                        self.输出(f"✗ 退出码 {码} · {用时:.2f} 秒\n", "失败")
                        self.输出状态.config(text=f"✗ 失败（退出码 {码}）", fg=色["失败"])
                    for p in (附 or ()):
                        try:
                            os.remove(p)
                        except OSError:
                            pass
        except queue.Empty:
            pass
        self.after(60, self._处理队列)

    def _写输出(self, 文):
        位 = self.输出框.index("end-1c")
        self.输出框.config(state="normal")
        self.输出框.insert("end", 文)
        self.输出框.config(state="disabled")
        self.输出框.see("end")
        self._摘错误(文, 位)

    def _摘错误(self, 文, 位=None):
        m = re.search(r"·\s*[^\s：]*?(\d+):(\d+)", 文) or re.search(r"第\s*(\d+)\s*行", 文)
        if not m:
            return
        行 = int(m.group(1))
        列 = int(m.group(2)) if m.lastindex and m.lastindex >= 2 else 1
        self.错误行集合.add(行)
        self._高亮()
        self._跳转(行=行, 列=列)
        self.输出状态.config(text=f"出错在第 {行} 行", fg=色["失败"])

    def _清输出(self):
        self.输出框.config(state="normal")
        self.输出框.delete("1.0", "end")
        self.输出框.config(state="disabled")
        self.输出状态.config(text="")
        self.错误行集合 = set()
        self._高亮()

    def _复制输出(self):
        self.clipboard_clear()
        self.clipboard_append(self.输出框.get("1.0", "end-1c"))
        self._状态("输出已复制")

    def _输出双击(self, event):
        idx = self.输出框.index(f"@{event.x},{event.y}")
        行 = int(idx.split(".")[0])
        for i in range(行, 0, -1):
            文 = self.输出框.get(f"{i}.0", f"{i}.end")
            m = re.search(r"·\s*[^\s：]*?(\d+):(\d+)", 文) or re.search(r"第\s*(\d+)\s*行", 文)
            if m:
                self._跳转(int(m.group(1)), int(m.group(2)) if m.lastindex and m.lastindex >= 2 else 1)
                return

    def 输出(self, 文, 标签="普通"):
        self.输出框.config(state="normal")
        self.输出框.insert("end", 文, 标签)
        self.输出框.config(state="disabled")
        self.输出框.see("end")

    # ------------------------------------------------------------ 检查 / 格式化
    def _检查(self):
        if self.当前进程 is not None:
            self._状态("上一次还在跑，先按停止")
            return
        try:
            临时 = self._临时源码()
        except OSError as e:
            messagebox.showerror("写临时文件失败", str(e), parent=self)
            return
        self.输出("\n▶ 检查（语法 + 类型）\n", "标题")
        self.输出状态.config(text="检查中…", fg=色["提示"])
        self.错误行集合 = set()

        def 跑():
            命 = [sys.executable, 启动器, "检查", 临时, "--json"]
            r = subprocess.run(命, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", env=self._环境())
            self.队列.put(("检查", r, [临时]))

        threading.Thread(target=跑, daemon=True).start()

    def _写检查(self, r):
        self.错误行集合 = set()
        数据 = None
        for 行 in reversed((r.stdout or "").splitlines()):
            行 = 行.strip()
            if 行.startswith("{"):
                try:
                    数据 = json.loads(行)
                except ValueError:
                    数据 = None
                break
        if 数据 is None:
            self.输出((r.stdout or "") + (r.stderr or ""), "普通")
            self.输出("✗ 检查没拿到结果\n", "失败")
            self.输出状态.config(text="✗ 检查失败", fg=色["失败"])
            return
        错误们 = 数据.get("错误") or []
        首行 = None
        for e in 错误们:
            self.错误行集合.add(int(e.get("行") or 1))
            if 首行 is None:
                首行 = (int(e.get("行") or 1), int(e.get("列") or 1))
            类别 = e.get("类别") or "错误"
            消息 = e.get("消息") or ""
            提示 = e.get("提示") or ""
            self.输出(f"✗ 第 {e.get('行')} 行第 {e.get('列')} 列 · {类别}：{消息}\n", "失败")
            if 提示:
                self.输出(f"    提示：{提示}\n", "提示")
        if 错误们:
            self._高亮()
            if 首行:
                self._跳转(*首行)
            self.输出(f"共 {len(错误们)} 个问题\n", "失败")
            self.输出状态.config(text=f"✗ {len(错误们)} 个问题", fg=色["失败"])
        else:
            self._高亮()
            self.输出("✓ 语法与类型都通过\n", "成功")
            self.输出状态.config(text="✓ 检查通过", fg=色["成功"])
        if (r.stderr or "").strip():
            self.输出(r.stderr, "提示")

    def _格式化(self):
        临时 = None
        try:
            临时 = self._临时源码()
            命 = [sys.executable, 启动器, "格式化", 临时]
            r = subprocess.run(命, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", env=self._环境())
        except Exception as e:                          # noqa: BLE001
            messagebox.showerror("格式化失败", str(e), parent=self)
            return
        finally:
            if 临时:
                try:
                    os.remove(临时)
                except OSError:
                    pass
        if r.returncode != 0 or not (r.stdout or "").strip():
            self.输出("\n▶ 格式化\n", "标题")
            self.输出((r.stdout or "") + (r.stderr or ""), "失败")
            self.输出状态.config(text="✗ 格式化失败", fg=色["失败"])
            return
        文 = r.stdout
        self.编辑.delete("1.0", "end")
        self.编辑.insert("1.0", 文)
        self.编辑.edit_reset()
        self.脏 = True
        self._更标题()
        self._高亮()
        self._状态("已格式化")

    # ------------------------------------------------------------ 工具（冷门的那些）
    def _选中或全部(self):
        """有选中的就用选中的，没有就整篇——工具类操作都这样。"""
        try:
            return self.编辑.get("sel.first", "sel.last"), True
        except tk.TclError:
            return self.编辑.get("1.0", "end-1c"), False

    def _放回(self, 文, 有选中):
        if 有选中:
            self.编辑.delete("sel.first", "sel.last")
            self.编辑.insert("sel.first", 文)
        else:
            self.编辑.delete("1.0", "end")
            self.编辑.insert("1.0", 文)
            self.编辑.edit_reset()
        self._当按键()

    def _行工具(self, 种):
        from 编辑工具 import 处理行
        文, 选中 = self._选中或全部()
        try:
            新 = 处理行(种, 文)
        except Exception as e:                          # noqa: BLE001
            self._状态(f"{种}失败：{e}")
            return
        self._放回(新, 选中)
        self._状态(f"行处理：{种}")

    def _文工具(self, 种):
        from 编辑工具 import 处理文
        文, 选中 = self._选中或全部()
        try:
            新 = 处理文(种, 文)
        except Exception as e:                          # noqa: BLE001
            self._状态(f"{种}失败：{e}")
            return
        self._放回(新, 选中)
        self._状态(f"文字处理：{种}")

    def _复制当前行(self):
        行 = int(self.编辑.index("insert").split(".")[0])
        文 = self.编辑.get(f"{行}.0", f"{行}.end")
        self.编辑.insert(f"{行}.end", "\n" + 文)
        self._当按键()
        self._状态("已复制当前行")

    def _删除当前行(self):
        行 = int(self.编辑.index("insert").split(".")[0])
        总 = int(self.编辑.index("end-1c").split(".")[0])
        if 总 <= 1:
            self.编辑.delete("1.0", "end")
        elif 行 >= 总:
            self.编辑.delete(f"{行 - 1}.end", f"{行}.end")
        else:
            self.编辑.delete(f"{行}.0", f"{行 + 1}.0")
        self._当按键()
        self._状态("已删除当前行")

    def _移行(self, 方):
        try:
            首 = int(self.编辑.index("sel.first").split(".")[0])
            末 = int(self.编辑.index("sel.last").split(".")[0])
        except tk.TclError:
            首 = 末 = int(self.编辑.index("insert").split(".")[0])
        总 = int(self.编辑.index("end-1c").split(".")[0])
        if 方 < 0 and 首 <= 1:
            return
        if 方 > 0 and 末 >= 总:
            return
        块 = self.编辑.get(f"{首}.0", f"{末}.end")
        if 方 < 0:
            上 = self.编辑.get(f"{首 - 1}.0", f"{首 - 1}.end")
            self.编辑.delete(f"{首 - 1}.0", f"{末}.end")
            self.编辑.insert(f"{首 - 1}.0", 块 + "\n" + 上)
            新首, 新末 = 首 - 1, 末 - 1
        else:
            下 = self.编辑.get(f"{末 + 1}.0", f"{末 + 1}.end")
            self.编辑.delete(f"{首}.0", f"{末 + 1}.end")
            self.编辑.insert(f"{首}.0", 下 + "\n" + 块)
            新首, 新末 = 首 + 1, 末 + 1
        if 新首 != 新末:
            self.编辑.tag_add("sel", f"{新首}.0", f"{新末}.end")
        self.编辑.mark_set("insert", f"{新首}.0")
        self._当按键()

    def _统计(self):
        文 = self.编辑.get("1.0", "end-1c")
        选中, 有选中 = self._选中或全部()
        汉 = len(re.findall(r"[\u4e00-\u9fff]", 文))
        词 = len(re.findall(r"[A-Za-z0-9_]+", 文))
        行 = 文.count("\n") + 1
        空行 = sum(1 for x in 文.split("\n") if not x.strip())
        注 = sum(1 for x in 文.split("\n") if x.strip().startswith("#"))
        messagebox.showinfo("统计", "\n".join([
            f"字符：{len(文)}（不含换行）",
            f"行数：{行}（空行 {空行}）",
            f"汉字：{汉}",
            f"英文词/数字块：{词}",
            f"注释行：{注}",
            "",
            f"选中部分：{len(选中)} 字符" if 有选中 else "（没有选中内容）",
        ]), parent=self)

    def _探测编码(self):
        路径 = self.路径
        if not 路径:
            messagebox.showinfo("探测编码", "先保存或打开一个文件。", parent=self)
            return
        try:
            原始 = open(路径, "rb").read()
        except OSError as e:
            messagebox.showerror("读不了", str(e), parent=self)
            return
        结果 = []
        if 原始.startswith(b"\xef\xbb\xbf"):
            结果.append("UTF-8 带 BOM")
        if 原始.startswith(b"\xff\xfe"):
            结果.append("UTF-16 LE")
        for 编码 in ("utf-8", "gbk", "big5", "utf-16"):
            try:
                原始.decode(编码)
                结果.append(f"能按 {编码} 解出来")
            except UnicodeDecodeError:
                pass
        换行 = "CRLF（Windows）" if b"\r\n" in 原始 else "LF（Unix）"
        messagebox.showinfo("探测编码", "\n".join([
            f"文件：{os.path.basename(路径)}",
            f"大小：{len(原始)} 字节",
            f"换行符：{换行}",
            "",
            "；".join(结果) if 结果 else "解不出来，可能是二进制文件",
        ]), parent=self)

    def _换行符(self):
        文, 选中 = self._选中或全部()
        有CRLF = "\r\n" in 文
        新 = 文.replace("\r\n", "\n") if 有CRLF else 文.replace("\n", "\r\n")
        self._放回(新, 选中)
        self._状态("换行符：" + ("CRLF → LF" if 有CRLF else "LF → CRLF"))

    # ------------------------------------------------------------ AI（0.12.0）
    def _带智能(self):
        """把幼雅项目根放进 import 路径并返回 `智能` 模块；装不上就提示一次。"""
        try:
            if 根目录 not in sys.path:
                sys.path.insert(0, 根目录)
            from zwyy import 智能
            return 智能
        except Exception as e:                  # noqa: BLE001
            messagebox.showerror("智能库没装上",
                                 "导入 zwyy.智能 失败：\n" + str(e) +
                                 "\n\n确认 IDE 是放在幼雅项目目录里的。",
                                 parent=self)
            return None

    def _复制知识包(self):
        """工具 → AI → 复制知识包：整份《AI知识包》进剪贴板，贴给任何大模型都行。"""
        智能 = self._带智能()
        if 智能 is None:
            return
        try:
            文 = 智能.知识包()
        except Exception as e:                  # noqa: BLE001
            messagebox.showerror("取知识包失败", str(e), parent=self)
            return
        self.clipboard_clear()
        self.clipboard_append(文)
        self._状态(f"《AI知识包》已复制（{len(文)} 字），贴给任何 AI 都行")

    def _发给智能(self):
        """工具 → AI → 把当前文件发给 AI 看：连文件一起问，回答进输出面板。"""
        if self.当前进程 is not None:
            self._状态("上一次还在跑，先按停止")
            return
        智能 = self._带智能()
        if 智能 is None:
            return
        from tkinter import simpledialog
        问 = simpledialog.askstring("问 AI",
                                    "想让 AI 对这份代码做什么？（留空＝只看有没有错）",
                                    parent=self)
        if 问 is None:
            return
        源码 = self.编辑.get("1.0", "end-1c")
        名 = os.path.basename(self.路径) if self.路径 else "未命名.zwyy"
        提示 = 问.strip() or "看看这段幼雅代码有没有错，有问题就给出改好的整段代码。"
        内容 = "文件名：" + 名 + "\n```zwyy\n" + 源码 + "\n```\n\n" + 提示
        self._清输出()
        self._写输出("—— 问 AI：" + 提示 + "\n")
        self.输出状态.config(text="AI 思考中…", fg=色["提示"])

        def 干():
            try:
                回 = 智能.问(内容)
            except Exception as e:              # noqa: BLE001
                回 = "〔出错〕" + str(e)
            self.队列.put(("ai", 回, None))

        threading.Thread(target=干, daemon=True).start()

    def _设智能键(self):
        """工具 → AI → 设钥匙：存进 ~/.zwyy/智能.json，写一次以后都认。"""
        智能 = self._带智能()
        if 智能 is None:
            return
        from tkinter import simpledialog
        厂商 = simpledialog.askstring("设 AI 钥匙",
                                     "哪家厂商？（深索 / 欧朋 / 月暗 / 智谱 / 通义；留空＝深索）",
                                     parent=self)
        if 厂商 is None:
            return
        厂商 = 厂商.strip() or "深索"
        键 = simpledialog.askstring(厂商 + " 的 API Key", "粘贴钥匙（sk-…）：", parent=self)
        if not 键:
            return
        try:
            智能.设键(键.strip(), 厂商)
        except Exception as e:                  # noqa: BLE001
            messagebox.showerror("存钥匙失败", str(e), parent=self)
            return
        self._状态(厂商 + " 的钥匙已存：" + 智能.配置路径())

    def _看智能厂商(self):
        智能 = self._带智能()
        if 智能 is None:
            return
        try:
            文 = 智能.厂商()
        except Exception as e:                  # noqa: BLE001
            messagebox.showerror("查厂商失败", str(e), parent=self)
            return
        self._清输出()
        self._写输出("—— AI 厂商 / 钥匙状态 ——\n")
        self._写输出(str(文) + "\n")
        self._写输出("配置文件：" + 智能.配置路径() + "\n")

    def _开智能配置目录(self):
        智能 = self._带智能()
        if 智能 is None:
            return
        目录 = os.path.dirname(智能.配置路径())
        try:
            os.makedirs(目录, exist_ok=True)
        except OSError:
            pass
        try:
            _打开系统(目录)
        except Exception as e:
            messagebox.showinfo("AI 配置目录", f"{目录}\n（{e}）", parent=self)

    def _开配置目录(self):
        目录 = os.path.dirname(配置路径)
        try:
            os.makedirs(目录, exist_ok=True)
            _打开系统(目录)
        except Exception as e:                          # noqa: BLE001
            messagebox.showinfo("配置目录", f"{目录}\n（{e}）", parent=self)

    def _重置窗口(self):
        self.尺寸 = (1180, 780)
        self._定窗口()
        self._写配置()
        self._状态("窗口大小已重置")

    # ------------------------------------------------------------ 杂项
    def _状态(self, 文案):
        self.状态.config(text=文案)

    def _开文档(self, 名):
        路径 = os.path.join(文档目录, 名)
        if not os.path.exists(路径):
            messagebox.showinfo("找不到", f"{路径}", parent=self)
            return
        try:
            _打开系统(路径)
        except Exception as e:                          # noqa: BLE001
            messagebox.showinfo("文档在这里", f"{路径}\n（{e}）", parent=self)

    def _快捷键说明(self):
        messagebox.showinfo("快捷键", "\n".join([
            "F5            运行（解释器）",
            "Ctrl+B        构建原生程序并运行",
            "F6            检查（语法 + 类型）",
            "Ctrl+.        停止",
            "Ctrl+N/O/S/R  新建 / 打开 / 保存 / 重新载入",
            "Ctrl+Shift+S  另存为",
            "Ctrl+F/H      查找 / 替换",
            "Ctrl+G        跳到行",
            "Ctrl+D        复制当前行",
            "Ctrl+Shift+K  删除当前行",
            "Alt+↑ / Alt+↓ 上移 / 下移行（选中多行一起移）",
            "Ctrl+/        注释切换",
            "Shift+Alt+F   格式化",
            "Ctrl+F2       加/去书签    F2 / Shift+F2 上下一个书签",
            "Ctrl+Alt+T    换下一套主题",
            "Ctrl+,        设置面板",
            "Ctrl+`        收起/展开输出面板",
            "F11           专注模式（只留编辑区）",
            "F12           跳到定义（光标所在名字在本文件里的定义）",
            "Ctrl+Shift+C  统计字数",
            "Ctrl+滚轮     字号",
            "Tab / Shift+Tab  缩进 / 反缩进",
            "右键          剪切/复制/粘贴、查找选中、跳定义、注释、保存",
            "（状态栏）    行号/列号、选中字数、编码（UTF-8/GBK）、换行（LF/CRLF）",
            "（自动保存）  每 60 秒存草稿到 临时/自动保存/，断电崩溃下次开 IDE 会问是否恢复",
        ]), parent=self)

    def _环境体检(self):
        """把 `幼雅 环境` 搬进界面：列出问题，能修的一键修掉。"""
        try:
            if 根目录 not in sys.path:
                sys.path.insert(0, 根目录)
            from zwyy import 环境 as 环境模块
        except Exception as e:                          # noqa: BLE001
            messagebox.showinfo("环境体检", f"环境模块没找到：{e}", parent=self)
            return

        窗 = tk.Toplevel(self)
        窗.title("环境体检 · 一键配置")
        窗.transient(self)
        窗.geometry("660x520")
        窗.minsize(520, 400)

        tk.Label(窗, anchor="w", justify="left",
                 text="下面就是幼雅 需要的东西。带 ! 或 ✗ 的，点「一键修好」自动处理；\n"
                      "修不了的会写清一步步怎么做，不用去翻环境变量。").pack(
            fill="x", padx=12, pady=(10, 6))

        文 = tk.Text(窗, wrap="word", height=20)
        文.pack(fill="both", expand=True, padx=12)
        文.configure(state="disabled")

        底 = tk.Frame(窗)
        底.pack(fill="x", padx=12, pady=10)

        状态 = {"项们": [], "日志": []}

        def 画():
            文.configure(state="normal")
            文.delete("1.0", "end")
            for 一 in 状态["日志"]:
                文.insert("end", f"  · {一}\n")
            if 状态["日志"]:
                文.insert("end", "\n")
            标 = {"好": "✓", "警告": "!", "缺": "✗"}
            项们 = 状态["项们"]
            if not 项们:
                文.insert("end", "检查没跑起来，点「重新检查」再试一次。\n")
            for 一 in 项们:
                文.insert("end", f"{标[一.状态]} {一.名}：{一.值}\n")
                if 一.状态 != "好":
                    文.insert("end", f"    {一.说明}\n")
                    if 一.建议:
                        文.insert("end", f"    怎么办：{一.建议}\n")
                    文.insert("end", "    能自动修：" + ("是\n\n" if 一.可修
                                                   else "不行，得按上面做一次\n\n"))
            坏 = [一 for 一 in 项们 if 一.状态 != "好"]
            if 项们 and not 坏:
                文.insert("end", "\n都没问题，直接写代码吧。\n")
            文.configure(state="disabled")
            修钮.config(state="normal" if any(一.可修 for 一 in 坏) else "disabled")

        def 干(自动修):
            try:
                项们 = 环境模块.全部检查()
                日志 = []
                if 自动修:
                    日志, 项们 = 环境模块.修复(项们)
            except Exception as e:                      # noqa: BLE001
                项们, 日志 = [], [f"检查时出错：{type(e).__name__}: {e}"]
            状态["项们"], 状态["日志"] = 项们, 日志
            try:
                窗.after(0, 画)
            except Exception:                           # noqa: BLE001
                pass

        def 刷新(自动修=False):
            文.configure(state="normal")
            文.delete("1.0", "end")
            文.insert("end", "正在修……（几秒钟）\n" if 自动修 else "正在检查……\n")
            文.configure(state="disabled")
            修钮.config(state="disabled")
            threading.Thread(target=干, args=(自动修,), daemon=True).start()

        def 复制():
            文.configure(state="normal")
            内容 = 文.get("1.0", "end-1c")
            文.configure(state="disabled")
            self.clipboard_clear()
            self.clipboard_append(内容)
            self._状态("环境体检内容已复制，直接粘给别人看就行")
            窗.destroy()

        修钮 = tk.Button(底, text="一键修好", width=12, command=lambda: 刷新(True))
        修钮.pack(side="left")
        tk.Button(底, text="重新检查", width=10,
                  command=lambda: 刷新(False)).pack(side="left", padx=8)
        tk.Button(底, text="复制诊断信息", command=复制).pack(side="left")
        tk.Button(底, text="关掉", width=8, command=窗.destroy).pack(side="right")

        刷新(False)

    def _关于(self):
        messagebox.showinfo("关于", "\n".join([
            f"幼雅 IDE · 语言版本 {self.版本}",
            "",
            "幼是起点，雅是标准。",
            "",
            "运行     解释器（改完即跑，不落盘）",
            "构建     C 后端 + gcc -O2 原生程序",
            "后缀     .zwyy",
            "",
            f"当前主题「{self.设置.get('主题', '黑')}」，六套可选：{'、'.join(主题名们)}",
            "设置里的开关全部立刻生效，关掉软件也记得住。",
        ]), parent=self)

    def _退出(self):
        if self.当前进程 is not None:
            if not messagebox.askyesno("还在运行", "有程序在跑，强制退出？", parent=self):
                return
            self._停止()
        if not self._可丢弃():
            return
        self._清草稿()
        self._写配置()
        self.destroy()

def _开DPI():
    """让窗口在缩放屏上不糊。"""
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:                               # noqa: BLE001
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:                                   # noqa: BLE001
        pass


def main():
    if not os.path.exists(启动器):
        print(f"找不到幼雅启动器：{启动器}")
        return 1
    _开DPI()
    界 = 幼雅IDE()
    if len(sys.argv) > 1 and os.path.exists(sys.argv[1]):
        界._打开(sys.argv[1])
    else:
        # 一开就是涂鸦页：孩子不用先学会「新建」，看见的就是能照说话写的那一页
        界._新建涂鸦页("幼儿")
    if 界.设置.get("欢迎") is not False:
        界.after(250, 界._欢迎页)
    界.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
