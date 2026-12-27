# -*- coding: utf-8 -*-
"""幼雅 · 界面（tkinter 中文化重设计）

设计取向和 tkinter 不一样，专门给中国人用：

1. **控件不写坐标**：不给 `行/列` 就从上往下一行行自动排，给了才按格子摆。
   新手根本不该关心 `grid(row=0, column=0, sticky="we", padx=4, pady=2)`。
2. **一个动作一个中文词**：`界面.标签` `界面.按钮` `界面.输入框` `界面.多行`
   `界面.列表` `界面.下拉` `界面.勾选` `界面.进度`，没有 `Frame/LabelFrame` 这些层。
3. **读和写只有两个词**：`界面.取值(控件)` / `界面.设值(控件, 值)`。
   不记 `get()` / `insert(0, …)` / `curselection()` 那一堆。
4. **回调就是幼雅函数**：`界面.按钮(窗, "点我", 打招呼)`，函数不能带参数。
5. **主循环叫 `界面.运行(窗)`**，写在最后一行，语义一眼就懂。
"""

import traceback

from .值 import 内置函数, 模块


class 窗口对象:
    """一个窗口。天然带着「自动排到第几行」的状态，也记得自己的根控件。"""

    def __init__(self, 根, 标题, 宽, 高):
        self.根 = 根
        self.标题 = 标题
        self.宽 = 宽
        self.高 = 高
        self.自动行 = 0
        self.控件们 = []

    def 下一行(self):
        行 = self.自动行
        self.自动行 += 1
        return 行

    def 关闭(self):
        """`使用 窗 = 界面.窗口("标题")：` 出块时自动调，等价 `界面.关闭(窗)`。"""
        try:
            self.根.destroy()
        except Exception:
            pass
        return None

    def __repr__(self):
        return f"<窗口 {self.标题}>"


class 控件:
    """控件句柄：幼雅只拿它，不关心底下是 tk 的哪个类。"""

    def __init__(self, 种类, 原生, 变量=None, 窗=None):
        self.种类 = 种类
        self.原生 = 原生
        self.变量 = 变量
        self.窗 = 窗

    def __repr__(self):
        return f"<{self.种类}>"


def _tk():
    """按需导入，headless 环境里只有在真开窗口时才报错。"""
    import tkinter as tk
    from tkinter import ttk, messagebox
    return tk, ttk, messagebox


def _错(I, 节点, 消息, 提示=""):
    I.运行错(消息, 节点, 提示)


def _窗(对象, I, 节点, 名="界面"):
    if not isinstance(对象, 窗口对象):
        _错(I, 节点, f"`{名}` 的第一个参数要窗口（`界面.窗口(…)` 的返回值），"
                     f"这里是「{I.型名(对象)}」",
            "先把窗口存成变量：窗 = 界面.窗口(\"标题\")，再把它传进来")
    return 对象


def _摆(窗对象, 控件原生, 行, 列, 跨=1):
    """给了行列就按格子；没给就自动往下排。"""
    根 = 窗对象.根
    if 行 is None or 列 is None:
        行, 列 = 窗对象.下一行(), 0
        跨 = 2
    控件原生.grid(row=int(行), column=int(列), columnspan=int(跨),
                  sticky="we", padx=6, pady=3)
    根.columnconfigure(0, weight=1)
    根.columnconfigure(1, weight=1)


def _回调(I, 节点, 回):
    """把幼雅函数值包成 tk 能调的零参函数。"""
    if I.型名(回) != "函数":
        错 = f"回调要写函数名（定义过的函数），这里是「{I.型名(回)}」"
        I.运行错(错, 节点, "比如：定义 打招呼() -> 空: … 然后 界面.按钮(窗, \"点我\", 打招呼)")

    def 执行():
        try:
            I.调用值(回, [], {}, 节点)
        except Exception:
            I.输出("[界面回调出错]\n" + traceback.format_exc().rstrip())
    return 执行


# ---------------------------------------------------------------- 模块

