# -*- coding: utf-8 -*-
"""幼雅 命令行

    zwyy 运行 程序.zwyy        解释执行
    zwyy 检查 程序.zwyy        只做词法/语法检查
    zwyy 格式化 程序.zwyy      打印规范化后的源码（基础版）
    zwyy 交互                  进入 REPL
    zwyy 版本
"""

import os
import sys

from . import 版本, 语言名, 后缀
from .错误 import 幼雅错误, 设置语言头

帮助 = f"""幼雅 {版本} —— 一门中文静态类型编程语言
幼是起点，雅是标准。

用法：
  zwyy 新建   <目录名>         建一个跑得起来的工程（main{后缀} + README + .gitignore）
  zwyy 运行   <文件{后缀}|目录>  类型检查后解释执行（--不检查 跳过检查）
  zwyy 检查   <文件{后缀}|目录>… 语法 + 类型检查，不执行（--json 给编辑器用）
  zwyy 构建   <文件{后缀}|目录>  编译成原生程序（C 后端 + gcc -O2，可用 --运行）
  zwyy 格式化 <文件{后缀}|目录>… 输出规范化源码；加 --写回 直接改文件（目录默认写回）
  zwyy 悬停   <文件{后缀}> <行> <列>   光标处的类型与定义位置（--json 给编辑器用）
  zwyy 调试   <文件{后缀}|目录>  带断点单步跑（n 步过 / s 步进 / c 继续 / b 行 / p 表达式）
  zwyy 打包   <文件{后缀}> --名称 记账本 --版本 1.0.0 --图标 图标.ico
  zwyy 包     新建|安装|列表|删除   项目的 依赖/ 目录管理
  zwyy 助写   <文件{后缀}>     涂鸦页 → 助写页（孩子的白话转成能跑的代码，--助写 强制）
  zwyy 例程   [需求]           一整件小作品：猜数字 / 判奇偶 / 算钱 / 抽选（不带参数列清单）
  zwyy 增量   <文件{后缀}> --看  边写边看：只算孩子刚改的那几行
  zwyy 预览   <文件{后缀}>     教学模式：把这一页跑出来做成一张卡片，用浏览器打开
                               （默认临时、五分钟自删；--留档 存到 文档/预览/）
  zwyy 练习   [档位|答|记录]    出 6 道口算 / 交答案 / 看进度（连对 6 题算掌握）
  zwyy 查库   [一句话]          「我想要…」→ 该用哪个库 + 能跑的最小样例
  zwyy 帮助   [名字]           总表；给个名字就查那一条（幼雅 帮助 列表.追加）
  zwyy 环境   [--修] [--json]  自检这台机器能不能跑幼雅；--修 自动补齐（装 gcc、建快捷方式…）
  zwyy 交互                      进入交互式环境（REPL）
  zwyy 版本                      显示版本

目录：路径写成目录时，有 main{后缀}（或 入口{后缀} / 主程序{后缀}）就用它，
      只有一个文件就用那个，有好几个就列出来让你挑。

简写：run / check / build / fmt / repl / version / debug / pack / pkg / env
      listen（助写） / recipe（例程） / watch（增量）
      preview（预览） / practice（练习） / libs（查库）

教学模式：文件头写 `特殊声明 幼儿`（8–12）/ `少年`（13–17）/ `青年`，这一页就按
      孩子的话来：说人话也能转成代码，py 段默认收着（--允许py 由大人放行一次），
      `预览` 能把它跑成一张卡片给孩子看。详见 文档/儿童模式.md

构建选项：--激进（-O3 + 本机指令集 + LTO）
          --允许溢出（按 C 绕回，不报溢出）
          --严格限制（每次赋值都查值域）  --汇编（留下 .s）  --运行（编完就跑）
          --精确行号（构建工程里也逐句刷行号，默认只在循环外刷）
          --全部错误（一次列全，不截断 5 条）

第一次用：
  幼雅 新建 我的第一个程序      → 幼雅 运行 我的第一个程序
  幼雅 例程 猜数字              → 照着它改，比看文档快
  卡住了 / 打不开：幼雅 环境 --修  或双击 一键配置.bat（全自动补齐，不用懂配置）
  想系统学：先看我.txt / 文档/命令行.md / 《幼雅完全教程》
  报错看不懂：提示里会指出「是不是想写 X」，照改就行【ZY 开头是幼雅自己的错误码】
"""


编码们 = ("utf-8-sig", "utf-8", "gb18030", "gbk", "big5", "latin-1")


def _读文件(路径):
    """按最可能的中文编码一档一档试。

    Windows 记事本「另存为 ANSI」出来的是 GBK，UTF-8 直接读会炸；
    latin-1 兜底保证再怪的字节也能读进来（顶多是乱码，不会崩）。
    """
    with open(路径, "rb") as f:
        原始 = f.read()
    for 码 in 编码们:
        try:
            return 原始.decode(码)
        except UnicodeDecodeError:
            continue
    return 原始.decode("utf-8", "replace")


# ---------------------------------------------------------------- 目录 / 批量
入口名们 = ("main" + 后缀, "入口" + 后缀, "主程序" + 后缀)

用法表 = {
    "运行": f"<文件{后缀}|目录> [--不检查]",
    "检查": f"<文件{后缀}|目录> … [--json]",
    "构建": f"<文件{后缀}|目录> [--运行] [--激进]",
    "格式化": f"<文件{后缀}|目录> … [--写回]",
    "悬停": f"<文件{后缀}> <行> <列> [--json]",
    "调试": f"<文件{后缀}|目录> [断点行…]",
    "打包": f"<文件{后缀}> --名称 记账本 --版本 1.0.0",
    "助写": f"<文件{后缀}>",
    "增量": f"<文件{后缀}> [--看]",
    "例程": "[需求文字]（不带参数列出所有例程）",
    "预览": f"<文件{后缀}> [--留档] [--不打开]",
    "练习": "[档位|答|记录] [答案…] [--答案]",
    "查库": "[一句话]（不带参数列出 56 个生态库的分组）",
}


def _目录里的幼雅文件(目录):
    """目录里（不往里钻）的幼雅文件，按名字排序。"""
    try:
        名们 = sorted(os.listdir(目录))
    except OSError:
        return []
    出 = []
    for n in 名们:
        if n.startswith(".") or not n.endswith(后缀):
            continue
        p = os.path.join(目录, n)
        if os.path.isfile(p):
            出.append(p)
    return 出


def _递归幼雅文件(目录):
    """目录连同子目录里的全部幼雅文件（跳过 . 开头与 __pycache__）。"""
    出 = []
    for 底, 子们, 名们 in os.walk(目录):
        子们[:] = [x for x in 子们 if not x.startswith(".") and x != "__pycache__"]
        for n in sorted(名们):
            if n.endswith(后缀) and not n.startswith("."):
                出.append(os.path.join(底, n))
    return sorted(出)


def _找入口(目录):
    """在目录里挑入口：main.zwyy / 入口.zwyy / 主程序.zwyy，否则唯一的那个。

    挑不出来就返回 None，让调用方把候选列给人看 —— 猜错文件比报错更糟。
    """
    for 名 in 入口名们:
        p = os.path.join(目录, 名)
        if os.path.isfile(p):
            return p
    文件们 = _目录里的幼雅文件(目录)
    if len(文件们) == 1:
        return 文件们[0]
    return None


def _相近文件提示(路径):
    """找不到文件时，看看同目录有没有名字相近的：`主程序.zwyy` 敲成 `主程续.zwyy`。"""
    目录 = os.path.dirname(os.path.abspath(路径)) or "."
    目标 = os.path.basename(路径)
    if not os.path.isdir(目录):
        return
    try:
        候选 = [n for n in os.listdir(目录) if n.endswith(后缀)]
    except OSError:
        return
    if not 候选:
        return
    import difflib
    像 = difflib.get_close_matches(目标, 候选, n=3, cutoff=0.5)
    if not 像:
        if len(候选) <= 8:
            sys.stderr.write("这个目录里有：" + "、".join(候选) + "\n")
        return
    sys.stderr.write("是不是想打开：" + "、".join(像) + "\n")


def _类型错误们(路径, 源码, 树):
    from .类型检查 import 检查
    return 检查(树, 路径, 源码)


