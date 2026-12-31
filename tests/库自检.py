# -*- coding: utf-8 -*-
"""自举地基库 全量自检（十组，双引擎）

把 `库/辅助工程师开发专用文件夹/自检*.zwyy` 全部跑一遍：

    自检.zwyy    第一组：字节 / 摘要 / 容器 / 路径 / 诊断 / 文件工具 / 进程参数
    自检2.zwyy   JSON / 序列化 / 模板 / CSV / URL / 配置 / 词法 / 解析 / 符号表 / 日志
    自检3.zwyy   压缩 / 文本差异 / HTTP / 定点小数 / 矩阵
    自检4.zwyy   加密 / 正则工具 / SQL / 定时 / 打桩
    自检5.zwyy   易请求 / 统计 / 缓存 / 表格 / 参数
    自检6.zwyy   迭代 / 结构 / 校验 / 编码补 / 韧性 / 图表 / 单位
    自检7.zwyy   迭代惰性 + 编码GBK（只解释器能跑：靠 `产出` 和 GBK 编码表）
    自检8.zwyy   36 个新增大件生态库（纯幼雅，解释器与原生都跑）
    自检9.zwyy   16 个偏僻实用小库（日历/时区/身份证/卡号/车牌/颜色/版本/IP地址/摩斯/繁简/区间/进度/音律/字画/计划/隐写）
    自检10.zwyy  乐理进阶 + 88 键钢琴 + 28 种乐器（音律 新增 18 个成员 / 琴键 / 乐器）

两路都跑：
- 解释器：十组全跑（每组都要「失败 0」）
- 原生：只跑能在 C 后端编出来的三组（自检、自检2、自检6）。
  `网络` / `数据库` 两组（自检3、自检5 里的 HTTP 与易请求，自检4 的 SQL）
  按设计只能解释器跑，原生那一路跳过并在汇总里写明原因 —— 这不是失败。

用法：
    python3 -X utf8 tests/库自检.py
    python3 -X utf8 tests/库自检.py --离线     # 连解释器也跳过联网/数据库两组
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
库目录 = os.path.join(根, "库", "辅助工程师开发专用文件夹")

# (文件名, 组名, 能不能构建原生, 原生跳过原因, 要不要联网)
# 最后一个字段只给 `--离线` 用：离线是「这台机器上不了网」，不是「这台机器编不出原生」，
# 两件事分开记 —— 否则第七组（惰性 / GBK，纯本地）会被误跳过。
组 = [
    ("自检.zwyy", "第一组 地基", True, "", False),
    ("自检2.zwyy", "第二组 结构化", True, "", False),
    ("自检3.zwyy", "第三组 生态", False, "网络 库原生不支持（HTTP / 易请求）", True),
    ("自检4.zwyy", "第四组 加密与工程", False, "数据库 模块原生不支持（SQLite）", True),
    ("自检5.zwyy", "第五组 请求与表", False, "网络 库原生不支持（易请求）", True),
    ("自检6.zwyy", "第六组 迭代与图表", True, "", False),
    ("自检7.zwyy", "第七组 惰性迭代与 GBK", False, "`产出`(协程) 与 GBK 编码表只有解释器有", False),
    ("自检8.zwyy", "第八组 大件生态库", False, "C 后端还没有 `小数()` 数值转换（数值/分布 库要用）", False),
    ("自检9.zwyy", "第九组 偏僻实用库", False, "C 后端还没有 `小数()`/十六进制文本转换（颜色/区间/音律 库要用）", False),
    ("自检10.zwyy", "第十组 乐理与乐器", False, "C 后端还没有 `小数()` 文本转换与浮点对数（音律 的音分/频率 要用）", False),
    ("自检11.zwyy", "第十一组 真发声与和弦进行", False, "C 后端还没有 `小数()` 文本转换与浮点正弦/幂（演奏 合成 wav 要用）", False),
    ("自检12.zwyy", "第十二组 工业级库", False,
     "C 后端还没有 `数学.对数/幂`、`列表.排序` 与闭包回调（布隆/分位/事件总线 要用）", False),
    ("自检13.zwyy", "第十三组 新增生态库 56", False,
     "C 后端还没有 `字典.设置` 与深递归（并查集/前缀树/二十四点/数独/迷宫 要用）", False),
]

求条数 = re.compile(r"通过\s*(\d+)\s*，\s*失败\s*(\d+)")


def 跑(参数, cwd=None, 超时=600):
    try:
        return subprocess.run(参数, cwd=cwd or 根, capture_output=True,
                              text=True, timeout=超时)
    except subprocess.TimeoutExpired:
        return None


def 判定(名, 输出):
    if 输出 is None:
        print(f"✗ {名}：超时")
        return False, 0
    m = 求条数.search(输出)
    if not m:
        print(f"✗ {名}：没跑出自检结果")
        print(输出[-800:])
        return False, 0
    通过, 失败 = int(m.group(1)), int(m.group(2))
    if 失败 != 0 or 通过 == 0:
        print(f"✗ {名}：通过 {通过}，失败 {失败}")
        print(输出[-800:])
        return False, 通过
    print(f"✓ {名}：通过 {通过}，失败 0")
    return True, 通过


def main():
    离线 = "--离线" in sys.argv
    好 = True
    总条数 = 0
    解释器组 = 0
    原生组 = 0
    跳过 = []

    for 文件, 组名, 能原生, 原因, 要联网 in 组:
        路径 = os.path.join(库目录, 文件)
        if not os.path.isfile(路径):
            print(f"跳过：没找到 {文件}")
            跳过.append(f"{组名}（文件不在）")
            continue
        if 离线 and 要联网:
            print(f"· {组名}：--离线 跳过（这组要联网）")
            跳过.append(f"{组名}（--离线）")
            continue

        解 = 跑([sys.executable, "-X", "utf8", "-m", "zwyy", "运行", 路径])
        ok, 数 = 判定(f"{组名}·解释器", (解.stdout + 解.stderr) if 解 else None)
        好 &= ok
        总条数 += 数
        解释器组 += 1

        if not 能原生:
            print(f"· {组名}·原生：跳过（{原因}）")
            跳过.append(f"{组名}·原生（{原因}）")
            continue

        临 = tempfile.mkdtemp(prefix="zy_lib_")
        try:
            产 = os.path.join(临, "自检" + (".exe" if os.name == "nt" else ""))
            建 = 跑([sys.executable, "-X", "utf8", "-m", "zwyy",
                    "构建", 路径, "--输出", 产])
            if not os.path.isfile(产):
                print(f"✗ {组名}·原生：构建失败")
                print(((建.stdout + 建.stderr) if 建 else "超时")[-1200:])
                好 = False
                continue
            运 = 跑([产], cwd=临)
            ok, _ = 判定(f"{组名}·原生", (运.stdout + 运.stderr) if 运 else None)
            好 &= ok
            原生组 += 1
        finally:
            shutil.rmtree(临, ignore_errors=True)

    print()
    if 好:
        print(f"库自检：全部通过（解释器 {解释器组} 组 / 原生 {原生组} 组，共 {总条数} 条用例）")
        if 跳过:
            print("跳过：" + "；".join(跳过))
    else:
        print("库自检：有失败")
    return 0 if 好 else 1


if __name__ == "__main__":
    sys.exit(main())
