# -*- coding: utf-8 -*-
"""库帮助回归（0.12.24）：`帮助 库` / `帮助 库.成员` 必须给出能用的东西。

四类硬要求：
  1. 装了库，`帮助 库名` 要列出这个库能用什么；
  2. `帮助 库名.成员` 要给签名 + 一句人话；
  3. 帮助里的签名必须和库源码一致（库改了没重生成，这里挂）；
  4. 内置帮助一条都不能少（库帮助不能盖掉 `帮助 显示` 这种）。

    python3 -X utf8 tests/库帮助.py
"""
import os
import subprocess
import sys

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

from zwyy import 帮助                      # noqa: E402
from zwyy.帮助_库 import 库 as 库表          # noqa: E402
import tools.生成库帮助 as 生成器            # noqa: E402

通过 = 0
失败 = []


def 查(名字, 条件, 说明=""):
    global 通过
    if 条件:
        通过 += 1
    else:
        失败.append(f"{名字}：{说明}")


def 跑源码(源码):
    import tempfile
    目录 = tempfile.mkdtemp(prefix="zy_libhelp_")
    路 = os.path.join(目录, "试.zwyy")
    with open(路, "w", encoding="utf-8") as f:
        f.write(源码)
    r = subprocess.run([sys.executable, "-X", "utf8", "-m", "zwyy", "运行", 路],
                       cwd=根, capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": 根})
    import shutil
    shutil.rmtree(目录, ignore_errors=True)
    return r.returncode, r.stdout + r.stderr


# ── 一、数据本身 ────────────────────────────────────────────────
查("库帮助不是空的", len(库表) >= 40, f"只有 {len(库表)} 个库")
空说明 = []
空签名 = []
for 库名, 条 in 库表.items():
    if not (条.get("一句") or "").strip():
        空说明.append(库名 + "（整库）")
    for 成员, (签, 句) in 条["成员"].items():
        if not 句.strip():
            空说明.append(f"{库名}.{成员}")
        if not 签.strip():
            空签名.append(f"{库名}.{成员}")
查("每条都有说明", not 空说明, "、".join(空说明[:6]) + f"（共 {len(空说明)}）")
查("每条都有签名", not 空签名, "、".join(空签名[:6]))

# 签名必须和源码同步
不同步 = []
总成员 = 0
for 文件 in 生成器.库名单():
    库 = 生成器.扫一个库(文件)
    if not 库:
        continue
    条 = 库表.get(库["库名"])
    if 条 is None:
        不同步.append(库["库名"] + "（整库缺）")
        continue
    for 名, 签 in 库["成员"].items():
        总成员 += 1
        若 = 条["成员"].get(名)
        if 若 is None:
            不同步.append(f"{库['库名']}.{名}（缺）")
        elif 若[0] != 签:
            不同步.append(f"{库['库名']}.{名}（签名变了没重生成）")
查("签名与库源码同步", not 不同步,
  f"{len(不同步)} 条不同步，第一条：{不同步[0] if 不同步 else ''}")

# ── 二、查得到 ──────────────────────────────────────────────────
条 = 帮助.找("单位")
查("帮助 单位", 条 is not None and "长度" in (条.get("提示") or ""),
  str(条)[:120] if 条 else "None")
条 = 帮助.找("单位.长度")
查("帮助 单位.长度", 条 is not None and "换算" in (条.get("一句") or ""),
  str(条)[:120] if 条 else "None")
查("成员帮助带返回类型", 条 is not None and "小数" in (条.get("返回") or ""),
  str(条)[:120] if 条 else "None")
查("成员帮助给出示例", 条 is not None and "单位.长度(" in (条.get("示例") or ""),
  str(条)[:120] if 条 else "None")
条 = 帮助.找("迭代.按(甲, 乙)")
查("带括号也能查", 条 is not None and "排序" in (条.get("一句") or ""),
  str(条)[:120] if 条 else "None")

# 内置不能被库盖掉
for 名 in ("显示", "时间.现在", "追加", "文件.追加文件"):
    条 = 帮助.找(名)
    查(f"内置 {名} 还在", 条 is not None and not (条.get("类别") or "").startswith("库"),
      str(条)[:100] if 条 else "None")

# ── 三、端到端 ──────────────────────────────────────────────────
rc, 出 = 跑源码('帮助 单位.长度\n')
查("运行期查库成员", rc == 0 and "长度换算" in 出, 出[-200:])
rc, 出 = 跑源码('帮助 矩阵.行列式\n')
查("运行期查另一个库", rc == 0 and "行列式" in 出, 出[-200:])
rc, 出 = 跑源码('帮助 单位\n')
查("运行期查整库", rc == 0 and "可读字节" in 出, 出[-200:])

# 真的装上包以后导入能跑（库帮助不能干扰导入）
import tempfile
import shutil
工地 = tempfile.mkdtemp(prefix="zy_libhelp_e2e_")
try:
    # 把库平铺到工地根目录（`导入 单位` 找的就是同目录的 单位.zwyy）
    for 文件 in os.listdir(os.path.join(根, "库", "辅助工程师开发专用文件夹")):
        if not 文件.endswith(".zwyy") or 文件.endswith(".帮助.zwyy"):
            continue
        shutil.copy2(os.path.join(根, "库", "辅助工程师开发专用文件夹", 文件),
                     os.path.join(工地, 文件))
    路 = os.path.join(工地, "主.zwyy")
    with open(路, "w", encoding="utf-8") as f:
        f.write('导入 单位\n显示 单位.长度(1.0, "公里", "米")\n')
    r = subprocess.run([sys.executable, "-X", "utf8", "-m", "zwyy", "运行", 路],
                       cwd=工地, capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": 根})
    查("帮助文件不干扰导入", r.returncode == 0 and "1000" in r.stdout,
      (r.stdout + r.stderr)[-200:])
finally:
    shutil.rmtree(工地, ignore_errors=True)

# ── 四、帮助文件本身是合法数据（不该被编译）────────────────────
坏 = []
for 文件 in 生成器.库名单():
    路 = os.path.join(生成器.库目录, os.path.splitext(文件)[0] + ".帮助.zwyy")
    if not os.path.isfile(路):
        坏.append(文件 + "（没帮助文件）")
        continue
    with open(路, encoding="utf-8") as f:
        for 行 in f:
            if 行.strip() and not 行.strip().startswith("#") and not 行.strip().startswith("帮助 "):
                坏.append(f"{文件}: {行.strip()[:40]}")
                break
查("帮助文件只有注释和 `帮助 名 = \"…\"`", not 坏,
  "；".join(坏[:5]) + (f"（共 {len(坏)}）" if len(坏) > 5 else ""))

print(f"库帮助：通过 {通过} 个，失败 {len(失败)} 个")
for 项 in 失败:
    print("  ✗ " + 项)
sys.exit(0 if not 失败 else 1)
