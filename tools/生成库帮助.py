# -*- coding: utf-8 -*-
"""把库里的签名 + `<库名>.帮助.zwyy` 里的人话，编译成 `zwyy/帮助_库.py`。

为什么要两步：签名要自动抓（库改一次签名，帮助不能跟着写错），
人话要人写（自动猜出来的说明比没有更糟）。

    python3 -X utf8 tools/生成库帮助.py            只生成 zwyy/帮助_库.py
    python3 -X utf8 tools/生成库帮助.py --骨架     给每个库补一份 <库>.帮助.zwyy 骨架
    python3 -X utf8 tools/生成库帮助.py --查       只报告覆盖率，不写文件
"""
import os
import re
import sys

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

from zwyy.语法 import 解析

库目录 = os.path.join(根, "库", "辅助工程师开发专用文件夹")
助手文件 = os.path.join(根, "zwyy", "帮助_库.py")
跳过前缀 = ("自检", "自测", "例_")   # 体检脚本与教学示例，不是给人 import 的库
说明行 = re.compile(r"^\s*帮助\s+(\S+)\s*=\s*(.+?)\s*$")


def 库名单():
    if not os.path.isdir(库目录):
        return []
    return sorted(f for f in os.listdir(库目录)
                  if f.endswith(".zwyy") and not f.startswith(跳过前缀)
                  and not f.endswith(".帮助.zwyy"))


def 库头(行们):
    """文件开头连续的 `#` 行 → (一句, [更多])。"""
    头 = []
    for 行 in 行们:
        if 行.strip().startswith("#"):
            头.append(行.strip().lstrip("#").strip())
        elif 头:
            break
    if not 头:
        return "", []
    头 = [x for x in 头 if x]
    if not 头:
        return "", []
    一句 = 头[0]
    # 第一行常常是 `单位.zwyy  长度 质量 …`，把文件名摘掉
    m = re.match(r"^(\S+?\.zwyy)\s+(.+)$", 一句)
    if m:
        一句 = m.group(2)
    return 一句, 头[1:]


def 签名(s):
    种 = getattr(s, "种类", None)
    名 = getattr(s, "名", "")
    if 种 == "定义":
        参 = []
        for p in (getattr(s, "参数", None) or []):
            if isinstance(p, dict):
                型 = p.get("类型") or ""
                参.append(f"{p.get('名', '')}：{型}" if 型 else str(p.get("名", "")))
            else:
                参.append(str(p))
        回 = getattr(s, "返回类型", None)
        回 = f" -> {回}" if 回 else ""
        return f"{名}（{'，'.join(参)}）{回}"
    if 种 == "类":
        return f"类 {名}"
    if 种 == "枚举":
        return f"枚举 {名}"
    if 种 == "结构":
        return f"结构 {名}"
    if 种 in ("常量", "常量定义"):
        return f"常量 {名}"
    return 名


def 扫一个库(文件):
    路 = os.path.join(库目录, 文件)
    with open(路, encoding="utf-8") as f:
        src = f.read()
    行们 = src.splitlines()
    一句, 更多 = 库头(行们)
    try:
        树, _ = 解析(src, 路)
    except Exception as e:                      # 库自己语法错，别让整个生成挂掉
        print(f"  ! {文件} 解析失败：{str(e)[:70]}")
        return None
    白 = None
    for s in 树.语句:
        if getattr(s, "种类", None) == "导出":
            白 = set(getattr(s, "名字", []) or [])
    成员 = {}
    for s in 树.语句:
        种 = getattr(s, "种类", None)
        名 = getattr(s, "名", None)
        if 种 not in ("定义", "类", "枚举", "结构", "常量", "常量定义") or not 名:
            continue
        if 白 is not None and 名 not in 白:
            continue
        成员[名] = 签名(s)
    return {"文件": 文件, "库名": os.path.splitext(文件)[0], "一句": 一句,
            "更多": 更多, "成员": 成员}


