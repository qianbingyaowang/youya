# -*- coding: utf-8 -*-
"""0.12.3 回归：敲编号后必须落在光标处，不许跑到上一行或字符串里。"""
import importlib.util
import os
import sys
from types import SimpleNamespace

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(根, "IDE"))


def _图形能用():
    """先用子进程探一下本机能不能开 Tk 窗口：
    没有显示、或显示服务器对 xcb 客户端不友好（Xvfb 常见）时，真开窗会把进程直接 abort，
    这种崩在进程外，捕获不到，所以只能先探（必须在 import IDE 之前，模块一导入就会建 Tk）。"""
    import subprocess
    # 只建窗口不算数：有的显示服务器建窗口不崩，一画东西（update）就 abort，
    # 所以这里连一个 Label 带一次 update 一起试。
    代码 = ("import tkinter as tk\n"
            "r = tk.Tk()\n"
            "tk.Label(r, text='ok').pack()\n"
            "r.update()\n"
            "r.destroy()\n")
    try:
        试 = subprocess.run([sys.executable, "-c", 代码], capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return 试.returncode == 0


if not _图形能用():
    print("跳过：本机开不了图形窗口（无显示或显示服务器不支持），补全位置测试需要桌面环境")
    raise SystemExit(0)

# `.pyw` 不在 Linux/macOS 的 SOURCE_SUFFIXES 里，spec_from_file_location 会返回 loader 为 None，
# 所以直接指定 SourceFileLoader，三平台都能按源码加载。
from importlib.machinery import SourceFileLoader

_加载器 = SourceFileLoader("ide", os.path.join(根, "IDE", "幼雅IDE.pyw"))
m = importlib.util.module_from_spec(importlib.util.spec_from_loader("ide", _加载器))
_加载器.exec_module(m)

try:
    app = m.幼雅IDE()
except Exception as 错因:
    # 无图形显示（Linux 服务器 / 无 X 的容器）时跳过，不算失败
    文本 = str(错因)
    if "display" in 文本.lower() or "no display" in 文本.lower() or "couldn't connect" in 文本.lower():
        print("跳过：本机没有图形显示（%s），补全位置测试需要桌面环境" % 文本.splitlines()[0])
        raise SystemExit(0)
    raise
app.geometry("1100x700")
app.update()
app.设置["补全"] = True
app.设置["补全权重"] = {}
W = app.编辑

对 = 0
错 = 0


def 跑(说明, 文本, 光标, 键, 起候选=0):
    global 对, 错
    W.delete("1.0", "end")
    W.insert("1.0", 文本)
    app.多光标 = []
    app._补全藏()
    W.mark_set("insert", 光标)
    app.update()
    if 起候选 is not None:
        app._补全刷新()
        for _ in range(起候选):
            app._补全下()
    app._补全数字(SimpleNamespace(char=键))
    app.update()
    return W.get("1.0", "end-1c")


def 断言(说明, 实, 期):
    global 对, 错
    if 实 == 期:
        对 += 1
        print("  √ " + 说明)
    else:
        错 += 1
        print("  × " + 说明 + "\n      实际 " + repr(实) + "\n      期望 " + repr(期))


# 1 最典型：第 3 行末尾
断言("第3行末尾敲1",
     跑("", '显示 "abc"\n\nxi', "3.2", "1"),
     '显示 "abc"\n\n显示')

# 2 第 2 行、词长 4（原来最容易往上拐）
断言("第2行 xianshi 敲1",
     跑("", '甲 = "字符串"\n\nxianshi\n尾 = 1', "3.7", "1"),
     '甲 = "字符串"\n\n显示\n尾 = 1')

# 3 第 1 行末尾、后面还有内容
断言("第1行末尾敲1",
     跑("", 'xi\n中 = 2\n尾 = 3', "1.2", "1"),
     '显示\n中 = 2\n尾 = 3')

# 4 行中：光标在词后、词后还有字符
断言("词后还有字符时插在光标处",
     跑("", '甲 = 1\nxi。余', "2.2", "1"),
     '甲 = 1\n显示。余')

# 5 高亮在第 2 项时敲 1（应取第 1 项，落在光标）
断言("高亮第2项敲1取第1项",
     跑("", 'xian', "1.4", "1", 起候选=1),
     '显示')

# 6 光标在字符串里（弹层还开着）→ 一个字都不许插
断言("光标在字符串里时不动",
     跑("", 'xi\n甲 = "abc"', "2.9", "1"),
     'xi\n甲 = "abc"')

# 7 敲 2 取第二项，位置也在光标
实 = 跑("", '甲\nxi', "2.2", "2")
if 实 == "甲\n新":
    对 += 1
    print("  √ 第2项 新 落在光标处")
else:
    错 += 1
    print("  × 第2项 实际 " + repr(实))

# 8 连敲两次：先在行 3 收一个，再在行 3 末尾补 xi 再收
W.delete("1.0", "end")
W.insert("1.0", 'a = 1\nb = 2\nxi')
W.mark_set("insert", "3.2")
app.update()
app._补全刷新()
app._补全数字(SimpleNamespace(char="1"))
app.update()
W.insert("insert", " xi")
W.mark_set("insert", "3.5")
app.update()
app._补全刷新()
app._补全数字(SimpleNamespace(char="2"))
app.update()
断言("连续两次都落在光标", W.get("1.0", "end-1c"), 'a = 1\nb = 2\n显示 新')

# 9 光标移动到别的行后（弹层仍开）→ 落在新光标处
W.delete("1.0", "end")
W.insert("1.0", '甲 = 1\n\nxi')
W.mark_set("insert", "3.2")
app.update()
app._补全刷新()
W.mark_set("insert", "1.5")
app._补全数字(SimpleNamespace(char="1"))
app.update()
断言("光标移动后按新光标落", W.get("1.0", "end-1c"), '甲 = 1显示\n\nxi')

app._补全藏()
app.destroy()
print("")
print("位置回归：%d 过 / %d 挂" % (对, 错))
sys.exit(1 if 错 else 0)
