# -*- coding: utf-8 -*-
"""包管理与命名空间回归（0.12.23）。

三条底线只要破一条就算失败：
  1. 没有 `幼雅包.zwyy` 的项目，行为和以前一模一样；
  2. 老布局 `依赖/名/名.zwyy` 照旧能导入；
  3. 带版本时按约束挑版本、按锁钉版本，冲突要给人话。

    python3 -X utf8 tests/包管理.py
"""
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

from zwyy.包管理 import (版本键, 满足, _解依赖, 读清单, 写清单, 新建,
                        添加, 列出, 读锁, 检查, 依赖目录)

通过 = 0
失败 = []


def 查(名字, 条件, 说明=""):
    global 通过
    if 条件:
        通过 += 1
    else:
        失败.append(f"{名字}：{说明}")


def 跑(目录, 文件):
    r = subprocess.run([sys.executable, "-X", "utf8", "-m", "zwyy", "运行", 文件],
                       cwd=目录, capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": 根})
    return (r.returncode, r.stdout + r.stderr)


def 走命令(目录, 参数们):
    r = subprocess.run([sys.executable, "-X", "utf8", "-m", "zwyy", *参数们],
                       cwd=目录, capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": 根})
    return (r.returncode, r.stdout + r.stderr)


# ── 一、版本与约束（纯函数） ──────────────────────────────────────
查("版本键补零", 版本键("1.2") == (1, 2, 0))
查("版本键带 v", 版本键("v0.10.3") == (0, 10, 3))
查("版本键不乱序", sorted(["1.10.0", "1.2.0"], key=版本键) == ["1.2.0", "1.10.0"],
  "字面排序会把 1.10 排到 1.2 前面")
查(">= <边界", 满足("1.5.0", [(">=", (1, 2, 0))]) and not 满足("1.1.9", [(">=", (1, 2, 0))]))
查("上界不含", 满足("1.9.9", [("<", (2, 0, 0))]) and not 满足("2.0.0", [("<", (2, 0, 0))]))
查("^ 锁主版本", 满足("1.9.0", [("^", (1, 2, 0))]) and not 满足("2.0.0", [("^", (1, 2, 0))]))
查("~ 锁次版本", 满足("1.2.9", [("~", (1, 2, 0))]) and not 满足("1.3.0", [("~", (1, 2, 0))]))
查("= 精确", 满足("1.2.0", [("=", (1, 2, 0))]) and not 满足("1.2.1", [("=", (1, 2, 0))]))
查("组合约束", 满足("1.4.0", [(">=", (1, 2, 0)), ("<", (2, 0, 0))])
  and not 满足("2.1.0", [(">=", (1, 2, 0)), ("<", (2, 0, 0))]))

解 = _解依赖("单位 >= 1.2 < 2")
查("依赖行解析名", 解["名"] == "单位")
查("依赖行解析两条约束", len(解["约束"]) == 2 and 解["约束"][0][0] == ">=")
查("裸版本号当精确", _解依赖("单位 1.2.0")["约束"] == [("=", (1, 2, 0))])
查("本地依赖", _解依赖("本地 ./我的库")["本地"] is True and _解依赖("本地 ./我的库")["路径"] == "./我的库")

# ── 二、清单读写 ──────────────────────────────────────────────────
临时根 = tempfile.mkdtemp(prefix="zy_pkgtest_")
try:
    目录 = os.path.join(临时根, "样例")
    写清单(目录, "样例", "2.3.1", "说明一句", "入口.zwyy",
           ["单位 >= 1.0", "本地 ./旁边"])
    清单 = 读清单(目录)
    查("清单名称", 清单["名称"] == "样例")
    查("清单版本", 清单["版本"] == "2.3.1")
    查("清单说明", 清单["说明"] == "说明一句")
    查("清单入口", 清单["入口"] == "入口.zwyy")
    查("清单依赖条数", len(清单["依赖"]) == 2)
    查("清单本地依赖被认出", 清单["依赖"][1]["本地"] is True)
    查("没有清单返回 None", 读清单(os.path.join(临时根, "空目录")) is None)

    # 老 json 清单照旧认
    老 = os.path.join(临时根, "老json")
    os.makedirs(老)
    with open(os.path.join(老, "包.json"), "w", encoding="utf-8") as f:
        f.write('{"名称": "老json", "版本": "0.9.0", "说明": "老格式", "入口": "老json.zwyy"}')
    查("老 json 清单仍能读", (读清单(老) or {}).get("版本") == "0.9.0")
finally:
    shutil.rmtree(临时根, ignore_errors=True)

# ── 三、端到端：新建 → 导入 → 检查 → 锁 ──────────────────────────
工地 = tempfile.mkdtemp(prefix="zy_pkg_e2e_")
try:
    rc, 出 = 走命令(工地, ["包", "新建", "单位", "1.2.0"])
    查("新建成功", rc == 0 and "✓" in 出, 出[-200:])
    包目录 = os.path.join(依赖目录(工地), "单位", "1.2.0")
    查("新建落在 依赖/名/版本/", os.path.isfile(os.path.join(包目录, "幼雅包.zwyy")))
    查("新建带入口", os.path.isfile(os.path.join(包目录, "单位.zwyy")))
    查("新建带帮助", os.path.isfile(os.path.join(包目录, "单位.帮助.zwyy")))
    查("重复新建不覆盖", 走命令(工地, ["包", "新建", "单位", "1.2.0"])[0] == 1)

    with open(os.path.join(工地, "幼雅包.zwyy"), "w", encoding="utf-8") as f:
        f.write('包 名 = "演示"\n包 版本 = "0.1.0"\n依赖 单位 >= 1.0 < 2\n')
    with open(os.path.join(工地, "主.zwyy"), "w", encoding="utf-8") as f:
        f.write('导入 单位\n显示 单位.打招呼（"世界"）\n')

    rc, 出 = 跑(工地, "主.zwyy")
    查("带版本包能被导入", rc == 0 and "世界" in 出, 出[-200:])

    rc, 出 = 走命令(工地, ["包", "检查"])
    查("检查通过", rc == 0 and "全部对得上" in 出, 出[-300:])
    查("检查写出锁", 读锁(工地).get("单位") == "1.2.0", str(读锁(工地)))

    # 再加一个低版本、把锁删掉：检查要挑最高的那个写回锁
    走命令(工地, ["包", "新建", "单位", "1.0.5"])
    os.remove(os.path.join(依赖目录(工地), "锁.zwyy"))
    走命令(工地, ["包", "检查"])
    查("多版本挑最高", 读锁(工地).get("单位") == "1.2.0", str(读锁(工地)))
    rc, 出 = 走命令(工地, ["包", "列表"])
    查("列表两个版本都露出来", "1.2.0" in 出 and "1.0.5" in 出, 出[-300:])

    # 锁钉到低版本：导入必须走 1.0.5
    with open(os.path.join(包目录.replace("1.2.0", "1.0.5"), "单位.zwyy"), "w",
              encoding="utf-8") as f:
        f.write('定义 打招呼（谁：文本）-> 文本：\n    返回 "低版本答话"\n\n导出 打招呼\n')
    with open(os.path.join(依赖目录(工地), "锁.zwyy"), "w", encoding="utf-8") as f:
        f.write("锁 单位 = 1.0.5\n")
    rc, 出 = 跑(工地, "主.zwyy")
    查("锁文件钉住版本", rc == 0 and "低版本答话" in 出, 出[-200:])

    # 约束冲突要给人话
    with open(os.path.join(工地, "幼雅包.zwyy"), "w", encoding="utf-8") as f:
        f.write('包 名 = "演示"\n依赖 单位 >= 9.0\n')
    rc, 出 = 走命令(工地, ["包", "检查"])
    查("版本冲突报错", rc == 1 and "版本对不上" in 出, 出[-300:])

    # 缺包要给人话
    with open(os.path.join(工地, "幼雅包.zwyy"), "w", encoding="utf-8") as f:
        f.write('包 名 = "演示"\n依赖 根本没装过 >= 1.0\n')
    rc, 出 = 走命令(工地, ["包", "检查"])
    查("缺包报错", rc == 1 and "缺包" in 出, 出[-300:])

    # 入口文件被删：检查要抓到
    with open(os.path.join(工地, "幼雅包.zwyy"), "w", encoding="utf-8") as f:
        f.write('包 名 = "演示"\n')
    os.remove(os.path.join(包目录, "单位.zwyy"))
    rc, 出 = 走命令(工地, ["包", "检查"])
    查("入口缺文件被抓到", rc == 1 and "入口文件不在" in 出, 出[-300:])

    # 本地依赖目录不存在
    shutil.rmtree(包目录)
    with open(os.path.join(工地, "幼雅包.zwyy"), "w", encoding="utf-8") as f:
        f.write('包 名 = "演示"\n依赖 本地 ./没有这个目录\n')
    rc, 出 = 走命令(工地, ["包", "检查"])
    查("本地依赖缺目录被抓到", rc == 1 and "不存在" in 出, 出[-300:])
finally:
    shutil.rmtree(工地, ignore_errors=True)

# ── 四、老布局与零改动兼容 ───────────────────────────────────────
老工 = tempfile.mkdtemp(prefix="zy_pkg_old_")
try:
    os.makedirs(os.path.join(老工, "依赖", "老包"))
    with open(os.path.join(老工, "依赖", "老包", "老包.zwyy"), "w", encoding="utf-8") as f:
        f.write('定义 说（）-> 文本：\n    返回 "老布局在跑"\n\n导出 说\n')
    with open(os.path.join(老工, "主.zwyy"), "w", encoding="utf-8") as f:
        f.write("导入 老包\n显示 老包.说（）\n")
    rc, 出 = 跑(老工, "主.zwyy")
    查("老布局照旧能导入", rc == 0 and "老布局在跑" in 出, 出[-200:])
    rc, 出 = 走命令(老工, ["包", "检查"])
    查("老项目没清单也能检查", rc == 0, 出[-300:])
    查("老布局在列表里标出来", "老布局" in 走命令(老工, ["包", "列表"])[1])

    # 完全没依赖目录的普通项目：一行都不用改
    with open(os.path.join(老工, "独.zwyy"), "w", encoding="utf-8") as f:
        f.write("显示 1 + 1\n")
    查("无清单项目行为不变", 跑(老工, "独.zwyy")[0] == 0)
finally:
    shutil.rmtree(老工, ignore_errors=True)

# ── 五、命名空间：跨文件别名放开，同文件内仍查重 ─────────────────
别工 = tempfile.mkdtemp(prefix="zy_pkg_alias_")
try:
    os.makedirs(os.path.join(别工, "依赖", "工具"))
    with open(os.path.join(别工, "依赖", "工具", "工具.zwyy"), "w", encoding="utf-8") as f:
        f.write('定义 做（）-> 文本：\n    返回 "做了"\n\n导出 做\n')
    os.makedirs(os.path.join(别工, "库"))
    for 别名, 函数 in (("甲", "一"), ("乙", "二")):
        with open(os.path.join(别工, "库", 函数 + ".zwyy"), "w", encoding="utf-8") as f:
            f.write(f'导入 工具 作为 {别名}\n'
                    f'定义 {函数}走（）-> 文本：\n    返回 {别名}.做（）\n\n'
                    f'导出 {函数}走\n')
    with open(os.path.join(别工, "主.zwyy"), "w", encoding="utf-8") as f:
        f.write("导入 库.一\n导入 库.二\n显示 一.一走（）\n显示 二.二走（）\n")
    rc, 出 = 跑(别工, "主.zwyy")
    查("跨文件各起别名能跑", rc == 0 and 出.count("做了") == 2, 出[-300:])

    with open(os.path.join(别工, "撞.zwyy"), "w", encoding="utf-8") as f:
        f.write("导入 工具 作为 甲\n导入 库.一 作为 甲\n显示 1\n")
    rc, 出 = 跑(别工, "撞.zwyy")
    查("同文件别名冲突仍报错", rc != 0 and "别名" in 出, 出[-300:])
finally:
    shutil.rmtree(别工, ignore_errors=True)

# ── 六、zip 添加 ─────────────────────────────────────────────────
压工 = tempfile.mkdtemp(prefix="zy_pkg_zip_")
try:
    做包 = os.path.join(压工, "_源", "压缩包")
    os.makedirs(做包)
    with open(os.path.join(做包, "压缩包.zwyy"), "w", encoding="utf-8") as f:
        f.write('定义 嗨（）-> 文本：\n    返回 "从压缩包来"\n\n导出 嗨\n')
    写清单(做包, "压缩包", "3.1.4", "测试用", "压缩包.zwyy")
    zip路 = os.path.join(压工, "包.zip")
    with zipfile.ZipFile(zip路, "w") as z:
        for 项 in os.listdir(做包):
            z.write(os.path.join(做包, 项), os.path.join("压缩包", 项))
    rc, 出 = 走命令(压工, ["包", "添加", zip路])
    查("zip 添加成功", rc == 0 and os.path.isdir(
        os.path.join(依赖目录(压工), "压缩包", "3.1.4")), 出[-300:])
    with open(os.path.join(压工, "主.zwyy"), "w", encoding="utf-8") as f:
        f.write("导入 压缩包\n显示 压缩包.嗨（）\n")
    rc, 出 = 跑(压工, "主.zwyy")
    查("zip 装完能导入", rc == 0 and "从压缩包来" in 出, 出[-200:])
    查("重复添加会被挡住", 走命令(压工, ["包", "添加", zip路])[0] == 1)

    # 删版本
    rc, 出 = 走命令(压工, ["包", "删除", "压缩包", "3.1.4"])
    查("按版本删除", rc == 0 and not os.path.isdir(
        os.path.join(依赖目录(压工), "压缩包", "3.1.4")))
finally:
    shutil.rmtree(压工, ignore_errors=True)

print(f"包管理：通过 {通过} 个，失败 {len(失败)} 个")
for 项 in 失败:
    print("  ✗ " + 项)
sys.exit(0 if not 失败 else 1)
