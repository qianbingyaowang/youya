# -*- coding: utf-8 -*-
"""作用域隔离：函数里的赋值不许碰外面的同名变量

这条是 0.12.19 从「辅助工程师」的库里挖出来的真漏洞：

    模块里的局部变量或参数，只要和主程序某个全局变量同名，
    就会直接读写那个全局变量。`词法.切` 里一句局部 `配 = 假`，
    把调用方的全局字典 `配` 改成了布尔，整份自检就崩在那儿。

语言规范一直是「赋值即声明；没有隐式全局，函数里赋值就是局部变量」，
所以这是实现漏了边界，不是设计问题。这里把它钉成用例，双引擎都得守。

另外钉住「块不是边界」：顶层的 `循环 i ＜ 3： i += 1` 必须改到顶层那个 `i`，
不能另起一个，否则循环永远退不出去。

用法：
    python3 -X utf8 tests/作用域隔离.py
"""

import io
import os
import subprocess
import sys
import tempfile

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

from zwyy.运行时 import 跑源  # noqa: E402

通过 = 0
失败 = 0


def 跑(源码):
    缓冲 = io.StringIO()
    跑源(源码.lstrip("\n"), "<作用域>", 缓冲)
    return 缓冲.getvalue().rstrip("\n")


def 例(名, 源码, 期望):
    global 通过, 失败
    try:
        实际 = 跑(源码)
    except Exception as e:
        失败 += 1
        print(f"✗ {名}\n  抛异常：{type(e).__name__}: {e}")
        return
    if 实际 == 期望:
        通过 += 1
    else:
        失败 += 1
        print(f"✗ {名}\n  期望 {期望!r}\n  实际 {实际!r}")


# ---------------------------------------------------------------- 块不是边界

例("顶层循环改的是全局",
   'i = 0\n循环 i ＜ 3：\n    显示 i\n    i += 1',
   "0\n1\n2")

例("顶层如果体里的赋值也是全局",
   'x = 1\n如果 真：\n    x = 2\n显示 x',
   "2")

例("顶层遍历变量不污染外层",
   'i = 99\n遍历 [1, 2] 中 i：\n    显示 i\n显示 i',
   "1\n2\n99")

# ---------------------------------------------------------------- 函数是边界

例("函数里的赋值是局部，不改全局",
   'n = 1\n定义 改（）：\n    n = 2\n改（）\n显示 n',
   "1")

例("函数里读得到全局（读不改写）",
   'n = 7\n定义 看（）：\n    显示 n\n看（）',
   "7")

例("参数与全局同名也不碰全局",
   'v = 100\n定义 用（v：整数）：\n    显示 v\n用（5）\n显示 v',
   "5\n100")

例("函数里改同名局部后，全局保持原样（双引擎同口径）",
   '配 = 1\n定义 乱改（）：\n    配 = 假\n乱改（）\n显示 配',
   "1")

例("两个函数各自的局部互不干扰",
   '定义 甲（）：\n    t = "甲"\n    显示 t\n定义 乙（）：\n    t = "乙"\n    显示 t\n甲（）\n乙（）',
   "甲\n乙")

例("函数里的循环变量是局部的，不改全局同名",
   'k = 500\n定义 数（）：\n    和 = 0\n    k = 0\n    循环 k ＜ 3：\n        k += 1\n        和 += k\n    显示 和\n数（）\n显示 k',
   "6\n500")

# ---------------------------------------------------------------- 方法也是边界

例("方法里的赋值不改全局",
   '总量 = 1\n\n'
   '类 盒子：\n'
   '    值：整数 = 0\n'
   '\n'
   '    定义 装满（）-> 空：\n'
   '        自身.值 = 8\n'
   '        总量 = 9\n'      # 方法里的赋值是局部，不许碰外面的 总量
   '\n'
   '盒：盒子 = 盒子（）\n'
   '盒.装满（）\n'
   '显示 盒.值\n'
   '显示 总量',
   "8\n1")

例("构造里的赋值也是局部",
   '计数 = 5\n\n'
   '类 甲：\n'
   '    名：文本 = ""\n'
   '\n'
   '    构造（名：文本）：\n'
   '        自身.名 = 名\n'
   '        计数 = 6\n'
   '\n'
   '甲（"x"）\n'
   '显示 计数',
   "5")

# ---------------------------------------------------------------- 模块是硬隔离
# 这一条要真的跨文件，用 subprocess 跑两路