def _教学一次一个(档, 总数):
    """教学档的「一次只讲一个错」：按档位给引导句和后面那句交代。"""
    引导 = {
        "幼儿": "先讲一个就好 —— 这里有一处需要调一下：",
        "少年": "先看这一处（一次只讲一个）：",
        "青年": "先处理这一处：",
    }.get(档, "先处理这一处：")
    剩下 = 总数 - 1
    if 剩下 <= 0:
        return 引导, ""
    后话 = {
        "幼儿": f"另外还有 {剩下} 处小问题。等这一处改好、再运行一次，我再跟你讲下一个。",
        "少年": f"另外还有 {剩下} 处，先把这一处改掉，我再往下说。",
        "青年": f"另外还有 {剩下} 处；这一处过了我再指出下一处。",
    }.get(档, f"另外还有 {剩下} 处。")
    return 引导, 后话


def _打印类型错误(错误列表, 上限=None):
    """默认只打前 5 条：一次摆 30 个错，人只会关掉窗口。

    想看全就 `--全部错误`（上限 30）。多行报错里同一处重复报的，这里再去一次重。
    """
    if 上限 is None:
        上限 = 30 if ("--全部错误" in sys.argv or "--all-errors" in sys.argv) else 5
    去过 = []
    见过 = set()
    for e in 错误列表:
        键 = (e.文件, e.行, e.列, str(e.消息))
        if 键 in 见过:
            continue
        见过.add(键)
        去过.append(e)
    for e in 去过[:上限]:
        sys.stderr.write(e.渲染() + "\n\n")
    if len(去过) > 上限:
        sys.stderr.write(
            f"…… 还有 {len(去过) - 上限} 个错误没列出"
            f"（加 `--全部错误` 一次看全）\n")


def _错误转JSON(路径, 错误列表):
    import json
    条目 = []
    for e in 错误列表:
        条目.append({
            "文件": e.文件 or 路径,          # 模块里的错误指向模块文件
            "行": e.行,
            "列": e.列,
            "长度": 1,
            "级别": "错误",
            "类别": e.类别,
            "消息": e.消息,
            "提示": e.提示,
        })
    return {"文件": 路径, "通过": not 错误列表, "错误": 条目}


def _报错(e, 静默=False):
    if 静默:
        return
    if isinstance(e, 幼雅错误):
        sys.stderr.write(e.渲染() + "\n")
    elif type(e).__name__ == "后端不支持":
        # 「还做不到」也是错误的一种，统一带码，别让它变成一句没编号的抱怨
        行们 = ["  │ " + 段.strip() for 段 in str(e).splitlines() if 段.strip()]
        sys.stderr.write("幼雅 未实现〔ZY6001〕 · 构建不了\n")
        sys.stderr.write("\n".join(行们) + "\n")
        sys.stderr.write(
            "  │ 提示：这条只挡「构建成原生」，不挡解释器——按 F5 或 `幼雅 运行` 一样跑，"
            "逻辑不用改。\n")
    else:
        sys.stderr.write(f"幼雅 内部错误 · {type(e).__name__}: {e}\n")


def _教学反馈(树):
    """教学档跑完之后，把「你刚才那么写，正经写法是这样」说一遍。"""
    from .错误 import 教学模式 as _档
    if not _档:
        return
    记录 = getattr(树, "宽容记录", None)
    if not 记录:
        return
    from .宽容 import 教学反馈
    文 = 教学反馈(记录, _档)
    if 文:
        sys.stderr.write("\n" + 文 + "\n")


def _打印提示(提示列表):
    for p in 提示列表:
        sys.stderr.write(f"提示：{p}\n")


def 命令增量(路径, 参数=None):
    """边写边看：孩子写到哪一行，我们就读到哪一行，只算变的那几行。"""
    import time as _t
    from .增量 import 增量助写, 逐行报告
    设置语言头(f"幼雅 {版本}")
    引擎 = 增量助写()
    看 = "--看" in sys.argv or "--watch" in sys.argv

    def 一拍(全文, 说出来=True):
        结果 = 引擎.喂(全文)
        验 = 引擎.能跑吗()
        if 说出来:
            sys.stderr.write(
                f"这一拍：重算 {结果['改了几行']} 行"
                f"（{'整份重来，像是粘贴' if 结果['全量'] else '只动变的那几行'}），"
                f"用时 {结果['耗时'] * 1000:.1f} ms"
                f" · 现在{'能跑' if 验['通过'] else '还不能跑'}\n")
            if 验["补过"]:
                sys.stderr.write("（要我兜底补：" + "；".join(验["补过"]) + "）\n")
        return 结果

    if not 看:
        全文 = _读文件(路径)
        一拍(全文)
        sys.stderr.write("\n" + 逐行报告(引擎) + "\n")
        return 0

    sys.stderr.write(f"盯着 {路径} 看，你写一行我读一行（Ctrl+C 停）\n\n")
    try:
        上次 = None
        while True:
            try:
                全文 = _读文件(路径)
            except OSError:
                全文 = ""
            if 全文 != 上次:
                上次 = 全文
                结果 = 一拍(全文)
                if 结果["改了几行"]:
                    for i in (引擎.上次重算 if not 结果["全量"]
                              else range(len(引擎.原文行))):
                        if i + 1 in 引擎.对照:
                            sys.stderr.write(
                                f"  第 {i + 1} 行：{引擎.原文行[i].strip()}"
                                f"  →  {引擎.译行[i].strip()}\n")
            _t.sleep(0.25)
    except KeyboardInterrupt:
        sys.stderr.write("\n停了。现在这份代码：\n\n")
        sys.stdout.write(引擎.代码)
        return 0


