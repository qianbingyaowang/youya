# -*- coding: utf-8 -*-
"""0.12.6 回归：`特殊声明 幼儿` 只改「怎么说」，不改「算什么」。

真起子进程跑 cli，检查四件事：
  1. 幼儿文件出了类型错，只讲一个错，还告诉孩子「后面还有几个」；
  2. 普通文件（没写声明）仍然是硬话，不许被带着变软；
  3. 幼儿文件语法错，结尾有那句「改完再运行一次」；
  4. 幼儿文件写对了，输出一模一样、退出码 0。
"""
import os
import subprocess
import sys
import tempfile

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

对 = 0
错 = 0


def 检查(名, 条件, 补充=""):
    global 对, 错
    if 条件:
        对 += 1
        print("✓ " + 名)
    else:
        错 += 1
        print("✗ " + 名 + ("\n  " + 补充 if 补充 else ""))


def 跑(路径):
    r = subprocess.run([sys.executable, "-X", "utf8", "-m", "zwyy", "运行", 路径],
                       cwd=根, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return r.returncode, r.stdout, r.stderr


临时 = tempfile.mkdtemp(prefix="ydkj_")
样本 = {
    "两处错.zwyy": (
        '特殊声明 幼儿\n'
        '名 = "小明"\n'
        '年龄 = 名 + 1\n'
        '身高 = 名 + 2\n'),
    "好好跑.zwyy": (
        '特殊声明 幼儿\n'
        '显示 "我学会了"\n'
        '数 = 1\n'
        '循环 数 < 3：\n'
        '    显示 数\n'
        '    数 = 数 + 1\n'),
    "普通错.zwyy": '名 = "小明"\n年龄 = 名 + 1\n',
    "语法错.zwyy": '特殊声明 幼儿\n显示 "开始"\n如果 3 > 2\n    显示 "对"\n',
}
路径表 = {}
for 名, 内容 in 样本.items():
    路径表[名] = os.path.join(临时, 名)
    with open(路径表[名], "w", encoding="utf-8") as f:
        f.write(内容)

码, 出, 错流 = 跑(路径表["两处错.zwyy"])
检查("幼儿·类型错：只讲一个",
     "先讲一个就好" in 错流, 错流[:300])
检查("幼儿·类型错：告诉还有几个",
     "另外还有 1 处" in 错流, 错流[:300])
检查("幼儿·类型错：不再甩「N 个问题」总表",
     "个问题，没有执行" not in 错流, 错流[:300])
检查("幼儿·类型错：退出码 1", 码 == 1, str(码))

码, 出, 错流 = 跑(路径表["普通错.zwyy"])
检查("普通文件仍是硬话", "类型错误" in 错流 and "别急" not in 错流, 错流[:300])

码, 出, 错流 = 跑(路径表["语法错.zwyy"])
检查("幼儿·语法错：有安慰收尾",
     "改完再运行一次" in 错流 and "别急" in 错流, 错流[:300])

码, 出, 错流 = 跑(路径表["好好跑.zwyy"])
检查("幼儿·写对了照常跑", 码 == 0 and 出.strip().splitlines() == ["我学会了", "1", "2"],
     repr(出) + " / " + 错流[:200])

print("\n幼儿口径：%d 过 / %d 挂" % (对, 错))
sys.exit(0 if 错 == 0 else 1)
