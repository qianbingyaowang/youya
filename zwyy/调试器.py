# -*- coding: utf-8 -*-
"""幼雅 · 断点调试器

命令行里也能一步一步地看程序怎么跑：

    python 幼雅.py 调试 示例\\你好.zwyy

停下来之后只有八个词：

    n（步过）   s（步进）   c（继续）
    b 12（在第 12 行打断点）   d 12（去掉断点）   B（列出断点）
    p 表达式（看一眼值）        l（看附近源码）      q（退出）

设计上不碰生成器、不碰字节码：解释器每执行一条语句就问一句「要不要停」，
断了就把控制权交给这里——所以看到的位置永远和源码行一一对应。
"""

import sys

from .错误 import 幼雅错误
from .值 import 用户抛出


class 调试器:
    def __init__(self, 输入=None, 输出=None):
        self.断点 = set()
        self.条件 = {}          # 行号 → 条件表达式（0.11.0：条件断点）
        self.步 = "继续"
        self.起点深 = 0
        self.输入 = 输入 or sys.stdin
        self.输出 = 输出 or sys.stdout
        self.上次 = "s"
        self.已退 = False

    # ------------------------------------------------------------ 判定
    def 条件成立(self, I, s, 环境_, 行):
        文本 = self.条件.get(行)
        if not 文本:
            return True
        ok, 值 = self._算(I, s, 环境_, 文本)
        if not ok:
            self._写(f"断点条件算不出来（当不成立跳过）：{值}")
            return False
        return bool(值)

    def 该停(self, I, s, 环境_=None):
        if self.已退:
            return False
        行 = getattr(s, "行", None)
        if 行 is not None and 行 in self.断点:
            if 环境_ is None:
                return True
            return self.条件成立(I, s, 环境_, 行)
        if self.步 == "步进":
            return True
        if self.步 == "步过" and len(I.调用栈) <= self.起点深:
            return True
        return False

    # ------------------------------------------------------------ 钩子
    def 到语句(self, I, s, 环境_):
        if not self.该停(I, s, 环境_):
            return
        self.步 = "继续"
        self._循环(I, s, 环境_)

    # ------------------------------------------------------------ 交互
    def _写(self, 文本=""):
        self.输出.write(文本 + "\n")
        self.输出.flush()

    def _提示(self):
        self.输出.write("(幼雅) ")
        self.输出.flush()

    def _行文本(self, I, 行):
        if 1 <= 行 <= len(I.行列表):
            return I.行列表[行 - 1]
        return ""

    def _停在这(self, I, s):
        行 = getattr(s, "行", 0) or 0
        文件 = getattr(s, "文件", None) or I.文件 or "?"
        self._写(f"\n停在 {文件} 第 {行} 行")
        self._写(f"  {行:>4} │ {self._行文本(I, 行).strip()}")
        调用 = I.调用栈
        if 调用:
            链 = " ← ".join(f"{名}()" for 名, _ in reversed(调用[-4:]))
            self._写(f"  调用链：{链}")

    def _循环(self, I, s, 环境_):
        self.起点深 = len(I.调用栈)
        self._停在这(I, s)
        while True:
            self._提示()
            行 = self.输入.readline()
            if not 行:
                self.已退 = True
                raise SystemExit(0)
            命令 = 行.strip()
            if not 命令:
                命令 = self.上次
            词 = 命令.split(None, 1)
            头 = 词[0].lower()
            余 = 词[1] if len(词) > 1 else ""

            if 头 in ("n", "步过", "next"):
                self.上次 = "n"
                self.步 = "步过"
                return
            if 头 in ("s", "步进", "step"):
                self.上次 = "s"
                self.步 = "步进"
                return
            if 头 in ("c", "继续", "cont", "continue"):
                self.上次 = "c"
                self.步 = "继续"
                return
            if 头 in ("q", "退出", "quit", "exit"):
                self._写("退出调试")
                self.已退 = True
                raise SystemExit(0)
            if 头 in ("b", "断点", "break"):
                部分 = 余.split(None, 1)
                try:
                    行号 = int(部分[0])
                except (ValueError, IndexError):
                    self._写("用法：b 12   或   b 12 甲 > 3（条件断点）")
                    continue
                self.断点.add(行号)
                if len(部分) > 1 and 部分[1].strip():
                    self.条件[行号] = 部分[1].strip()
                    self._写(f"断点：{self._断点串()}")
                else:
                    self.条件.pop(行号, None)
                    self._写(f"断点：{self._断点串()}")
                continue
            if 头 in ("d", "删", "delete"):
                try:
                    行号 = int(余)
                except ValueError:
                    self._写("用法：d 12（去掉第 12 行的断点）")
                    continue
                self.断点.discard(行号)
                self.条件.pop(行号, None)
                self._写(f"断点：{self._断点串()}")
                continue
            if 头 in ("B", "断点列表", "info"):
                self._写(f"断点：{self._断点串()}")
                continue
            if 头 in ("l", "看", "list"):
                起 = max(1, getattr(s, "行", 1) - 4)
                止 = min(len(I.行列表), getattr(s, "行", 1) + 4)
                for 号 in range(起, 止 + 1):
                    标 = "→" if 号 == getattr(s, "行", 0) else " "
                    self._写(f"{标}{号:>4} │ {self._行文本(I, 号)}")
                continue
            if 头 in ("p", "看值", "print"):
                if not 余:
                    self._写("用法：p 计数器")
                    continue
                self._看值(I, s, 环境_, 余)
                continue
            if 头 in ("h", "?", "帮助"):
                self._写("n 步过  s 步进  c 继续  b 行  d 行  B 断点  "
                         "p 表达式  l 源码  q 退出")
                continue
            self._写(f"没这个命令：{命令}（h 看帮助）")

    # ------------------------------------------------------------ 工具
    def _断点串(self):
        if not self.断点:
            return "（没有）"
        项 = []
        for 行 in sorted(self.断点):
            条 = self.条件.get(行)
            项.append(f"{行}" if not 条 else f"{行}（当 {条}）")
        return "  ".join(项)

    def _算(self, I, s, 环境_, 文本):
        """算一个表达式：给 (成功?, 值 或 错误说明)。"""
        from .语法 import 解析
        try:
            树, _ = 解析(f"看值 = {文本}", getattr(s, "文件", None) or I.文件 or "调试")
        except 幼雅错误 as e:
            return False, getattr(e, "说明", None) or str(e)
        if not 树.语句:
            return False, "空表达式"
        表达式 = getattr(树.语句[0], "值", None)
        if 表达式 is None:
            return False, "只支持表达式，不支持语句"
        try:
            return True, I.求值(表达式, 环境_)
        except (用户抛出, 幼雅错误) as e:
            对 = getattr(e, "对象", None)
            return False, getattr(对, "描述", None) or getattr(e, "说明", None) or str(e)

    def _看值(self, I, s, 环境_, 文本):
        ok, 值 = self._算(I, s, 环境_, 文本)
        if not ok:
            self._写(f"算不出这个表达式：{值}")
            return
        self._写(f"= {I.转显示(值)}   （{I.型名(值)}）")