模块 = '''定义 改配() -> 空：
    配 = 假
'''

主 = '''导入 模块甲

配 = 1
模块甲.改配()
显示 配
'''


def 跨模块():
    global 通过, 失败
    目录 = tempfile.mkdtemp(prefix="zwyy作用域_")
    try:
        with open(os.path.join(目录, "模块甲.zwyy"), "w", encoding="utf-8") as f:
            f.write(模块)
        with open(os.path.join(目录, "主.zwyy"), "w", encoding="utf-8") as f:
            f.write(主)
        环境 = dict(os.environ)
        环境["PYTHONPATH"] = 根
        环境["PYTHONIOENCODING"] = "utf-8"
        甲 = subprocess.run([sys.executable, "-X", "utf8", "-m", "zwyy", "运行", "主.zwyy"],
                            cwd=目录, capture_output=True, text=True, env=环境)
        乙 = subprocess.run([sys.executable, "-X", "utf8", "-m", "zwyy", "构建", "主.zwyy"],
                            cwd=目录, capture_output=True, text=True, env=环境)
        if 乙.returncode != 0:
            失败 += 1
            print(f"✗ 模块隔离·原生构建失败：{乙.stdout}{乙.stderr}")
            return
        丙 = subprocess.run([os.path.join(目录, "主")], cwd=目录,
                            capture_output=True, text=True)
        for 名, 结果 in (("解释器", 甲), ("原生", 丙)):
            输出 = 结果.stdout.strip()
            if 输出 == "1":
                通过 += 1
            else:
                失败 += 1
                print(f"✗ 模块隔离·{ 名}：期望 '1'，实际 {输出!r}")
    finally:
        import shutil
        shutil.rmtree(目录, ignore_errors=True)


形参库 = """
常 名们：文本 = "C,C#,D"

定义 取首（名们：列表<文本>）-> 文本：
    返回 名们[0]

定义 求和（甲：整数）-> 整数：
    返回 甲

定义 加一（求和：整数）-> 整数：
    返回 求和 + 1
"""

形参主 = """
导入 形参库
显示 形参库.取首(["C4", "E4"])
显示 形参库.加一(5)
"""


def 形参不串模块名():
    """模块合并加前缀时，不许把形参/局部名也算成模块自己的名字。

    0.12.31 之前的真 bug：`定义 取首（名们：列表<文本>）` 里那句 `名们[0]`
    被改写成 `形参库_名们[0]`，形参白拿了 —— 于是「取首」返回顶层常量
    「C,C#,D」的第一个字符 C。写法看着完全正常，错得一点声响都没有。
    """
    global 通过, 失败
    目录 = tempfile.mkdtemp(prefix="zwyy形参_")
    try:
        with open(os.path.join(目录, "形参库.zwyy"), "w", encoding="utf-8") as f:
            f.write(形参库.lstrip("\n"))
        with open(os.path.join(目录, "主.zwyy"), "w", encoding="utf-8") as f:
            f.write(形参主.lstrip("\n"))
        环境 = dict(os.environ)
        环境["PYTHONPATH"] = 根
        环境["PYTHONIOENCODING"] = "utf-8"
        甲 = subprocess.run([sys.executable, "-X", "utf8", "-m", "zwyy", "运行", "主.zwyy"],
                            cwd=目录, capture_output=True, text=True, env=环境)
        乙 = subprocess.run([sys.executable, "-X", "utf8", "-m", "zwyy", "构建", "主.zwyy"],
                            cwd=目录, capture_output=True, text=True, env=环境)
        if 乙.returncode != 0:
            失败 += 1
            print(f"✗ 形参遮蔽·原生构建失败：{乙.stdout}{乙.stderr}")
            return
        丙 = subprocess.run([os.path.join(目录, "主")], cwd=目录,
                            capture_output=True, text=True)
        for 名, 结果 in (("解释器", 甲), ("原生", 丙)):
            输出 = 结果.stdout.strip().replace("\r", "")
            if 输出 == "C4\n6":
                通过 += 1
            else:
                失败 += 1
                print(f"✗ 形参遮蔽·{名}：期望 'C4\\n6'，实际 {输出!r}")
    finally:
        import shutil
        shutil.rmtree(目录, ignore_errors=True)


if __name__ == "__main__":
    跨模块()
    形参不串模块名()
    print(f"作用域隔离：通过 {通过} 个，失败 {失败} 个")
    sys.exit(1 if 失败 else 0)
