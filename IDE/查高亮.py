# -*- coding: utf-8 -*-
"""无头检查 IDE 高亮：把样例塞进编辑器，逐字符看挂上了哪些 tag"""
import importlib.util
import os
import tkinter as tk

_p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "幼雅IDE.pyw")
spec = importlib.util.spec_from_file_location("yide", _p)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

应用 = m.幼雅IDE()
应用.withdraw()
应用.update()

样例 = '''# 注释里的 导入幼雅 不该上桥色
显示 "字符串里的 导入幼雅 也不该上桥色"
room = 1
声明
py
导入幼雅 room
print(room)
end
声明
c
导入幼雅 room
导出幼雅 平方（数：整数）-> 整数
#include <stdio.h>
static int 平方(int x) { return x * x; }   // C 注释
end
显示 room
'''
应用.编辑.delete("1.0", "end")
应用.编辑.insert("1.0", 样例)
应用._高亮()
应用.update()

关注 = {1: [("# 注释里", "注释"), ("导入幼雅", "不该有桥")],
        2: [("导入幼雅", "不该有桥")],
        6: [("导入幼雅", "桥")],
        11: [("导入幼雅", "桥")],
        12: [("导出幼雅", "桥")],
        14: [("static", "c关键字"), ("// C 注释", "c注释")],
        15: [("end", "关键字")]}

for 行号, 项们 in 关注.items():
    行文本 = 应用.编辑.get(f"{行号}.0", f"{行号}.end")
    print(f"第 {行号} 行：{行文本}")
    for 片段, 期望 in 项们:
        起 = 行文本.find(片段)
        if 起 < 0:
            print(f"  · 找不到 {片段}")
            continue
        起列 = 起 + len(片段) // 2
        名们 = [n for n in 应用.编辑.tag_names(f"{行号}.{起列}") if n in
                ("注释", "文本", "关键字", "桥", "类型", "内置", "数字", "py关键字", "py注释", "py文本",
                 "c关键字", "c注释", "c文本", "c底")]
        print(f"  · {片段} 第{起列}列 → {名们}  （期望：{期望}）")

应用.destroy()