def 读说明(库名):
    """`<库>.帮助.zwyy` → (库一句, 库更多, {成员: 一句})；没有就空。"""
    路 = os.path.join(库目录, 库名 + ".帮助.zwyy")
    if not os.path.isfile(路):
        return "", [], {}
    with open(路, encoding="utf-8") as f:
        行们 = f.read().splitlines()
    成员 = {}
    一句 = ""
    更多 = []
    for 行 in 行们:
        # `#>` 开头的才是「额外说明」，普通 `#` 是文件头注释（模板自己生成的），不给人看
        if 行.strip().startswith("#>") and not 成员:
            更多.append(行.strip()[2:].strip())
            continue
        m = 说明行.match(行)
        if not m:
            continue
        名, 值 = m.group(1), m.group(2).strip()
        if len(值) >= 2 and 值[0] == 值[-1] and 值[0] in "\"'“”":
            值 = 值[1:-1]
        if 名 == "库":
            一句 = 值
        else:
            成员[名] = 值
    更多 = [x for x in 更多 if x]
    return 一句, 更多, 成员


def 骨架(库):
    路 = os.path.join(库目录, 库["库名"] + ".帮助.zwyy")
    if os.path.isfile(路):
        return False
    行们 = [f"# {库['库名']} · 帮助（纯数据文件，不参与编译）",
            "# 一行一个：帮助 名字 = \"一句话说明\"",
            "# `帮助 " + 库["库名"] + "` 看库、`帮助 " + 库["库名"] + ".名字` 看单个；",
            "# 空着的会进 `tools/检查库帮助.py` 的缺口清单。",
            "#>` 开头的行会当成「额外说明」显示在 `帮助 库名` 里，写用法示例最合适；",
            ""]
    for 名, 签 in 库["成员"].items():
        行们.append(f"# {签}")
        行们.append(f'帮助 {名} = ""')
    with open(路, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(行们) + "\n")
    return True


def 主(参数):
    要骨架 = "--骨架" in 参数
    只查 = "--查" in 参数
    库们 = []
    for 文件 in 库名单():
        库 = 扫一个库(文件)
        if 库:
            库们.append(库)
    if 要骨架:
        做 = sum(1 for 库 in 库们 if 骨架(库))
        print(f"补了 {做} 份骨架（已有说明文件的没动）")

    总成员 = 总写 = 0
    缺 = []
    数据 = []
    for 库 in 库们:
        一句, 更多, 说明 = 读说明(库["库名"])
        条 = {}
        for 名, 签 in 库["成员"].items():
            句 = 说明.get(名, "")
            总成员 += 1
            if 句:
                总写 += 1
            else:
                缺.append(f"{库['库名']}.{名}")
            条[名] = (签, 句)
        数据.append((库["库名"], 库["一句"] or 一句, 更多, 条))

    覆盖率 = 100.0 * 总写 / max(总成员, 1)
    print(f"库 {len(数据)} 个，可查成员 {总成员} 个，写了说明 {总写} 个"
          f"（{覆盖率:.1f}%），缺 {len(缺)} 个")
    if 缺:
        按库 = {}
        for 全名 in 缺:
            按库.setdefault(全名.split(".")[0], []).append(全名.split(".", 1)[1])
        for 库名 in sorted(按库):
            print(f"  {库名}：{'、'.join(按库[库名])}")

    if 只查:
        return 0

    行们 = ['# -*- coding: utf-8 -*-',
            '"""库帮助（自动生成，不要手改）。',
            '',
            '生成：python3 -X utf8 tools/生成库帮助.py',
            '源头：库目录里每个 `<库名>.帮助.zwyy` 的一行行 `帮助 名字 = "一句话"`，',
            '再加上从库源码里现抓的签名。改了库或帮助，重跑生成器就对齐。',
            '"""',
            '',
            '库 = {']
    for 库名, 一句, 更多, 条 in 数据:
        行们.append(f'    {库名!r}: {{')
        行们.append(f'        "一句": {一句!r},')
        行们.append(f'        "更多": {更多!r},')
        行们.append('        "成员": {')
        for 名 in 条:
            签, 句 = 条[名]
            行们.append(f'            {名!r}: ({签!r}, {句!r}),')
        行们.append("        },")
        行们.append("    },")
    行们.append("}")
    行们.append("")
    with open(助手文件, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(行们))
    print(f"✓ 写出 {os.path.relpath(助手文件, 根)}（{os.path.getsize(助手文件)} 字节）")
    return 0


if __name__ == "__main__":
    sys.exit(主(sys.argv[1:]))
