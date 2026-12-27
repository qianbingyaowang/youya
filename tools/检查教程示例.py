# -*- coding: utf-8 -*-
"""检查《幼雅完全教程》里的每一段代码。

规则（看代码块的 fence 标注）：

    ```zwyy            只检查：`幼雅 检查` 必须 0 问题
    ```zwyy 跑         检查 + 运行：`幼雅 运行` 退出码必须 0
    ```zwyy 错         必须失败：`幼雅 运行` 退出码必须非 0
    ```zwyy 构建       原生：`幼雅 构建 --运行` 退出码必须 0
    ```zwyy 多文件 跑   块里用 `# @文件: 名.zwyy` 切多个文件，跑最后一个（或 `# @入口:`）
    ```zwyy 片段       跳过（GUI / 网络 / 需要 API 钥匙 / 声音）

另有两个修饰词：

    不比对            跑了但不比对注释里的期望输出（输出随机器变，例如时区）

每块都在独立临时目录里跑，块里写文件的例子不会互相踩。

用法：
    python tools\\检查教程示例.py              # 全查
    python tools\\检查教程示例.py 跑            # 只跑 "跑" / "构建" 这类要执行块
    python tools\\检查教程示例.py -v            # 打印每块结果

基准数字（0.12.35 本机复跑）：

    总数 266 段 = 184 跑 + 26 错 + 6 多文件跑 + 3 多文件错
                  + 2 构建 + 7 纯检查 + 1 不比对 + 37 片段

    结果：229 过 · 0 挂 · 37 跳过（约 54 秒）

改了教程、数字变了，必须同时改三处，否则视为未收口：
    1) 本段注释的这组数字
    2) 《幼雅完全教程》开头「现在 229 段跑通、0 段失败、37 段跳过」那句
    3) 《文档/变更日志.md》当前版本条目里的同一组数字

注意：块里写了 `导入 音律` 这类生态库的，检查器会自动把
`库\辅助工程师开发专用文件夹\` 下的同名库（连同它自己导入的库）拷进沙箱，
所以音乐示例能真跑；但 `演奏` 写 wav 很慢（约 8 秒/秒音频），单个块超 300 秒判超时。
"""
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
教程 = os.path.join(根, "文档", "幼雅完全教程.md")
Python = sys.executable

围栏 = re.compile(r"^```zwyy([^\n]*)$")
结束 = re.compile(r"^```\s*$")


def 读块(路径):
    """返回 [(行号, 标注, 代码), …]。"""
    with io.open(路径, encoding="utf-8") as f:
        行们 = f.read().splitlines()

    块们 = []
    i = 0
    while i < len(行们):
        m = 围栏.match(行们[i])
        if not m:
            i += 1
            continue
        起 = i + 1
        标注 = m.group(1).strip()
        代码行 = []
        i += 1
        while i < len(行们) and not 结束.match(行们[i]):
            代码行.append(行们[i])
            i += 1
        if i >= len(行们):
            raise SystemExit("第 %d 行的代码块没有收尾 ```" % (起))
        块们.append((起 + 1, 标注, "\n".join(代码行) + "\n"))
        i += 1
    return 块们


def 抓期望输出(代码):
    """把代码里**独占一行**的注释当成期望输出。

    约定（全书统一）：行尾注释是解释，独占一行的 `# 内容` 是"这行代码跑出来就是它"。
    `# @文件:` / `# @入口:` 这类多文件标记不算。
    """
    们 = []
    for 行 in 代码.splitlines():
        剥 = 行.strip()
        if 剥.startswith("# @") or 剥.startswith("#@"):
            continue
        if 剥.startswith("# "):
            们.append(剥[2:].rstrip())
        elif 剥 == "#":
            们.append("")
    return 们


文件标 = re.compile(r"^#\s*@文件[:：]\s*(\S+)\s*$")
入口标 = re.compile(r"^#\s*@入口[:：]\s*(\S+)\s*$")

库目录 = os.path.join(根, "库", "辅助工程师开发专用文件夹")
导入标 = re.compile(r"^\s*导入\s+([^\s#，,；;]+)", re.M)


def 需拷库(代码):
    """块里 `导入` 了生态库，就把这些库（连同它们自己导入的）算出来。

    生态库都在 `库\辅助工程师开发专用文件夹`，`导入` 只找同目录，
    所以跑块之前要把它们拷进沙箱，不然「找不到模块 音律」。
    """
    要 = []
    待办 = [m.group(1).strip() for m in 导入标.finditer(代码)]
    while 待办:
        名 = 待办.pop().split(".")[-1]
        if 名 in 要:
            continue
        路 = os.path.join(库目录, 名 + ".zwyy")
        if not os.path.isfile(路):
            continue
        要.append(名)
        try:
            源 = io.open(路, encoding="utf-8").read()
        except OSError:
            continue
        待办.extend(m.group(1).strip() for m in 导入标.finditer(源))
    return 要