def _模块界面(I):
    tk, ttk, messagebox = None, None, None

    def _保证tk(I2, 节点):
        nonlocal tk, ttk, messagebox
        if tk is None:
            try:
                tk, ttk, messagebox = _tk()
            except Exception as e:
                _错(I2, 节点, f"这个环境没有图形界面（{e}）",
                    "界面要用能显示窗口的系统跑：Windows / macOS 桌面，"
                    "或带图形界面的 Linux；服务器上只能跑纯文本程序")

    def 窗口(I2, 参, 标, 节点):
        _保证tk(I2, 节点)
        标题 = 参[0] if len(参) > 0 else "幼雅程序"
        宽 = int(参[1]) if len(参) > 1 else 480
        高 = int(参[2]) if len(参) > 2 else 320
        根 = tk.Tk()
        根.title(str(标题))
        根.minsize(240, 160)
        根.geometry(f"{宽}x{高}")
        根.update_idletasks()
        屏幕宽 = 根.winfo_screenwidth()
        屏幕高 = 根.winfo_screenheight()
        左 = max(0, (屏幕宽 - 宽) // 2)
        上 = max(0, (屏幕高 - 高) // 3)
        根.geometry(f"{宽}x{高}+{左}+{上}")
        return 窗口对象(根, str(标题), 宽, 高)

    def 标签(I2, 参, 标, 节点):
        _保证tk(I2, 节点)
        窗 = _窗(参[0], I2, 节点, "标签")
        文本 = str(参[1]) if len(参) > 1 else ""
        行 = 参[2] if len(参) > 2 else None
        列 = 参[3] if len(参) > 3 else None
        原 = tk.Label(窗.根, text=文本, anchor="w")
        _摆(窗, 原, 行, 列)
        return 控件("标签", 原, 窗=窗)

    def 按钮(I2, 参, 标, 节点):
        _保证tk(I2, 节点)
        窗 = _窗(参[0], I2, 节点, "按钮")
        文本 = str(参[1]) if len(参) > 1 else "按钮"
        回 = 参[2] if len(参) > 2 else None
        行 = 参[3] if len(参) > 3 else None
        列 = 参[4] if len(参) > 4 else None
        原 = tk.Button(窗.根, text=文本)
        if 回 is not None:
            原.configure(command=_回调(I2, 节点, 回))
        _摆(窗, 原, 行, 列)
        return 控件("按钮", 原, 窗=窗)

    def 输入框(I2, 参, 标, 节点):
        _保证tk(I2, 节点)
        窗 = _窗(参[0], I2, 节点, "输入框")
        初值 = str(参[1]) if len(参) > 1 else ""
        行 = 参[2] if len(参) > 2 else None
        列 = 参[3] if len(参) > 3 else None
        原 = tk.Entry(窗.根)
        if 初值:
            原.insert(0, 初值)
        _摆(窗, 原, 行, 列)
        return 控件("输入框", 原, 窗=窗)

    def 多行(I2, 参, 标, 节点):
        _保证tk(I2, 节点)
        窗 = _窗(参[0], I2, 节点, "多行")
        高 = int(参[1]) if len(参) > 1 else 8
        框 = tk.Frame(窗.根)
        原 = tk.Text(框, height=高, wrap="word")
        滚 = tk.Scrollbar(框, command=原.yview)
        原.configure(yscrollcommand=滚.set)
        原.pack(side="left", fill="both", expand=True)
        滚.pack(side="right", fill="y")
        _摆(窗, 框, None, None)
        return 控件("多行文本", 原, 窗=窗)

    def 追加行(I2, 参, 标, 节点):
        控 = 参[0]
        if not isinstance(控, 控件) or 控.种类 != "多行文本":
            _错(I2, 节点, "`追加行` 的第一个参数要是 `界面.多行` 的返回值",
                "多行 = 界面.多行(窗, 8)  然后 界面.追加行(多行, \"一行字\")")
        文 = I2.转显示(参[1]) if len(参) > 1 else ""
        控.原生.insert("end", 文 + "\n")
        控.原生.see("end")
        return None

    def 列表(I2, 参, 标, 节点):
        _保证tk(I2, 节点)
        窗 = _窗(参[0], I2, 节点, "列表")
        项 = I2.转列表(参[1]) if len(参) > 1 else []
        高 = int(参[2]) if len(参) > 2 else 6
        框 = tk.Frame(窗.根)
        原 = tk.Listbox(框, height=高)
        for x in (项 or []):
            原.insert("end", I2.转显示(x))
        滚 = tk.Scrollbar(框, command=原.yview)
        原.configure(yscrollcommand=滚.set)
        原.pack(side="left", fill="both", expand=True)
        滚.pack(side="right", fill="y")
        _摆(窗, 框, None, None)
        return 控件("列表框", 原, 窗=窗)

    def 下拉(I2, 参, 标, 节点):
        _保证tk(I2, 节点)
        窗 = _窗(参[0], I2, 节点, "下拉")
        项 = [I2.转显示(x) for x in (I2.转列表(参[1]) or [])] if len(参) > 1 else []
        变量 = tk.StringVar(value=项[0] if 项 else "")
        原 = ttk.Combobox(窗.根, textvariable=变量, values=项, state="readonly")
        _摆(窗, 原, None, None)
        return 控件("下拉框", 原, 变量=变量, 窗=窗)

    def 勾选(I2, 参, 标, 节点):
        _保证tk(I2, 节点)
        窗 = _窗(参[0], I2, 节点, "勾选")
        文本 = str(参[1]) if len(参) > 1 else ""
        变量 = tk.BooleanVar(value=False)
        原 = tk.Checkbutton(窗.根, text=文本, variable=变量, anchor="w")
        _摆(窗, 原, None, None)
        return 控件("勾选框", 原, 变量=变量, 窗=窗)

    def 进度(I2, 参, 标, 节点):
        _保证tk(I2, 节点)
        窗 = _窗(参[0], I2, 节点, "进度")
        原 = ttk.Progressbar(窗.根, orient="horizontal", length=320,
                             mode="determinate", maximum=100)
        _摆(窗, 原, None, None)
        return 控件("进度条", 原, 窗=窗)

    def 取值(I2, 参, 标, 节点):
        控 = 参[0]
        if not isinstance(控, 控件):
            _错(I2, 节点, "`取值` 要一个控件（界面.输入框 / 列表 / 下拉 …的返回值）",
                "框 = 界面.输入框(窗)  然后 界面.取值(框)")
        if 控.种类 == "输入框":
            return 控.原生.get()
        if 控.种类 == "多行文本":
            return 控.原生.get("1.0", "end-1c")
        if 控.种类 == "列表框":
            选 = 控.原生.curselection()
            if not 选:
                return ""
            return str(控.原生.get(选[0]))
        if 控.种类 == "下拉框":
            return 控.变量.get()
        if 控.种类 == "勾选框":
            return bool(控.变量.get())
        if 控.种类 == "进度条":
            return int(float(控.原生["value"]))
        if 控.种类 == "标签":
            return str(控.原生["text"])
        return None

    def 设值(I2, 参, 标, 节点):
        控 = 参[0]
        if not isinstance(控, 控件):
            _错(I2, 节点, "`设值` 要一个控件", "界面.设值(框, \"新的内容\")")
        值 = 参[1] if len(参) > 1 else ""
        if 控.种类 == "输入框":
            控.原生.delete(0, "end")
            控.原生.insert(0, I2.转显示(值))
        elif 控.种类 == "多行文本":
            控.原生.delete("1.0", "end")
            控.原生.insert("1.0", I2.转显示(值))
        elif 控.种类 == "下拉框":
            控.变量.set(I2.转显示(值))
        elif 控.种类 == "勾选框":
            控.变量.set(bool(值))
        elif 控.种类 == "进度条":
            控.原生.configure(value=float(值))
        elif 控.种类 == "标签":
            控.原生.configure(text=I2.转显示(值))
        elif 控.种类 == "列表框":
            控.原生.insert("end", I2.转显示(值))
        else:
            _错(I2, 节点, f"「{控.种类}」没有可设的值")
        return None

    def 提示框(I2, 参, 标, 节点):
        窗 = _窗(参[0], I2, 节点, "提示框")
        内容 = I2.转显示(参[1]) if len(参) > 1 else ""
        标题 = I2.转显示(参[2]) if len(参) > 2 else "提示"
        messagebox.showinfo(标题, 内容, parent=窗.根)
        return None

    def 询问框(I2, 参, 标, 节点):
        窗 = _窗(参[0], I2, 节点, "询问框")
        问题 = I2.转显示(参[1]) if len(参) > 1 else "确定吗？"
        标题 = I2.转显示(参[2]) if len(参) > 2 else "请确认"
        return bool(messagebox.askyesno(标题, 问题, parent=窗.根))

    def 定时(I2, 参, 标, 节点):
        窗 = _窗(参[0], I2, 节点, "定时")
        毫秒 = int(参[1]) if len(参) > 1 else 1000
        回 = 参[2] if len(参) > 2 else None
        if 回 is None:
            _错(I2, 节点, "`定时` 要三个参数：窗口、毫秒、要做什么",
                "界面.定时(窗, 1000, 报时)")
        窗.根.after(毫秒, _回调(I2, 节点, 回))
        return None

    def 标题(I2, 参, 标, 节点):
        窗 = _窗(参[0], I2, 节点, "标题")
        文 = I2.转显示(参[1]) if len(参) > 1 else ""
        窗.根.title(文)
        窗.标题 = 文
        return None

    def 运行(I2, 参, 标, 节点):
        窗 = _窗(参[0], I2, 节点, "运行")
        try:
            窗.根.mainloop()
        except Exception as e:
            _错(I2, 节点, f"界面运行出错：{e}")
        return None

    def 关闭(I2, 参, 标, 节点):
        窗 = _窗(参[0], I2, 节点, "关闭")
        try:
            窗.根.destroy()
        except Exception:
            pass
        return None

    return 模块("界面", {
        "窗口": 内置函数("窗口", 窗口),
        "标签": 内置函数("标签", 标签),
        "按钮": 内置函数("按钮", 按钮),
        "输入框": 内置函数("输入框", 输入框),
        "多行": 内置函数("多行", 多行),
        "追加行": 内置函数("追加行", 追加行),
        "列表": 内置函数("列表", 列表),
        "下拉": 内置函数("下拉", 下拉),
        "勾选": 内置函数("勾选", 勾选),
        "进度": 内置函数("进度", 进度),
        "取值": 内置函数("取值", 取值),
        "设值": 内置函数("设值", 设值),
        "标题": 内置函数("标题", 标题),
        "提示框": 内置函数("提示框", 提示框),
        "询问框": 内置函数("询问框", 询问框),
        "定时": 内置函数("定时", 定时),
        "运行": 内置函数("运行", 运行),
        "关闭": 内置函数("关闭", 关闭),
    })
