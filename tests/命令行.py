# -*- coding: utf-8 -*-
"""命令行行为回归（0.12.33）

跑的是「人真的会敲的那些命令」，看的是「有没有崩、有没有乱猜」。
语言语义的回归在 tests/跑测试.py；这里只管 CLI 这一层。

    python3 -X utf8 tests/命令行.py
"""

import os
import shutil
import subprocess
import sys
import tempfile

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
入口 = os.path.join(根, "幼雅.py")
后缀 = ".zwyy"

通过 = 0
失败 = []


def 跑(*参数, 目录=None):
    命 = [sys.executable, "-X", "utf8", 入口, *参数]
    r = subprocess.run(命, cwd=目录 or 根, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=180)
    return r.returncode, (r.stdout or ""), (r.stderr or "")


def 跑交互(输入, 目录=None):
    """往交互环境里灌几行，看它认不认。"""
    命 = [sys.executable, "-X", "utf8", 入口, "交互"]
    r = subprocess.run(命, cwd=目录 or 根, input=输入, capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=180)
    return r.returncode, (r.stdout or ""), (r.stderr or "")


def 查(名, 条件, 说明=""):
    global 通过
    if 条件:
        通过 += 1
        print(f"✓ {名}")
    else:
        失败.append(f"{名}：{说明}")
        print(f"✗ {名}  {说明}")


