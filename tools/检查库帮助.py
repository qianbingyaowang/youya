# -*- coding: utf-8 -*-
"""查「库有、帮助没有」和「帮助有、库没有」——只报告，不阻断。

    python3 -X utf8 tools/检查库帮助.py
    python3 -X utf8 tools/检查库帮助.py --严    有缺口就退出码 1（发版前手动跑）
"""
import os
import sys

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

from zwyy.帮助_库 import 库 as 编译好的          # noqa: E402
import tools.生成库帮助 as 生成器                # noqa: E402


def 主(参数):
    严 = "--严" in 参数
    缺说明 = []
    缺条目 = []
    多余 = []
    签名变了 = []
    没帮助文件 = []
    总成员 = 0
    for 文件 in 生成器.库名单():
        库 = 生成器.扫一个库(文件)
        if not 库:
            continue
        库名 = 库["库名"]
        一句, 更多, 说明 = 生成器.读说明(库名)
        if not os.path.isfile(os.path.join(生成器.库目录, 库名 + ".帮助.zwyy")):
            没帮助文件.append(库名)
        编 = 编译好的.get(库名)
        if 编 is None:
            缺条目.append(库名 + "（整库没进 帮助_库.py）")
            continue
        for 名, 签 in 库["成员"].items():
            总成员 += 1
            若 = 编["成员"].get(名)
            if 若 is None:
                缺条目.append(f"{库名}.{名}")
                continue
            if 若[0] != 签:
                签名变了.append(f"{库名}.{名}：帮助里是 `{若[0]}`，源码是 `{签}`")
            if not 若[1].strip():
                缺说明.append(f"{库名}.{名}")
        for 名 in 编["成员"]:
            if 名 not in 库["成员"]:
                多余.append(f"{库名}.{名}（库里已经没有这个名了）")
        for 名 in 说明:
            if 名 not in 库["成员"] and 名 != "库":
                多余.append(f"{库名}.{名}（帮助文件里写了，但库里没定义）")

    print(f"库 {len(编译好的)} 个，成员 {总成员} 个，说明覆盖 "
          f"{总成员 - len(缺说明)}/{总成员}")
    问题 = 0
    for 标题, 项 in (("没帮助文件", 没帮助文件), ("帮助里缺条目", 缺条目),
                    ("说明是空的", 缺说明), ("签名和源码不一致（重跑生成器）", 签名变了),
                    ("帮助里多出来的名字", 多余)):
        if not 项:
            continue
        问题 += len(项)
        print(f"\n{标题}（{len(项)}）：")
        for x in 项[:40]:
            print("  · " + x)
        if len(项) > 40:
            print(f"  … 还有 {len(项) - 40} 条")

    if not 问题:
        print("\n库帮助齐了，和源码对得上。")
        return 0
    print("\n修法：改 `库/xxx.帮助.zwyy` 里的人话 → "
          "`python3 -X utf8 tools/生成库帮助.py` 重新编译。")
    return 1 if 严 else 0


if __name__ == "__main__":
    sys.exit(主(sys.argv[1:]))
