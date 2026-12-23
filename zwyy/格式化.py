# -*- coding: utf-8 -*-
"""幼雅 格式化器（0.1 版：保守型）

0.1 只做「绝对安全」的规范化，绝不改变语义：
- CRLF → LF
- Tab → 4 个空格
- 去行尾空白
- 连续空行压到一个
- 文件末尾保证一个换行

完整的 AST 级重排（对齐冒号、统一引号）留给 v0.2。
"""


def 格式化源码(源码):
    行列表 = 源码.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    出 = []
    空行数 = 0
    for 行 in 行列表:
        行 = 行.replace("\t", "    ").rstrip()
        if not 行:
            空行数 += 1
            continue
        if 空行数 and 出:
            出.append("")
        空行数 = 0
        出.append(行)
    while 出 and not 出[-1]:
        出.pop()
    return "\n".join(出) + "\n"
