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
  zwyy 运行   <文件{后缀}>     类型检查后解释执行（--不检查 跳过检查）
  zwyy 检查   <文件{后缀}>     语法 + 类型检查，不执行（--json 给编辑器用）
  zwyy 构建   <文件{后缀}>     编译成原生程序（C 后端 + gcc -O2，可用 --运行）
  zwyy 格式化 <文件{后缀}>     输出规范化的源码
  zwyy 悬停   <文件{后缀}> <行> <列>   光标处的类型与定义位置（--json 给编辑器用）
  zwyy 调试   <文件{后缀}>     带断点单步跑（n 步过 / s 步进 / c 继续 / b 行 / p 表达式）
  zwyy 打包   <文件{后缀}> --名称 记账本 --版本 1.0.0 --图标 图标.ico
  zwyy 包     新建|安装|列表|删除   项目的 依赖/ 目录管理
  zwyy 助写   <文件{后缀}>     涂鸦页 → 助写页（孩子的白话转成能跑的代码，--助写 强制）
  zwyy 例程   <需求{后缀}>     一整件小作品：猜数字 / 判奇偶 / 算钱 / 抽选 …
  zwyy 增量   <文件{后缀}> --看  边写边看：只算孩子刚改的那几行
  zwyy 交互                      进入交互式环境（REPL）
  zwyy 版本                      显示版本

简写：run / check / build / fmt / repl / version / debug / pack / pkg
      listen（助写） / recipe（例程） / watch（增量）
"""


def _读文件(路径):
    with open(路径, "r", encoding="utf-8-sig") as f:
        return f.read()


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


def _打印类型错误(错误列表, 上限=30):
    for e in 错误列表[:上限]:
        sys.stderr.write(e.渲染() + "\n\n")
    if len(错误列表) > 上限:
        sys.stderr.write(f"…… 还有 {len(错误列表) - 上限} 个错误没列出\n")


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
        sys.stderr.write(f"幼雅 构建不了 · {e}\n")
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


def 命令例程(路径, 参数=None):
    """整份需求 → 整份能跑的程序（猜数字、判奇偶、算钱、抽选…）。"""
    from .例程 import 生成
    from .助写 import 导出作品
    设置语言头(f"幼雅 {版本}")
    需求 = _读文件(路径)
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
    行们 = 源码.splitlines()
    if not 行们:
        return False
    头 = 行们[0].lstrip("\ufeff").strip()
    if not 头.startswith("特殊声明"):
        return False
    return any(头[4:].strip().startswith(x) for x in ("幼儿", "少年", "青年"))


def 命令运行(路径, 参数=None):
    from .运行时 import 跑源
    from .值 import 用户抛出
    设置语言头(f"幼雅 {版本}")
    源码 = _读文件(路径)
    参数 = [a for a in (参数 or []) if not a.startswith("--")]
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
    try:
        树, 提示 = 解析(源码, 路径)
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

    if not 不检查:
        错误 = _类型错误们(路径, 源码, 树)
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
                                    留汇编=("--汇编" in 参数))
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


def 命令格式化(路径):
    from .语法 import 解析
    from .格式化 import 格式化源码
    设置语言头(f"幼雅 {版本}")
    源码 = _读文件(路径)
    try:
        解析(源码, 路径)
    except 幼雅错误 as e:
        _报错(e)
        return 1
    sys.stdout.write(格式化源码(源码))
    return 0


def 命令交互():
    from .运行时 import 解释器
    from .语法 import 解析
    设置语言头(f"幼雅 {版本}")
    print(f"幼雅 {版本} 交互环境（输入 退出 结束）")
    I = 解释器("<交互>")
    缓冲 = []
    while True:
        try:
            提示符 = "＞＞＞ " if not 缓冲 else "…   "
            行 = input(提示符)
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not 缓冲 and 行.strip() in ("退出", "quit", "exit"):
            break
        if not 行.strip():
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
    "例程": "例程", "小作品": "例程", "recipe": "例程",
    "增量": "增量", "边写边看": "增量", "watch": "增量",
    "运行": "运行", "检查": "检查", "格式化": "格式化",
    "交互": "交互", "版本": "版本", "构建": "构建", "编译": "构建",
    "--version": "版本", "-v": "版本", "--版本": "版本",
    "－v": "版本", "-V": "版本",
    "help": "帮助", "--help": "帮助", "-h": "帮助", "帮助": "帮助",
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


def 主(参数):
    _开行缓冲(sys.stdout)
    _开行缓冲(sys.stderr)
    if not 参数:
        print(帮助)
        return 0
    命令 = 别名.get(参数[0])
    if 命令 is None:
        路径 = 参数[0]
        if os.path.exists(路径):
            return 命令运行(路径, 参数[1:])
        sys.stderr.write(f"不认识这个命令：{参数[0]}\n\n{帮助}")
        return 2

    if 命令 == "帮助":
        print(帮助)
        return 0
    if 命令 == "版本":
        print(f"{语言名} {版本}")
        return 0
    if 命令 == "交互":
        return 命令交互()
    if 命令 == "包":
        from .包管理 import 命令包
        return 命令包(参数[1:])

    余 = 参数[1:]
    if not 余:
        sys.stderr.write(f"缺文件名：zwyy {命令} <文件{suffix}>\n")
        return 2
    路径 = 余[0]
    if not os.path.exists(路径):
        sys.stderr.write(f"找不到文件：{路径}\n")
        return 2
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