def 拆多文件(代码):
    """返回 ( {文件名: 内容}, 入口名或None, 去掉分隔行的全文 )。"""
    文件们 = {}
    顺序 = []
    当前 = None
    缓冲 = []
    入口 = None
    正文 = []
    for 行 in 代码.splitlines():
        mf = 文件标.match(行.strip())
        mi = 入口标.match(行.strip())
        if mi:
            入口 = mi.group(1)
            continue
        if mf:
            if 当前 is not None:
                文件们[当前] = "\n".join(缓冲) + "\n"
            elif 缓冲 and any(x.strip() for x in 缓冲):
                raise SystemExit("多文件块在第一个 `# @文件:` 之前有内容")
            当前 = mf.group(1)
            顺序.append(当前)
            缓冲 = []
            continue
        if 当前 is None:
            raise SystemExit("多文件块缺 `# @文件: 名.zwyy` 标记")
        缓冲.append(行)
        正文.append(行)
    if 当前 is not None:
        文件们[当前] = "\n".join(缓冲) + "\n"
    if not 文件们:
        raise SystemExit("多文件块里一个文件都没有")
    return 文件们, 入口 or 顺序[-1], "\n".join(正文) + "\n"


def 跑一条(命令, 目录):
    r = subprocess.run(命令, cwd=目录, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=300)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def 查一块(标注, 代码, 第几条, 详细=False):
    标注集 = set(标注.replace("，", " ").replace(",", " ").split())
    沙箱 = tempfile.mkdtemp(prefix="教程%03d_" % 第几条)
    try:
        for 名 in 需拷库(代码):
            shutil.copyfile(os.path.join(库目录, 名 + ".zwyy"),
                            os.path.join(沙箱, 名 + ".zwyy"))
        源码 = os.path.join(沙箱, "例.zwyy")
        io.open(源码, "w", encoding="utf-8", newline="\n").write(代码)
        基 = [Python, "-X", "utf8", os.path.join(根, "幼雅.py")]

        结果 = []
        if "片段" in 标注集:
            return None, []

        要多文件 = "多文件" in 标注集
        if 要多文件:
            文件们, 入口, 正文 = 拆多文件(代码)
            for 名, 内容 in 文件们.items():
                全 = os.path.join(沙箱, *名.replace("/", "\\").split("\\"))
                目录 = os.path.dirname(全)
                if 目录 and not os.path.isdir(目录):
                    os.makedirs(目录)
                io.open(全, "w", encoding="utf-8", newline="\n").write(内容)
            入口 = 入口.replace("/", "\\")
            源码 = os.path.join(沙箱, 入口)
            代码 = 正文
        else:
            源码 = os.path.join(沙箱, "例.zwyy")
            io.open(源码, "w", encoding="utf-8", newline="\n").write(代码)
            入口 = "例.zwyy"
        基 = [Python, "-X", "utf8", os.path.join(根, "幼雅.py")]

        if "错" in 标注集:
            码, 出 = 跑一条(基 + ["运行", 入口], 沙箱)
            if 码 == 0:
                return False, ["本该失败，却跑通了（检查器漏了这条错）"]
            return True, []

        if "构建" in 标注集 and not 要多文件:
            码, 出 = 跑一条(基 + ["构建", 入口, "--运行"], 沙箱)
            if 码 != 0:
                return False, 出.strip().splitlines()[-8:]
            return True, []

        码, 出 = 跑一条(基 + ["检查", 入口], 沙箱)
        if 码 != 0:
            return False, 出.strip().splitlines()[-8:]
        if "跑" in 标注集:
            码, 出2 = 跑一条(基 + ["运行", 入口], 沙箱)
            if 码 != 0:
                return False, 出2.strip().splitlines()[-10:]
            if "不比对" not in 标注集:
                期望 = 抓期望输出(代码)
                if 期望:
                    实际 = [行.rstrip() for 行 in 出2.splitlines()]
                    while 实际 and not 实际[-1].strip():
                        实际.pop()
                    if 实际 != 期望:
                        细 = ["输出对不上："]
                        细 += ["  期望 " + 行 for 行 in 期望[:12]]
                        细 += ["  实际 " + 行 for 行 in 实际[:12]]
                        return False, 细
        return True, []
    finally:
        shutil.rmtree(沙箱, ignore_errors=True)


def main():
    参数 = [a for a in sys.argv[1:] if not a.startswith("-")]
    详细 = "-v" in sys.argv or "--详细" in sys.argv
    只跑 = bool(参数) and 参数[0] == "跑"

    if not os.path.exists(教程):
        raise SystemExit("找不到教程：" + 教程)

    块们 = 读块(教程)
    过 = 挂 = 跳 = 0
    失败清单 = []

    for 序, (行号, 标注, 代码) in enumerate(块们, 1):
        标注集 = set(标注.replace("，", " ").replace(",", " ").split())
        if 只跑 and not ({"跑", "构建"} & 标注集):
            跳 += 1
            continue
        好, 细 = 查一块(标注, 代码, 序)
        if 好 is None:
            跳 += 1
            if 详细:
                print("· 第%4d行 跳过（%s）" % (行号, 标注 or "片段"))
            continue
        if 好:
            过 += 1
            if 详细:
                print("✓ 第%4d行 %s" % (行号, 标注 or "检查"))
        else:
            挂 += 1
            失败清单.append((行号, 标注, 细))
            print("✗ 第%4d行 【%s】" % (行号, 标注 or "检查"))
            for 行 in 细:
                print("    " + 行)

    print("")
    print("教程示例：%d 过 · %d 挂 · %d 跳过（共 %d 块）" % (过, 挂, 跳, len(块们)))
    if 挂:
        print("失败的块：")
        for 行号, 标注, _ in 失败清单:
            print("  第 %d 行 【%s】" % (行号, 标注 or "检查"))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