def 命令新建(目录):
    """建一个跑得起来的工程目录：main.zwyy + README.md + .gitignore。"""
    目录 = 目录 or ""
    if not 目录:
        sys.stderr.write("用法：幼雅 新建 <目录名>\n"
                         "  例：幼雅 新建 记账本\n"
                         "      幼雅 新建 .        （就在当前目录建）\n")
        return 2
    真 = os.path.abspath(目录)
    名 = os.path.basename(真.rstrip(os.sep)) or "我的工程"
    主 = os.path.join(真, "main" + 后缀)
    if os.path.exists(主):
        sys.stderr.write(f"{主} 已经在了，我不覆盖。要新工程就换个目录名。\n")
        return 2
    try:
        os.makedirs(真, exist_ok=True)
    except OSError as e:
        sys.stderr.write(f"建不了目录 {目录}：{e}\n")
        return 2

    主程序 = f'''# {名} —— 幼雅 工程
# 跑起来：幼雅 运行 main{后缀}      （入口叫 main{后缀}，也可以写 幼雅 运行 .）

显示 "你好，{名}！"

定义 平方（n：整数）-> 整数：
    返回 n * n

遍历 [1, 2, 3, 4, 5] 中 i：
    显示 "「{{i}}」的平方是「{{平方（i）}}」"
'''
    with open(主, "w", encoding="utf-8", newline="\n") as f:
        f.write(主程序)

    读我 = f'''# {名}

幼雅（zwyy）工程。入口是 `main{后缀}`。

| 想干什么 | 敲什么 |
| --- | --- |
| 跑起来 | `幼雅 运行 main{后缀}`（或 `幼雅 运行 .`） |
| 只检查不跑 | `幼雅 检查 .` |
| 排版 | `幼雅 格式化 . --写回` |
| 编成原生程序 | `幼雅 构建 main{后缀} --运行` |
| 查某个东西怎么用 | `幼雅 帮助 列表.追加` |

工程变大以后怎么放：同目录的 `别的{后缀}` 直接 `导入 别的`；
想分文件夹就用 `导入 子目录.工具`（自动找 `子目录/工具{后缀}`）。
'''
    with open(os.path.join(真, "README.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(读我)

    忽 = """__pycache__/
*.pyc
*.o
*.obj
*.exe
"""
    with open(os.path.join(真, ".gitignore"), "w", encoding="utf-8", newline="\n") as f:
        f.write(忽)

    print(f"✓ 建好了：{真}")
    for n in ("main" + 后缀, "README.md", ".gitignore"):
        print("  " + n)
    print(f"\n下一步：幼雅 运行 {主}")
    return 0


def _帮助儿童():
    """`幼雅 帮助 儿童`：一页把「孩子能用的东西」全摆出来。"""
    from . import 教学
    print("幼雅 · 儿童模式 / 教学模式")
    print("")
    print("一、开工前：文件第 1 行写一句身份")
    print("  特殊声明 幼儿    8–12：说人话也能变代码，py 段默认收着")
    print("  特殊声明 少年    13–17：直话 + 解释，py 段可用")
    print("  特殊声明 青年    18–22：接近工程口径，术语都说明白")
    print(f"  （`预声明 非 py` 打头、第 2 行才写 `特殊声明` 也认——{版本} 修的）")
    print("")
    print("二、孩子能用的 56 个库（按用处分 7 组）")
    for 组, 项 in 教学.库表():
        print("")
        print(f"  【{组}】")
        for 名, 说明 in 项:
            print(f"    {名}：{说明}")
    print("")
    print("三、三条命令")
    print("  幼雅 查库 我想要…      → 该用哪个库 + 能跑的最小样例")
    print("  幼雅 预览 文件.zwyy     → 跑一遍做成卡片，浏览器里看（临时，五分钟自删）")
    print("  幼雅 练习               → 出 6 道题；`练习 答 …` 交卷；`练习 记录` 看进度")
    print("")
    print("四、规矩（写死在这几处，不是口号）")
    print("  · 连续答对 6 题算掌握，掌握后不再出这一档的题")
    print("  · 预览默认不常驻：临时文件 + 五分钟自删，不启服务、不联网")
    print("  · py 段在幼儿档要大人加 --允许py，只放行这一次")
    print("  · 学习记录存在 ~/.youya/学习记录.json，删了就从头开始")
    return 0


def 命令帮助(参数):
    """`幼雅 帮助` 摆总表；`幼雅 帮助 列表.追加` 直接查那一条，不必先进 REPL。"""
    from . import 帮助 as 帮助模块
    词们 = [a for a in 参数 if not a.startswith("-")]
    if not 词们:
        print(帮助)
        return 0
    名 = " ".join(词们).strip()
    if 名 in ("儿童", "儿童模式", "教学", "教学模式"):
        return _帮助儿童()
    条 = 帮助模块.找(名)
    if 条 is None and "." in 名:
        # `列表.追加` 这种写法很自然，但条目可能就叫 `追加`
        短 = 名.split(".")[-1]
        条 = 帮助模块.找(短)
        if 条 is not None:
            名 = 短
    if 条 is not None:
        print(帮助模块.渲染(名))
        return 0
    # 库名（`帮助 随机`）、`帮助 库`、错误码（`帮助 ZY3101`）都走 渲染全部
    备 = 帮助模块.渲染全部(名)
    if 备 and not 备.startswith("没有叫"):
        print(备)
        return 0
    像 = 帮助模块.相似(名)
    if 像:
        sys.stderr.write(f"没有 `{名}` 这一条。是不是想查：{'、'.join(像)}\n"
                         f"（照这个样子敲：幼雅 帮助 {像[0]}）\n")
        return 2
    sys.stderr.write(f"没有 `{名}` 这一条。只敲 `幼雅 帮助` 能看到全部。\n")
    return 2


def 命令批量(命令, 路径们, 选项):
    """检查 / 格式化 一起吃多文件和整个目录。"""
    文件们 = []
    for p in 路径们:
        if os.path.isdir(p):
            文件们.extend(_递归幼雅文件(p))
        elif os.path.isfile(p) and p.endswith(后缀):
            文件们.append(p)
    文件们 = sorted(set(文件们))
    if not 文件们:
        sys.stderr.write(f"没找到要处理的 {后缀} 文件\n")
        return 2
    写回 = (命令 == "格式化") and ("--预览" not in 选项)
    好, 坏 = [], []
    for f in 文件们:
        if 命令 == "检查":
            print(f"\n--- {f}")
            码 = 命令检查(f, 输出json=False)
        else:
            码 = 命令格式化(f, 写回=写回)
        (好 if 码 == 0 else 坏).append(f)
    print()
    if 命令 == "检查":
        print(f"检查完 {len(文件们)} 个文件：{len(好)} 个通过，{len(坏)} 个有问题")
    elif 写回:
        print(f"已格式化 {len(好)} 个文件" + (f"；{len(坏)} 个有语法错没动" if 坏 else ""))
    else:
        print(f"预览 {len(好)} 个文件（想看内容就一次给一个文件；要落盘去掉 --预览）")
    for f in 坏:
        print("  没通过：" + f)
    return 0 if not 坏 else 1


def 命令例程(路径, 参数=None):
    """整份需求 → 整份能跑的程序（猜数字、判奇偶、算钱、抽选…）。"""
    from .例程 import 生成, 例程表
    from .助写 import 导出作品
    设置语言头(f"幼雅 {版本}")
    if not 路径:
        # 不带参数：把能做的都摆出来，比报错有用
        print("幼雅能做这些整件小作品（幼雅 例程 猜数字 照这个样子敲）：\n")
        for 词们, 名, _ in 例程表:
            print(f"  {名:<14}说一句带「{词们[0]}」的话就行")
        print("\n也可以给一个装了需求的文件：幼雅 例程 需求.txt")
        print("在交互环境里同样能直接敲 `例程 猜数字`，只给代码不落盘。")
        return 0
    if os.path.isfile(路径):
        需求 = _读文件(路径)
    else:
        需求 = 路径                     # 直接把那句话说给我，省得建文件
    名, 码, 说法 = 生成(需求)
    if not 码:
        sys.stderr.write(说法 + "\n")
        return 1
    sys.stderr.write(f"认出来了：{名}\n\n")
    sys.stdout.write(码)
    if "--不存" not in sys.argv:
        try:
            作品 = 导出作品(路径, {"代码": 码})
            sys.stderr.write(f"\n存好了：{作品}\n")
        except Exception as e:           # noqa: BLE001
            sys.stderr.write(f"没存成：{type(e).__name__}: {e}\n")
    return 0


def 命令助写(路径):
    """把涂鸦页转成助写页：两页都摆出来，顺手存一份作品。"""
    from .助写 import 转义, 两页, 导出作品, 页面类型
    设置语言头(f"幼雅 {版本}")
    源码 = _读文件(路径)
    页, 档 = 页面类型(源码)
    if 页 != "涂鸦页":
        sys.stderr.write(
            "这一页不是涂鸦页，所以我不动它。\n\n"
            "涂鸦页 = 第 1 行写 `特殊声明 幼儿`（或 少年 / 青年）。\n"
            "写了这一行，孩子怎么顺口怎么写，我负责翻译；\n"
            "没写，它就是一个正经工程文件，语法该严就严。\n")
        return 2
    结果 = 转义(源码, 档)
    sys.stderr.write(两页(结果) + "\n")
    if 结果.get("备注"):
        sys.stderr.write("说明：" + 结果["备注"] + "\n")
    try:
        作品 = 导出作品(路径, 结果)
        sys.stderr.write(f"作品已存：{作品}\n")
    except Exception as e:               # noqa: BLE001
        sys.stderr.write(f"作品没存成：{type(e).__name__}: {e}\n")
    return 0


def _是涂鸦(源码):
    """第 1 行是教学档的 `特殊声明`，而且没说 `--不助写`：这份就按涂鸦走。"""
    if "--不助写" in sys.argv or "--no-listen" in sys.argv:
        return False
    from .助写 import 页面类型
    页, _ = 页面类型(源码)
    return 页 == "涂鸦页"


def 命令运行(路径, 参数=None):
    from .运行时 import 跑源
    from .值 import 用户抛出
    设置语言头(f"幼雅 {版本}")
    源码 = _读文件(路径)
    参数 = [a for a in (参数 or []) if not a.startswith("--")]
    if "--允许py" in sys.argv or "--allow-py" in sys.argv:
        from .教学 import 允许一次py
        允许一次py()
    助写结果 = None
    if "--助写" in sys.argv or "--listen" in sys.argv or _是涂鸦(源码):
        from .助写 import 转义, 两页, 页面类型
        _, 档 = 页面类型(源码)
        结果 = 转义(源码, 档 or "幼儿")
        改过了 = 结果["代码"].strip() != 源码.strip()
        if 改过了 or "--助写" in sys.argv or "--listen" in sys.argv:
            助写结果 = 结果
            sys.stderr.write(两页(助写结果) + "\n")
            if 助写结果.get("备注"):
                sys.stderr.write("说明：" + 助写结果["备注"] + "\n")
            源码 = 助写结果["代码"]
    不检查 = "--不检查" in sys.argv or "--no-check" in sys.argv

    from .语法 import 解析
    from .模块合并 import 合并
    _本页口气 = ""
    try:
        树, 提示 = 解析(源码, 路径)
        # 这一页的口气在第一次解析时定下来（`特殊声明`），赶紧记一份：
        # 合并 / 类型检查都会再解析一遍，那几遍拿不到文件头，会把口径冲成空串。
        from .错误 import 教学模式 as _口气
        _本页口气 = _口气 or _本页口气
        合并(树, 路径)          # `导入 自己写的模块` 在这里摊平
    except 幼雅错误 as e:
        # 闻声转义：教学档（`特殊声明 幼儿/少年/青年`）里孩子写的是大白话，
        # 语法看不明白不算他的错 —— 助写层接手，把话转成代码，再跑一遍。
        from .错误 import 教学模式 as _教小孩
        if (not 助写结果) and _教小孩:
            from .助写 import 转义, 两页
            助写结果 = 转义(源码)
            try:
                树, 提示 = 解析(助写结果["代码"], 路径)
                合并(树, 路径)
                源码 = 助写结果["代码"]
                sys.stderr.write(两页(助写结果) + "\n")
                if 助写结果.get("备注"):
                    sys.stderr.write("说明：" + 助写结果["备注"] + "\n")
            except 幼雅错误:
                _报错(e)
                return 1
        else:
            _报错(e)
            return 1

    # 跑之前把这一页的口气补回来（见上面 `_本页口气` 那段说明）：类型检查完
    # 全局口径可能已经是空串，`py` 段的幼儿闸门会因此形同虚设。
    from .错误 import 设置教学模式 as _设口气
    _设口气(_本页口气)

    if not 不检查:
        错误 = _类型错误们(路径, 源码, 树)
        # 词法层的友好提示（漏空格、关键字撞名字）在报错之前先放出来：
        # 以前这条路只在跑通之后才打印，于是「显示x」这种最该给提示的场合反而看不到。
        _打印提示(提示)
        if 错误:
            from .错误 import 教学模式 as _教小孩
            if _教小孩 and "--不兜底" not in sys.argv:
                # 兜底：转义都完了还过不了检查，就替他把缺的那口气补上
                from .助写 import 兜底
                新码, 补过 = 兜底(源码, _教小孩)
                if 新码 and 补过 and 新码 != 源码:
                    源码 = 新码
                    try:
                        树, 提示 = 解析(源码, 路径)
                        合并(树, 路径)
                        错误 = _类型错误们(路径, 源码, 树)
                    except 幼雅错误:
                        pass
                    sys.stderr.write(
                        "这段我先替你补上了：\n"
                        + "".join("    " + x + "\n" for x in 补过)
                        + "（先让它跑起来，回头你自己把这句改成想要的样子。）\n\n")
            if 错误 and _教小孩:
                # 教学档（幼儿 / 少年 / 青年）：一次只讲一个错，改完再看下一个
                引导, 后话 = _教学一次一个(_教小孩, len(错误))
                sys.stderr.write(引导 + "\n\n")
                sys.stderr.write(错误[0].渲染() + "\n")
                if 后话:
                    sys.stderr.write("\n" + 后话 + "\n")
                return 1
            if not 错误:
                # 兜底补完就通了：这条路上没剩下要说的，继续往下跑
                pass
            else:
                sys.stderr.write(
                    f"幼雅 类型错误 · {路径}（{len(错误)} 个问题，没有执行）\n\n")
                _打印类型错误(错误)
                sys.stderr.write(
                    "\n真的想跳过检查直接跑，加 `--不检查`。\n"
                    "但静态类型是幼雅的立足点，建议先把类型改对。\n")
                return 1

    if any(n.种类 == "c块" for n in 树.语句):
        sys.stderr.write(
            "提示：这段里有 `c` 块，解释器跑不了 C，自动改用原生构建（Ctrl+B 那套）\n")
        return 命令构建(路径, list(参数 or []) + ["--运行"])

    from .运行时 import 跑树
    _设口气(_本页口气)          # 跑之前把这一页的口气补回来（见上面那段说明）
    try:
        I = 跑树(树, 路径, 程序参数=list(参数 or []), 源码=源码, 提示=提示)
        _打印提示(I.提示)
        _教学反馈(树)
        if 助写结果 is not None:
            from .助写 import 导出作品
            try:
                作品 = 导出作品(路径, 助写结果)
                sys.stderr.write(f"\n这份作品存好了：{作品}\n")
            except Exception as e:       # noqa: BLE001
                sys.stderr.write(f"作品没存成：{type(e).__name__}: {e}\n")
        return 0
    except 用户抛出 as e:
        对 = e.对象
        from .错误 import 教学模式 as _教小孩
        if _教小孩 == "幼儿":
            sys.stderr.write(
                "别急，程序跑到这儿自己停了下来：\n"
                f"  位置：{对.位置 or 路径}\n"
                f"  它说的是：{对.描述}\n"
                f"  （这条是你自己在代码里 `抛出` 出来的，叫「{对.类型名}」）\n"
                "  看看那个位置的条件是不是没考虑周全，改完再跑一次就行。\n"
            )
        elif _教小孩:
            sys.stderr.write(
                "程序自己停在了这里（你代码里 `抛出` 的）:\n"
                f"  位置：{对.位置 or 路径}\n"
                f"  类型：{对.类型名}\n"
                f"  描述：{对.描述}\n"
                "  先看那个位置的条件是不是漏了一种情况。\n"
            )
            return 1
        sys.stderr.write(
            f"幼雅 运行错误 · {对.位置 or 路径}\n"
            f"  │ {对.描述}\n"
            f"  │ 类型：{对.类型名}\n"
        )
        return 1
    except 幼雅错误 as e:
        _报错(e)
        return 1
    except SystemExit as e:
        return int(e.code or 0)
    except KeyboardInterrupt:
        sys.stderr.write("已中断\n")
        return 130
    except Exception as e:
        import traceback
        sys.stderr.write(f"幼雅 内部错误 · {type(e).__name__}: {e}\n")
        traceback.print_exc()
        return 2


def _打印优化报告(路径, 强制=False):
    """`构建工程` 下把「哪里会退化成动态」列出来：这份报告就是提速的清单。"""
    from .类型检查 import 上次性能提示
    from .错误 import 构建工程模式
    if not (构建工程模式 or 强制) or not 上次性能提示:
        return
    sys.stderr.write(
        f"优化报告 · {路径}：有 {len(上次性能提示)} 处类型没定下来，"
        "编译时会退化（能跑，但拿不到最快）\n")
    for 名, 行, 型 in 上次性能提示[:20]:
        sys.stderr.write(f"  第 {行} 行  `{名}` 是「{型}」\n")
    if len(上次性能提示) > 20:
        sys.stderr.write(f"  …… 还有 {len(上次性能提示) - 20} 处\n")
    sys.stderr.write(
        "  改法：给它写类型（`名：整数64 = …`），或者让它的来源类型明确。\n\n")


def 命令检查(路径, 输出json=False):
    from .语法 import 解析
    设置语言头(f"幼雅 {版本}")
    源码 = _读文件(路径)
    from .模块合并 import 合并
    try:
        树, 提示 = 解析(源码, 路径)
        合并(树, 路径)
    except 幼雅错误 as e:
        if 输出json:
            import json
            print(json.dumps({"文件": 路径, "通过": False, "错误": [{
                "文件": 路径, "行": e.行, "列": e.列, "长度": 1,
                "级别": "错误", "类别": e.类别, "消息": e.消息,
                "提示": e.提示}]}, ensure_ascii=False))
            return 1
        _报错(e)
        return 1

    错误 = _类型错误们(路径, 源码, 树)

    if 输出json:
        import json
        print(json.dumps(_错误转JSON(路径, 错误), ensure_ascii=False))
        return 1 if 错误 else 0

    _打印提示(提示)
    if 错误:
        sys.stderr.write(
            f"幼雅 类型错误 · {路径}（{len(错误)} 个问题）\n\n")
        _打印类型错误(错误)
        return 1
    print(f"✓ {路径} 语法与类型都通过")
    if 提示:
        print(f"  有 {len(提示)} 条提示，建议看一下")
    _打印优化报告(路径)
    return 0


def 命令构建(路径, 参数=None):
    """把源码编译成原生可执行文件（经 C 后端 + gcc -O2）。"""
    from .语法 import 解析
    from .类型检查 import 检查
    from .后端C import 构建, 后端不支持
    参数 = 参数 or []
    设置语言头(f"幼雅 {版本}")
    源码 = _读文件(路径)
    from .模块合并 import 合并
    try:
        树, 提示 = 解析(源码, 路径)
        合并(树, 路径)
    except 幼雅错误 as e:
        _报错(e)
        return 1

    错误 = 检查(树, 路径, 源码)
    _打印提示(提示)          # 构建这条路以前也不打印提示，理由同 命令运行
    if 错误:
        sys.stderr.write(f"幼雅 类型错误 · {路径}（{len(错误)} 个问题）\n\n")
        _打印类型错误(错误)
        sys.stderr.write("\nC 后端只接受类型全部确定的程序，先把上面这些改掉。\n")
        return 1

    _打印优化报告(路径, 强制=bool(getattr(树, "构建工程", False)))

    输出 = None
    if "--输出" in 参数:
        i = 参数.index("--输出")
        if i + 1 < len(参数):
            输出 = 参数[i + 1]

    try:
        exe, c路径, 编译器 = 构建(树, 路径, 源码, 输出,
                                    允许溢出=("--允许溢出" in 参数),
                                    调试=("--调试" in 参数 or "-g" in 参数),
                                    激进=("--激进" in 参数),
                                    严格限制=("--严格限制" in 参数),
                                    留汇编=("--汇编" in 参数),
                                    精确行号=("--精确行号" in 参数))
    except 后端不支持 as e:
        _报错(e)
        return 1
    try:
        除路径 = os.path.relpath(c路径)
    except ValueError:          # C 文件与当前目录不在同一个盘（例如 --输出 指到 C 盘）
        除路径 = c路径
    档 = ("-O3 -march=native -flto" if "--激进" in 参数
          else ("-O3 构建工程" if getattr(树, "构建工程", False) else "-O2"))
    print(f"✓ 编译完成 · {编译器} {档}")
    print(f"  C 源码  {除路径}")
    print(f"  可执行  {exe}")
    if "--运行" in 参数 or "--跑" in 参数:
        import subprocess
        print("—— 运行 ——")
        # POSIX 下 execve 不搜当前目录：裸文件名（如 `例`）必须补成 `./例`
        if os.name != "nt" and os.sep not in exe and "/" not in exe:
            exe = os.path.join(".", exe)
        r = subprocess.run([exe])
        return r.returncode
    return 0


def 命令格式化(路径, 写回=False):
    from .语法 import 解析
    from .格式化 import 格式化源码
    设置语言头(f"幼雅 {版本}")
    源码 = _读文件(路径)
    try:
        解析(源码, 路径)
    except 幼雅错误 as e:
        _报错(e)
        return 1
    新 = 格式化源码(源码)
    if 写回:
        if 新 == 源码:
            print(f"（不用改）{路径}")
            return 0
        with open(路径, "w", encoding="utf-8", newline="\n") as f:
            f.write(新)
        省 = len(源码) - len(新)
        print(f"已格式化：{路径}（{省:+d} 字节）" if 省 else f"已格式化：{路径}")
        return 0
    sys.stdout.write(新)
    return 0


# ---------------------------------------------------------------- REPL 的输入增强

def _交互历史文件():
    return os.path.join(os.path.expanduser("~"), ".zwyy_历史")


def _补全候选(取词, text):
    全部词 = 取词()
    if "." in text:
        前 = text.rsplit(".", 1)[0]
        候选 = [w for w in 全部词 if w.startswith(前 + ".")]
    else:
        候选 = [w for w in 全部词 if w.startswith(text)]
    return 候选[:60]


def _装输入增强(取词):
    """REPL 的 ↑↓ 历史与 Tab 补全。拿不到就老老实实退回裸 input。

    三档：
    1. Linux / macOS：自带 `readline`。
    2. Windows + Python 3.13 以上：自带 `_pyrepl.readline`（新版交互环境那套），
       先 `_setup({})` 把 `input` 换成带行编辑的版本，再换上自己的补全器。
    3. 都没有（老 Windows 或管道喂命令）：不打补丁，只提示一句。

    历史存 `~/.zwyy_历史`，下次进来还能翻上一次敲过的东西。
    """
    if os.environ.get("ZWYY_不用行编辑"):
        return None
    if not (getattr(sys.stdin, "isatty", lambda: False)()):
        return None                  # 管道 / 重定向：行编辑没意义，裸 input 最稳
    库 = None
    try:
        import readline as 库
    except Exception:                # noqa: BLE001
        try:
            from _pyrepl import readline as 库      # Python 3.13+ Windows 自带
            库._setup({})
        except Exception:            # noqa: BLE001
            return None
    try:
        历史 = _交互历史文件()
        if os.path.exists(历史):
            库.read_history_file(历史)
    except Exception:                # noqa: BLE001
        pass
    try:
        库.set_history_length(2000)
    except Exception:                # noqa: BLE001
        pass

    def 补(text, state):
        if state == 0:
            补.候选 = _补全候选(取词, text)
        return 补.候选[state] if state < len(补.候选) else None

    补.候选 = []
    try:
        库.set_completer(补)
        # 别把 `.` 当分隔符，`列表.追` 要整体拿去补
        库.set_completer_delims(" \t\n=:：，,（）()[]【】。；;+-*/<>!\"'")
    except Exception:                # noqa: BLE001
        pass
    try:
        库.parse_and_bind("tab: complete")
        库.parse_and_bind("set editing-mode emacs")
    except Exception:                # noqa: BLE001
        pass
    return 库


def _存交互历史(readline):
    try:
        readline.write_history_file(_交互历史文件())
    except Exception:                # noqa: BLE001
        pass


def _交互命令(行):
    """交互环境里直接敲命令行命令（例程 / 新建 / 检查 / 格式化）。

    返回 True 表示这一行已被当成命令处理掉，不再逐行当代码解析。
    """
    段 = 行.split(None, 1)
    头 = 段[0]
    尾 = 段[1].strip() if len(段) > 1 else ""
    try:
        if 头 in ("检查", "格式化"):
            if not 尾:
                print(f"用法：{头} <文件或目录>"
                      + ("  [--预览]" if 头 == "格式化" else ""))
                return True
            选项 = []
            if "--预览" in 尾:
                选项 = ["--预览"]
                尾 = 尾.replace("--预览", "").strip()
            命令批量(头, [尾], 选项)
            return True
        if 头 in ("新建", "建工程", "新工程"):
            if not 尾:
                print("用法：新建 <目录>   （例：新建 我的第一个程序）")
                return True
            命令新建(尾)
            return True
        if 头 == "例程":
            if not 尾:
                命令例程("", None)
                return True
            # 交互里只给代码，不落盘；想存成品就退出去用 `幼雅 例程 需求 名字.zwyy`
            sys.argv.append("--不存")
            try:
                命令例程(尾, None)
            finally:
                sys.argv.remove("--不存")
            return True
    except 幼雅错误 as e:
        _报错(e)
        return True
    except SystemExit:
        return True
    return False


def 命令交互():
    from .运行时 import 解释器
    from .语法 import 解析
    from .词法 import 关键字集
    设置语言头(f"幼雅 {版本}")
    I = 解释器("<交互>")

    def 取词():
        词 = set(关键字集)
        try:
            from . import 帮助 as 帮助模块
            词.update(帮助模块.名字们())
        except Exception:            # noqa: BLE001
            pass
        try:
            词.update(I.全局.变量.keys())
        except Exception:            # noqa: BLE001
            pass
        return sorted(词)

    readline = _装输入增强(取词)
    print(f"幼雅 {版本} 交互环境（输入 退出 结束）")
    print("先试：例程 · 帮助 显示 · 新建 我的程序 —— 这几样在交互里能直接敲")
    if readline is not None:
        print("↑↓ 翻历史，Tab 补全（关键字 / 内置 / 库成员 / 自己的变量），Ctrl+C 清空当前输入")
    else:
        print("（这台机器没有 readline：↑↓ 历史和 Tab 补全用不了，其他照旧）")
    缓冲 = []
    while True:
        try:
            提示符 = "＞＞＞ " if not 缓冲 else "…   "
            行 = input(提示符)
        except KeyboardInterrupt:
            缓冲 = []                # Ctrl+C 只清这一坨，不退出去
            print()
            continue
        except EOFError:
            print()
            break
        if not 缓冲 and 行.strip() in ("退出", "quit", "exit", "再见"):
            break
        if not 行.strip():
            continue
        if not 缓冲 and _交互命令(行.strip()):
            continue
        缓冲.append(行)
        源码 = "\n".join(缓冲)
        try:
            树, 提示 = 解析(源码, "<交互>")
        except 幼雅错误 as e:
            # 可能只是还没写完（缩进块），先不报错
            if "缩进" in e.消息 or "语句块" in e.消息 or "文件结尾" in e.消息:
                continue
            _报错(e)
            缓冲 = []
            continue
        I.行列表 = 源码.split("\n")
        I.提示 = 提示
        _打印提示(提示)
        try:
            I.执行程序(树)
        except Exception as e:
            from .值 import 用户抛出
            if isinstance(e, 用户抛出):
                sys.stderr.write(f"幼雅 运行错误 · {e.对象.描述}\n")
            elif isinstance(e, 幼雅错误):
                _报错(e)
            else:
                sys.stderr.write(f"幼雅 内部错误 · {type(e).__name__}: {e}\n")
        缓冲 = []
    if readline is not None:
        _存交互历史(readline)
    return 0


别名 = {
    "run": "运行", "check": "检查", "fmt": "格式化",
    "format": "格式化", "build": "构建", "compile": "构建",
    "repl": "交互", "version": "版本",
    "hover": "悬停", "def": "悬停", "definition": "悬停",
    "悬停": "悬停", "定义": "悬停",
    "debug": "调试", "调试": "调试",
    "pack": "打包", "打包": "打包", "发行": "打包",
    "pkg": "包", "包": "包", "依赖": "包",
    "助写": "助写", "写": "助写", "listen": "助写",
    "预览": "预览", "preview": "预览", "看效果": "预览", "卡片": "预览",
    "练习": "练习", "practice": "练习", "刷题": "练习",
    "查库": "查库", "找库": "查库", "libs": "查库", "库": "查库",
    "例程": "例程", "小作品": "例程", "recipe": "例程",
    "新建": "新建", "建工程": "新建", "新工程": "新建",
    "new": "新建", "init": "新建", "create": "新建",
    "增量": "增量", "边写边看": "增量", "watch": "增量",
    "运行": "运行", "检查": "检查", "格式化": "格式化",
    "交互": "交互", "版本": "版本", "构建": "构建", "编译": "构建",
    "--version": "版本", "-v": "版本", "--版本": "版本",
    "－v": "版本", "-V": "版本",
    "help": "帮助", "--help": "帮助", "-h": "帮助", "帮助": "帮助",
    "环境": "环境", "配置": "环境", "自检": "环境", "env": "环境",
    "setup": "环境", "doctor": "环境",
}


def 命令调试(路径, 参数=None):
    """带断点 / 单步地跑：解释器每执行一条语句都回来问一句要不要停。"""
    from .语法 import 解析
    from .模块合并 import 合并
    from .运行时 import 跑树
    from .调试器 import 调试器
    from .值 import 用户抛出

    设置语言头(f"幼雅 {版本}")
    源码 = _读文件(路径)
    try:
        树, 提示 = 解析(源码, 路径)
        合并(树, 路径)
    except 幼雅错误 as e:
        _报错(e)
        return 1

    from .类型检查 import 检查
    错误 = 检查(树, 路径, 源码)
    # 词法层的友好提示（漏空格、关键字撞名字）在报错之前先放出来：
    # 以前这条路只在跑通后才打印，于是「显示x」这种最需要提示的场合反而看不到提示。
    _打印提示(提示)
    if 错误:
        sys.stderr.write(f"幼雅 类型错误 · {路径}（{len(错误)} 个问题，没有执行）\n\n")
        _打印类型错误(错误)
        return 1

    断点们 = set()
    条件们 = {}
    余 = list(参数 or [])
    for i, a in enumerate(余):
        if a in ("--断点", "-b") and i + 1 < len(余):
            原文 = 余[i + 1]
            行文, _, 条件文 = 原文.partition(":")
            try:
                行号 = int(行文)
            except ValueError:
                sys.stderr.write(f"--断点 后面要行号（可写「12:甲 > 3」做条件断点），这里是 {原文}\n")
                return 2
            断点们.add(行号)
            if 条件文.strip():
                条件们[行号] = 条件文.strip()

    调 = 调试器()
    调.断点 = set(断点们)
    调.条件 = dict(条件们)
    if not 调.断点:
        调.步 = "步进"
    print(f"幼雅 调试 · {路径}")
    print("n 步过  s 步进  c 继续  b 行 [条件]  d 行  B 断点  p 表达式  l 源码  q 退出")
    try:
        I = 跑树(树, 路径, 程序参数=[], 源码=源码, 提示=提示, 调试器=调)
        _打印提示(I.提示)
        return 0
    except 用户抛出 as e:
        对 = e.对象
        sys.stderr.write(f"幼雅 运行错误 · {对.位置 or 路径}\n  │ {对.描述}\n")
        return 1
    except 幼雅错误 as e:
        _报错(e)
        return 1
    except SystemExit as e:
        return int(e.code or 0)
    except KeyboardInterrupt:
        sys.stderr.write("已中断\n")
        return 130


def 命令悬停(路径, 行, 列, 输出json=False):
    """光标处的类型 + 定义位置。编辑器 hover / 转到定义 都走这里。"""
    import json
    from .悬停 import 悬停
    源码 = _读文件(路径)
    结果 = 悬停(源码, 路径, 行, 列)
    if 结果 is None:
        if 输出json:
            print("{}")
        else:
            print("（这里没有可看的东西）")
        return 0
    if 输出json:
        print(json.dumps(结果, ensure_ascii=False))
        return 0
    种类 = (结果.get("定义") or {}).get("种类")
    打印种类 = {"变量": "变量", "参数": "参数", "字段": "字段"}.get(种类, 种类 or "")
    print(结果["词"] + (f"：{结果['类型']}" if 结果.get("类型") else ""))
    if 打印种类:
        print(f"（{打印种类}）")
    if 结果.get("定义"):
        定义 = 结果["定义"]
        print(f"定义在 {定义['行']} 行 {定义['列']} 列")
    return 0


def _开行缓冲(流):
    """让 stdout/stderr 变成行缓冲：管道 / IDE 捕获下也能一条一条出来。

    不这么做的话，程序输出会攒到进程结束才一次性倒给调用方，
    `显示 + 时间.延时` 看起来就像卡死。
    """
    try:
        if getattr(流, "line_buffering", False):
            return
        重配 = getattr(流, "reconfigure", None)
        if 重配 is not None:
            重配(line_buffering=True)
    except Exception:                    # noqa: BLE001 —— 老环境没有 reconfigure
        pass


def _备好示例():
    """保证 示例/第一个程序.zwyy 在。新手第一件事就是跑它。"""
    路 = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      "示例", "第一个程序.zwyy")
    if os.path.exists(路):
        return 路
    稿 = (
        '显示 "你好，我是幼雅。"\n'
        "\n"
        "数 = 0\n"
        "循环 数 < 3：\n"
        "    数 = 数 + 1\n"
        '    显示 "第 " + 文本(数) + " 次"\n'
        "\n"
        "如果 数 > 2：\n"
        '    显示 "跑完了，数正好是 3。"\n'
    )
    try:
        os.makedirs(os.path.dirname(路), exist_ok=True)
        with open(路, "w", encoding="utf-8", newline="\n") as f:
            f.write(稿)
    except OSError:
        return ""
    return 路


def _开头引导():
    """什么都没敲（双击 幼雅.bat 就是这种）：第一次给引导，然后直接进交互。

    以前没参数就只打印一大篇帮助、然后退出——新手看一眼窗口就没了，
    不知道该敲什么。现在改成「说三句话 + 直接给他一个能敲的地方」。
    """
    _备好示例()
    标记 = os.path.join(os.path.expanduser("~"), ".幼雅_打过招呼")
    第一次 = not os.path.exists(标记)
    print(f"幼雅 {版本} —— 用中文写程序。")
    if 第一次:
        print()
        print("  第一次用，照着这个顺序敲就行：")
        print("    1. 例程                     看几个能直接跑的样例")
        print("    2. 运行 示例/第一个程序.zwyy  跑一下，看看输出")
        print("    3. 新建 我的程序              在 我的程序.zwyy 里开个空本子")
        print()
        print("  想看全部名字：帮助 显示      退出：敲 退出")
        try:
            with open(标记, "w", encoding="utf-8") as f:
                f.write("打过招呼了，下次只提一句。删掉这个文件，引导会再来一遍。\n")
        except OSError:
            pass
    else:
        print("  敲 例程 看样例，敲 帮助 看命令，敲 退出 走人。")
    if not (sys.stdin and getattr(sys.stdin, "isatty", lambda: False)()):
        # 不是真终端（被脚本/管道调用）就别赖着不走
        print()
        print(帮助)
        return 0
    print()
    return 命令交互()


def 命令预览(路径, 参数=None):
    """教学模式预览：跑一遍，做成一张卡片，用系统浏览器打开。"""
    from . import 教学
    from . import 预览 as _预览
    参数 = 参数 or []
    from .助写 import 页面类型
    from . import 错误 as _错误
    页, 档 = 页面类型(_读文件(路径))
    if 页 == "涂鸦页" and not _错误.教学模式:
        _错误.教学模式 = 档          # 这一页的口气，先认下来再预览
    if not 教学.是教学():
        sys.stderr.write(
            "预览只在教学模式里开：文件第 1 行写 `特殊声明 幼儿`"
            "（或 少年 / 青年）再试一次。\n"
            "工程文件看结果用 `幼雅 运行`，不需要这张卡片。\n")
        return 2
    if "--允许py" in 参数 or "--allow-py" in 参数:
        教学.允许一次py()
    留档 = "--留档" in 参数 or "--save" in 参数
    打开 = not ("--不打开" in 参数 or "--no-open" in 参数)
    出 = _预览.预览(路径, 留档=留档, 自动打开=打开)
    if 留档:
        print(f"已留档：{出}")
    else:
        print(f"临时卡片：{出}")
        print("（五分钟自删；要留一份给大人看，加 --留档，存到 文档/预览/）")
    print(f"档位：{教学.当前档() or '（未声明）'} · 不联网、不进服务器")
    return 0


def 命令练习(参数):
    """练习：出题 → 交答案 → 记进度。连续答对 6 题算掌握（用户定的规则）。"""
    from . import 教学
    参数 = 参数 or []
    # 子命令只看第一个「不是选项」的词：`练习 --答案` 不该被当成子命令 "--答案"
    子 = next((a for a in 参数 if not a.startswith("-")), "")
    记 = 教学.读记录()

    if 子 in ("记录", "进度", "report"):
        坏 = 记.get("_坏了备份在")
        if 坏:
            sys.stderr.write("原来那份学习记录读不出来（文件坏了），我原样留了一份：\n"
                             f"  {坏}\n现在从零开始记；想找回旧数据，把那份改名回 学习记录.json。\n")
        会 = 记.get("掌握", [])
        print("学习记录：" + 教学.记录路径())
        for 名, _ in 教学.知识点:
            对 = 记["答对"].get(名, 0)
            错 = 记["答错"].get(名, 0)
            连 = 记["连对"].get(名, 0)
            标 = "已掌握" if 名 in 会 else f"连对 {连}/{教学.掌握门槛}"
            print(f"  {名}：对 {对} · 错 {错} · {标}")
        if 会:
            print(f"\n已掌握：{'、'.join(会)}")
            print(f"接下来练：第 {教学.下一档()} 档（{'加减乘除'[教学.下一档() - 1]}）")
        else:
            print("\n还没掌握任何一档：连续答对 6 题就算会了，会了就不再出这一档的题。")
        return 0

    if 子 in ("答", "判", "answer"):
        题们 = 记.get("上次题", [])
        if not 题们:
            if 记.get("已交卷"):
                sys.stderr.write("这组题已经交过了（交过一次就作废，免得同一组答案反复刷分）。\n"
                                 "再出一组：幼雅 练习\n")
            else:
                sys.stderr.write("还没有出过题：先跑 `幼雅 练习` 出一组。\n")
            return 2
        名 = 记.get("上次知识点", "加法")
        案们 = []
        for a in 参数:
            if a.startswith("--") or a == 子:
                continue
            # 一个参数里塞了「12，7」也拆开：孩子拿中文逗号分答案很正常
            for 片 in a.replace("，", " ").replace("、", " ").replace(",", " ").split():
                案们.append(片)
        if not 案们:
            sys.stderr.write("一题都没写答案：`幼雅 练习 答 12 7 30 …`（按题的顺序写）\n"
                             "这不算你答错，所以这次不记分。\n")
            return 2
        if len(案们) > len(题们):
            sys.stderr.write(f"这组只有 {len(题们)} 题，多写的 {len(案们) - len(题们)} 个答案我没算。\n")
        if len(案们) < len(题们):
            sys.stderr.write(f"只写了 {len(案们)} 个答案：前 {len(案们)} 题判了，"
                             f"后 {len(题们) - len(案们)} 题按「没写」跳过，不算错。\n")
        对 = 0
        刚 = None
        for i, (题面, 真) in enumerate(题们):
            if i >= len(案们):
                print(f"  {题面} = （没写，跳过）")
                continue
            给 = 案们[i]
            好不好 = 教学.判题(题面, 给)
            if 好不好:
                对 += 1
            状 = 教学.记一题(名, 好不好)
            刚 = 状 if 状.get("刚掌握") else 刚
            print(f"  {题面} = {给 or '（没写）'}  {'对' if 好不好 else '不对，答案是 ' + str(真)}")
            print(f"     {名}：连对 {状['连对']}/{教学.掌握门槛}")
        # 交过就作废这组：不然同一组答案能重复提交，连对会被刷上去，记录就不真了
        # 重新读一遍再写：循环里 `记一题` 已经把分数落盘了，
        # 拿开头那份快照去写会把这一组刚挣的分数盖掉（0.12.57 自审时抓到的）。
        最新 = 教学.读记录()
        最新["上次题"] = []
        最新["上次知识点"] = 名
        最新["已交卷"] = True
        教学.写记录(最新)
        有效 = min(len(案们), len(题们))
        print(f"\n这一遍答对 {对}/{有效}。")
        if 刚:
            print(f"连续答对 {教学.掌握门槛} 题，{名} 就算掌握了 —— 不再出这一档，"
                  f"下一档练第 {教学.下一档()} 档。")
        elif 对 < len(题们):
            print("错的那几题别急着过：把错的地方再算一遍，比多刷十题有用。")
        return 0

    位置 = [a for a in 参数 if not a.startswith("-")]
    后 = 位置[1:]
    档 = 教学.下一档()
    题数 = 6
    if 位置 and 位置[0].isdigit():
        if int(位置[0]) <= 4:
            档 = int(位置[0])
        else:
            # 只有一个数又大于 4：当题数看（`练习 12` 出 12 题）
            题数 = min(20, int(位置[0]))
            if int(位置[0]) > 20:
                sys.stderr.write("一组最多 20 题，按 20 出（题太多孩子会烦）。\n")
    elif 位置:
        sys.stderr.write(f"看不懂「{位置[0]}」，按默认给你出 {题数} 题。\n"
                         "用法：幼雅 练习 [1-4] [题数] [--答案]\n")
    for a in 后:
        if a.isdigit():
            # 第二个数才是题数：`练习 1 1` 是「第 1 档出 1 题」，别按值去比
            题数 = max(1, int(a))
            if 题数 > 20:
                sys.stderr.write("一组最多 20 题，按 20 出（题太多孩子会烦）。\n")
                题数 = 20
    题们 = 教学.出题(档, 题数)
    名 = ["加法", "减法", "乘法", "除法"][档 - 1]
    print(f"第 {档} 档 · {名} · {题数} 题（连续答对 {教学.掌握门槛} 题算掌握）")
    if 名 in 教学.已掌握():
        print(f"（{名} 你已经掌握了。想再练一遍也好，练熟比练新更值钱；"
              f"不想练就 `幼雅 练习` 会自动换到第 {教学.下一档()} 档。）")
    for i, (题面, _) in enumerate(题们, 1):
        print(f"  {i}. {题面} = ")
    print("\n写完交卷：幼雅 练习 答 12 7 30 …（按题的顺序写答案）")
    if "--答案" in 参数:
        # 答案放最后一行：脚本 `| tail -1` 就能取到，家长也不必先看答案
        print("答案：" + "、".join(str(真) for _, 真 in 题们))
    # 重新读一遍再写：写盘只该改这三项，别拿开头那份快照把别人刚写进去的盖掉
    最新 = 教学.读记录()
    最新["上次题"] = [list(t) for t in 题们]
    最新["已交卷"] = False
    最新["上次知识点"] = 名
    教学.写记录(最新)
    return 0


def _宽(字) -> int:
    """一个汉字占两格：这样中文库名才能对齐成一条竖线。"""
    return sum(2 if ord(c) > 127 else 1 for c in 字)


def _补(字, 格) -> str:
    return 字 + " " * max(0, 格 - _宽(字))


def 命令查库(参数):
    """孩子说一句话，告诉他该用哪个库、怎么写第一行。"""
    from . import 教学
    话 = " ".join(参数 or []).strip()
    if not 话:
        print("生态库（56 个，按用处分组）：")
        for 组, 项 in 教学.库表():
            print(f"\n【{组}】")
            格 = max(_宽(名) for 名, _ in 项)
            for 名, 说明 in 项:
                print(f"  {_补(名, 格)}  {说明}")
            print(f"  → 这组先玩：{项[0][0]}")
        print("\n想知道某个怎么说：幼雅 查库 我想做乘法口诀表")
        print("（句子里带上库名也行，比如 `幼雅 查库 九九表`）")
        return 0
    建 = 教学.建议(话)
    if not 建["库"]:
        print(建["说"])
        print("下一步：" + 建["下一步"])
        print("\n（不带参数跑 `幼雅 查库`，能看全部 56 个库的分组）")
        return 0
    print(f"用这个库：{建['库']}")
    print("它能做什么：" + 建["说"])
    多 = [名 for 名 in 教学.候选(话) if 名 != 建["库"]]
    if 多:
        print("这句里还提到：" + "、".join(多) + "（想用那个就直接把库名说出来）")
    print("\n先跑这个最小样例：")
    for 行 in 建["码"].splitlines():
        print("  " + 行)
    print("\n下一步：" + 建["下一步"])
    return 0


def 主(参数):
    _开行缓冲(sys.stdout)
    _开行缓冲(sys.stderr)
    if not 参数:
        return _开头引导()
    命令 = 别名.get(参数[0])
    if 命令 is None:
        路径 = 参数[0]
        if os.path.exists(路径):
            return 命令运行(路径, 参数[1:])
        sys.stderr.write(f"不认识这个命令：{参数[0]}\n\n{帮助}")
        return 2

    if 命令 == "帮助":
        return 命令帮助(参数[1:])
    if 命令 == "版本":
        import platform
        import sys as _sys
        print(f"{语言名} {版本}")
        print(f"Python {platform.python_version()} · {platform.system()} "
              f"{platform.machine()} · 解释器 {_sys.executable}")
        print("报障时把这两行一起贴上，能省不少来回。")
        return 0
    if 命令 == "交互":
        return 命令交互()
    if 命令 == "环境":
        from .环境 import 命令环境
        return 命令环境(参数[1:])
    if 命令 == "包":
        from .包管理 import 命令包
        return 命令包(参数[1:])
    if 命令 == "例程":
        return 命令例程(参数[1] if len(参数) > 1 else None, 参数[2:])
    if 命令 == "练习":
        return 命令练习(参数[1:])
    if 命令 == "查库":
        return 命令查库(参数[1:])
    if 命令 == "新建":
        return 命令新建(参数[1] if len(参数) > 1 else "")

    余 = 参数[1:]
    if not 余:
        sys.stderr.write(f"缺参数：幼雅 {命令} {用法表.get(命令, '<文件' + 后缀 + '>')}\n")
        return 2

    if 命令 in ("检查", "格式化"):
        文件们 = []
        for a in 余:
            if a.startswith("-"):
                continue
            if not os.path.exists(a):
                sys.stderr.write(f"找不到：{a}\n")
                _相近文件提示(a)
                return 2
            文件们.append(a)
        if not 文件们:
            sys.stderr.write(f"缺参数：幼雅 {命令} {用法表[命令]}\n")
            return 2
        if len(文件们) == 1 and os.path.isfile(文件们[0]):
            if 命令 == "检查":
                return 命令检查(文件们[0], 输出json=("--json" in 余))
            return 命令格式化(文件们[0], 写回=("--写回" in 余 or "-w" in 余))
        return 命令批量(命令, 文件们, 余)

    路径 = 余[0]
    if not os.path.exists(路径):
        sys.stderr.write(f"找不到文件：{路径}\n")
        _相近文件提示(路径)
        return 2
    if os.path.isdir(路径):
        入口 = _找入口(路径)
        if 入口 is None:
            候选 = _目录里的幼雅文件(路径)
            if not 候选:
                sys.stderr.write(f"{路径} 是个目录，里面没有 {后缀} 文件\n")
                return 2
            sys.stderr.write(f"{路径} 是个目录，里面有 {len(候选)} 个文件，我不替你猜：\n")
            for c in 候选[:12]:
                sys.stderr.write("  " + c + "\n")
            sys.stderr.write(f"\n挑一个写上：幼雅 {命令} {候选[0]}\n"
                             f"想让它自己认，就把入口命名成 main{后缀}\n")
            return 2
        sys.stderr.write(f"（用目录入口：{入口}）\n")
        路径 = 入口
        余 = [路径] + 余[1:]
    if 命令 == "悬停":
        if len(余) < 3:
            sys.stderr.write("用法：zwyy 悬停 <文件> <行> <列> [--json]\n")
            return 2
        try:
            行 = int(余[1])
            列 = int(余[2])
        except ValueError:
            sys.stderr.write("行和列都要是整数（从 1 开始）\n")
            return 2
        return 命令悬停(路径, 行, 列, 输出json=("--json" in 余[3:]))
    if 命令 == "助写":
        return 命令助写(路径)
    if 命令 == "例程":
        return 命令例程(路径, 余[1:])
    if 命令 == "增量":
        return 命令增量(路径, 余[1:])
    if 命令 == "运行":
        return 命令运行(路径, 余[1:])
    if 命令 == "预览":
        return 命令预览(路径, 余[1:])
    if 命令 == "检查":
        return 命令检查(路径, 输出json=("--json" in 余[1:]))
    if 命令 == "构建":
        return 命令构建(路径, 余[1:])
    if 命令 == "格式化":
        return 命令格式化(路径)
    if 命令 == "调试":
        return 命令调试(路径, 余[1:])
    if 命令 == "打包":
        from .打包 import 命令打包
        return 命令打包(路径, 余[1:])
    return 2


def 是断管(e) -> bool:
    """下游提前关管道在各平台长得不一样：POSIX 是 EPIPE(32)，Windows 是 EINVAL(22)
    或 winerror 109/232。都得当「没人要了」处理，不然一屏 traceback。"""
    if isinstance(e, BrokenPipeError):
        return True
    return getattr(e, "errno", None) in (22, 32) or getattr(e, "winerror", None) in (109, 232)


def 收管道(码=0):
    """下游先关了管道（`| head`、`| more`）：把 stdout 换成黑洞再退出。

    只 dup2 不够——解释器退出时还会 flush 那个已经坏掉的包装器，
    Windows 上就变成 `OSError: [Errno 22] Invalid argument`。所以换一个新对象。
    """
    import os as _os
    import sys as _sys
    try:
        _sys.stdout.flush()
    except Exception:
        pass
    try:
        _os.dup2(_os.open(_os.devnull, _os.O_WRONLY), _sys.stdout.fileno())
    except OSError:
        pass
    try:
        _sys.stdout = open(_os.devnull, "w", encoding="utf-8")
    except OSError:
        pass
    return 码


def 命令行():
    """`pip install -e .` 之后控制台入口（`幼雅 …` / `youya …`）用这个。

    0.12.44 加：以前只有 `幼雅.py` 启动脚本和 .bat/.cmd，pip 装完没有命令，
    工具链（CI、编辑器、别的程序）想调幼雅得自己拼路径。
    """
    import sys as _sys
    try:
        _sys.exit(主(_sys.argv[1:]))
    except OSError as e:
        if not 是断管(e):
            raise
        # `幼雅 查库 | head`：管道被下游提前关掉，安静收场（细节在 收管道）
        _sys.exit(收管道(0))
    except KeyboardInterrupt:
        _sys.stderr.write("\n已停下（Ctrl-C）。\n")
        _sys.exit(130)
