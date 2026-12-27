# -*- coding: utf-8 -*-
"""检查《幼雅语法速查》里的每一段代码。

速查和教程用的是同一套围栏约定（`tools/检查教程示例.py` 里写的那几条），
这里直接复用它读块 / 建沙箱 / 拷生态库 / 判定的逻辑，只换目标文件：

    ```zwyy            只检查（`幼雅 检查` 必须 0 问题）
    ```zwyy 跑         检查 + 运行
    ```zwyy 错         必须失败
    ```zwyy 片段       跳过（示意用法、要窗口 / 网络 / 钥匙的）

速查是"查手册"用的，所以默认只做**语法 + 类型检查**，不执行；
想连跑也验一遍就 `python tools/检查速查示例.py 跑`。

用法：
    python tools/检查速查示例.py
    python tools/检查速查示例.py 跑
    python tools/检查速查示例.py -v
"""
import io
import os
import sys

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

from tools.检查教程示例 import 读块, 查一块  # noqa: E402

速查 = os.path.join(根, "文档", "语法速查.md")


def main():
    参数 = [a for a in sys.argv[1:] if not a.startswith("-")]
    详细 = "-v" in sys.argv or "--详细" in sys.argv
    只跑 = bool(参数) and 参数[0] == "跑"

    if not os.path.exists(速查):
        raise SystemExit("找不到速查：" + 速查)

    块们 = 读块(速查)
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
            失败清单.append((行号, 标注))
            print("✗ 第%4d行 【%s】" % (行号, 标注 or "检查"))
            for 行 in 细:
                print("    " + 行)

    print("")
    print("速查示例：%d 过 · %d 挂 · %d 跳过（共 %d 块）" % (过, 挂, 跳, len(块们)))
    if 挂:
        print("失败的块：")
        for 行号, 标注 in 失败清单:
            print("  第 %d 行 【%s】" % (行号, 标注 or "检查"))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