def main():
    临时 = tempfile.mkdtemp(prefix="zwyy_cli_")
    try:
        # ---------- 1. 不带参数不崩 ----------
        for 命令 in ("运行", "检查", "格式化", "构建", "调试", "助写", "增量", "打包", "悬停"):
            码, 出, 错 = 跑(命令)
            查(f"{命令}·不带参数不崩",
               码 == 2 and "Traceback" not in 错 and "缺参数" in (错 + 出),
               f"码={码} 错={错[:80]!r}")

        # ---------- 2. 目录不带入口 → 不猜，列候选 ----------
        目录 = os.path.join(临时, "多文件")
        os.makedirs(目录)
        for 名 in ("甲" + 后缀, "乙" + 后缀):
            open(os.path.join(目录, 名), "w", encoding="utf-8").write('显示 "x"\n')
        码, 出, 错 = 跑("运行", 目录)
        查("目录多个文件·不瞎猜",
           码 == 2 and "我不替你猜" in 错 and "甲" + 后缀 in 错,
           f"码={码} 错={错[:120]!r}")

        # ---------- 3. main.zwyy 自动认 ----------
        工程 = os.path.join(临时, "工程")
        os.makedirs(工程)
        open(os.path.join(工程, "main" + 后缀), "w", encoding="utf-8").write('显示 "入口对了"\n')
        码, 出, 错 = 跑("运行", 工程)
        查("目录·认 main.zwyy", 码 == 0 and "入口对了" in 出, f"码={码} 出={出[:80]!r} 错={错[:120]!r}")

        # ---------- 4. 多文件检查汇总 ----------
        码, 出, 错 = 跑("检查", 目录)
        查("检查目录·汇总",
           码 == 0 and "2 个通过" in 出 and "0 个有问题" in 出,
           f"码={码} 出={出[-120:]!r}")

        # ---------- 5. 检查出错退出码非 0 ----------
        坏 = os.path.join(临时, "坏")
        os.makedirs(坏)
        open(os.path.join(坏, "a" + 后缀), "w", encoding="utf-8").write('显示 "好"\n')
        open(os.path.join(坏, "b" + 后缀), "w", encoding="utf-8").write('甲：整数 = "文本"\n')
        码, 出, 错 = 跑("检查", 坏)
        查("检查目录·有错退出码 1", 码 == 1 and "1 个有问题" in 出, f"码={码} 出={出[-160:]!r}")

        # ---------- 6. 格式化 --写回 ----------
        待 = os.path.join(模板 := 临时, "排版" + 后缀)
        open(待, "w", encoding="utf-8").write('显示 "hi"   \n\n\n')
        码, 出, 错 = 跑("格式化", 待, "--写回")
        内容 = open(待, encoding="utf-8").read()
        查("格式化·写回真的改了文件", 码 == 0 and 内容 != '显示 "hi"   \n\n\n',
           f"码={码} 内容={内容!r}")

        # ---------- 7. 帮助 一条 ----------
        码, 出, 错 = 跑("帮助", "列表.追加")
        查("帮助·点号归一化能查到", 码 == 0 and "追加" in 出 and "用法" in 出,
           f"码={码} 出={出[:100]!r}")
        码, 出, 错 = 跑("帮助", "根本不存在的东西")
        查("帮助·查不到给候选或说清楚", 码 == 2 and "没有" in 错, f"码={码} 错={错[:100]!r}")

        # ---------- 8. 例程 不带参数列清单 ----------
        码, 出, 错 = 跑("例程")
        查("例程·不带参数列清单", 码 == 0 and "猜数字" in 出 and "照这个样子敲" in 出,
           f"码={码} 出={出[:100]!r}")

        # ---------- 9. 例程 一句话直接生成 ----------
        码, 出, 错 = 跑("例程", "猜数字", "--不存")
        查("例程·一句话生成", 码 == 0 and "猜数字" in 出 and "导入" in 出, f"码={码} 出={出[:80]!r} 错={错[:100]!r}")

        # ---------- 10. 新建工程 → 直接能跑 ----------
        新 = os.path.join(临时, "新工程")
        码, 出, 错 = 跑("新建", 新)
        查("新建·三个文件齐全",
           码 == 0 and all(os.path.exists(os.path.join(新, n))
                          for n in ("main" + 后缀, "README.md", ".gitignore")),
           f"码={码} 错={错[:120]!r}")
        码, 出, 错 = 跑("运行", 新)
        查("新建·建完就能跑", 码 == 0 and "你好" in 出, f"码={码} 出={出[:80]!r} 错={错[:120]!r}")
        码, 出, 错 = 跑("新建", 新)
        查("新建·不覆盖已有", 码 == 2 and "不覆盖" in 错, f"码={码} 错={错[:100]!r}")

        # ---------- 11. 文件敲错给相近名字 ----------
        码, 出, 错 = 跑("运行", os.path.join(工程, "mian" + 后缀))
        查("找不到文件·给相近名字", 码 == 2 and "main" + 后缀 in 错, f"码={码} 错={错[:140]!r}")

        # ---------- 12. 交互环境里也能敲命令 ----------
        码, 出, 错 = 跑交互("例程\n退出\n")
        查("交互·例程列清单", 码 == 0 and "猜数字" in 出 and "Traceback" not in 错,
           f"码={码} 出={出[-200:]!r} 错={错[:120]!r}")

        码, 出, 错 = 跑交互("例程 猜数字\n退出\n")
        查("交互·例程一句话", 码 == 0 and "导入" in 出 and "没存成" not in 错,
           f"码={码} 错={错[:160]!r}")

        交互新 = os.path.join(临时, "交互工程")
        码, 出, 错 = 跑交互(f"新建 {交互新}\n退出\n")
        查("交互·新建能落盘",
           码 == 0 and os.path.exists(os.path.join(交互新, "main" + 后缀)),
           f"码={码} 错={错[:160]!r}")

        码, 出, 错 = 跑交互(f"检查 {交互新}\n退出\n")
        查("交互·检查不落到代码里",
           码 == 0 and "通过" in 出 and "未定义的变量" not in 出,
           f"码={码} 出={出[-200:]!r}")

        码, 出, 错 = 跑交互("显示 1+1\n退出\n")
        查("交互·普通代码照旧跑", 码 == 0 and "2" in 出, f"码={码} 出={出[-120:]!r}")

        # ---------- 13. 记事本存成 ANSI（GBK）也不炸 ----------
        g = os.path.join(临时, "记事本存的" + 后缀)
        with open(g, "wb") as f:
            f.write('显示 "从记事本来"\n'.encode("gbk"))
        码, 出, 错 = 跑("运行", g)
        查("GBK 文件能跑", 码 == 0 and "从记事本来" in 出,
           f"码={码} 出={出[:80]!r} 错={错[:160]!r}")

        # ---------- 14. 版本 ----------
        码, 出, 错 = 跑("版本")
        查("版本·能打印", 码 == 0 and "幼雅" in 出, f"码={码} 出={出[:60]!r}")
    finally:
        shutil.rmtree(临时, ignore_errors=True)

    print()
    if 失败:
        for 段 in 失败:
            print("✗ " + 段)
        print(f"命令行：通过 {通过} 个，失败 {len(失败)} 个")
        return 1
    print(f"命令行：通过 {通过} 个，失败 0 个")
    return 0


if __name__ == "__main__":
    sys.exit(main())
