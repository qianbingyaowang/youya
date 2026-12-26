# -*- coding: utf-8 -*-
"""生成 IDE 的关键词补全表 `IDE/补全表.json`。

每条：`[名字, 全拼, 首字母, 类别, 权重]`
- 名字：中文（带点的就是「模块.成员」）
- 全拼 / 首字母：用 pypinyin 算，只在生成时用，IDE 运行时不依赖 pypinyin
- 权重：越常用越大；IDE 里再用「你实际用了多少」往上加

改了关键字 / 帮助表之后重跑：

    python tools\\生成补全表.py
"""

import io
import json
import os
import sys

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

from pypinyin import lazy_pinyin  # noqa: E402

from zwyy import 帮助  # noqa: E402
from zwyy.词法 import 关键字集  # noqa: E402

# 类别 → 基础权重
权重表 = {
    "关键字": 300,
    "内置函数": 260,
    "类型": 240,
    "容器方法": 150,
}

# 一上手就最常用的那些，再往上抬一档（"从最常用到最不常用"）
高频 = {
    "显示": 160, "如果": 120, "循环": 120, "函数": 120, "返回": 110,
    "遍历": 110, "导入": 110, "变量": 100, "定义": 100, "类": 100,
    "再若": 90, "否则": 100, "常量": 90, "试错": 90, "跳出": 95,
    "继续": 90, "长度": 95, "区间": 90, "文本": 95, "整数": 95,
}


def 起(名):
    纯 = 名.replace(".", "")
    全 = "".join(lazy_pinyin(纯))
    首 = "".join(x[0] for x in lazy_pinyin(纯) if x)
    return 全.lower(), 首.lower()


def main():
    表 = {}
    # 1) 关键字（词法里的 关键字集）
    for 名 in sorted(关键字集):
        全, 首 = 起(名)
        表[名] = [名, 全, 首, "关键字", 权重表["关键字"] + 高频.get(名, 0), 全, 首, ""]

    # 2) 帮助表里的内置函数 / 类型 / 容器方法 / 标准库
    for 名, 条 in 帮助.全部().items():
        if 名 in 表:
            continue
        类别 = 条.get("类别", "") or "其他"
        if 类别.startswith("标准库"):
            基 = 190 if "." not in 名 else 120
        else:
            基 = 权重表.get(类别, 80)
        全, 首 = 起(名)
        if '.' in 名:
            分全, 分首 = 起(名.split('.', 1)[1])
        else:
            分全, 分首 = 全, 首
        句 = (条.get("一句") or "").replace("\n", " ").strip()
        表[名] = [名, 全, 首, 类别, 基 + 高频.get(名, 0), 分全, 分首, 句]

    # 3) 自己装的库（0.12.24）：只在打了 `单位.` 之后才出现，平时不占地方
    try:
        from zwyy.帮助_库 import 库 as 库表
    except Exception:
        库表 = {}
    for 库名, 条 in 库表.items():
        if 库名 in 表:
            continue
        全, 首 = 起(库名)
        表[库名] = [库名, 全, 首, "库", 100, 全, 首, (条.get("一句") or "").strip()]
        for 成员, (签名, 一句) in 条["成员"].items():
            全名 = 库名 + "." + 成员
            if 全名 in 表:
                continue
            分全, 分首 = 起(成员)
            表[全名] = [全名, 全 + 分全, 首 + 分首, "库", 90, 分全, 分首,
                        (一句 or "").strip()]

    行们 = sorted(表.values(), key=lambda r: (-r[4], len(r[0]), r[0]))
    出 = os.path.join(根, "IDE", "补全表.json")
    io.open(出, "w", encoding="utf-8").write(
        json.dumps(行们, ensure_ascii=False, separators=(",", ":")))
    print("写好", 出, "共", len(行们), "条", os.path.getsize(出), "字节")


if __name__ == "__main__":
    main()
