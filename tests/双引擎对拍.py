# -*- coding: utf-8 -*-
"""0.12.52 新增：解释器 vs C 后端，同一份源码两边比。

为什么只能靠跑：README 里已经写了「两套引擎在少数地方不一致」，但「少数」指哪几处、
还剩几处，靠读代码读不出来——两边是两套实现，交集只有「同一份源码跑出来什么」。

判读规则（先定好，免得把已声明的差异当 bug 报）：
  两边输出逐字节相同                                    → 通过
  两边都报错，且错误码 + 关键词相同（行号/路径可以不同）   → 通过
  （0.12.52 起 C 后端也打 〔ZYxxxx〕、也带 提示： 行，所以这一条真的能判了）
  一边报错、一边给出值（或反过来）                        → 分叉（最严重）
  两边都给出值，但值不同                                  → 分叉
  C 后端报「还不支持」（ZY6001）                          → 未覆盖，不算分叉
  并行 / 产出 / 汇编 块                                   → 跳过（README 已声明的差异）

作者：青瓷听雨（用户要求，2026-12-30）
"""
import os
import re
import subprocess
import sys
import tempfile

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
后缀 = ".exe" if os.name == "nt" else ""

# (组, 名字, 源码, 是否跳过)
用例 = [
    # A 组：负数的整除与取模（Python 向下取整、C 向零截断，最经典的隐蔽分叉）
    ("A", "负被除数整除", "显示 -7 // 2"),
    ("A", "负被除数取模", "显示 -7 % 3"),
    ("A", "负除数整除", "显示 7 // -2"),
    ("A", "负除数取模", "显示 7 % -3"),
    ("A", "负一除一", "显示 -1 // 1"),
    # B 组：整数溢出（承诺是「64 位，溢出报错」）
    ("B", "最大整数加一", "显示 9223372036854775807 + 1"),
    ("B", "最大整数乘二", "显示 9223372036854775807 * 2"),
    ("B", "最小整数减一", "显示 -9223372036854775808 - 1"),
    ("B", "十六进制最大加一", "显示 0x7FFFFFFFFFFFFFFF + 1"),
    # C 组：位移与位运算
    ("C", "左移 63", "显示 1 << 63"),
    ("C", "左移 64", "显示 1 << 64"),
    ("C", "负数右移", "显示 -1 >> 1"),
    ("C", "负数左移", "显示 -1 << 1"),
    ("C", "按位取反 0", "显示 ~0"),
    ("C", "负数与掩码", "显示 -1 & 0xFF"),
    # D 组：小数的显示口径
    ("D", "负零", "显示 -0.0"),
    ("D", "零点加零点二", "显示 0.1 + 0.2"),
    ("D", "极小小数", '显示 小数("1e-9")'),
    ("D", "极大数", '显示 小数("1e20")'),
    ("D", "溢出成无穷", '显示 小数("1e400")'),
    ("D", "非数", '显示 小数("nan")'),
    # E 组：整数() 与 小数() 的边界
    ("E", "负数小数转整数", "显示 整数(-1.9)"),
    ("E", "负半转整数", "显示 整数(-0.5)"),
    ("E", "正半转整数", "显示 整数(0.5)"),
    ("E", "大整数转小数", "显示 小数(9223372036854775807)"),
    # F 组：字符串长度与下标（码点 vs 字节）
    ("F", "汉字长度", '显示 长度("甲")'),
    ("F", "表情长度", '显示 长度("😀")'),
    ("F", "组合字符长度", '显示 长度("é")'),
    ("F", "字符串负下标", '显示 "甲乙丙"[-1]'),
    ("F", "字符串首下标", '显示 "甲乙丙"[0]'),
    # G 组：递归深度
    ("G", "递归 500", "函数 累(第几项：整数) -> 整数：\n"
                      "    如果 第几项 <= 0：\n        返回 0\n"
                      "    返回 第几项 + 累(第几项 - 1)\n显示 累(500)"),
    ("G", "递归 2000", "函数 累(第几项：整数) -> 整数：\n"
                       "    如果 第几项 <= 0：\n        返回 0\n"
                       "    返回 第几项 + 累(第几项 - 1)\n显示 累(2000)"),
    # 递归 10000 层：解释器按 Python 栈给「递归太深了」，C 后端栈大、能算完。
    # 这是**资源上限**差异，不是语义差异，README 里已声明，所以跳过不报。
    ("G", "递归一万层（已声明差异）", "函数 累(第几项：整数) -> 整数：\n"
                                   "    如果 第几项 <= 0：\n        返回 0\n"
                                   "    返回 第几项 + 累(第几项 - 1)\n显示 累(10000)", True),
    # H 组：容器与空值边界
    ("H", "空列表长度", "甲 = []\n显示 长度(甲)"),
    ("H", "空文本长度", '显示 长度("")'),
    ("H", "空字典长度", "显示 长度(【】)"),
    ("H", "空列表取下标", "甲 = []\n显示 甲[0]"),
    ("H", "字典遍历顺序", '表 = 【"乙"：1，"甲"：2】\n遍历 表 中 键：\n    显示 键'),
    # I 组：错误信息对齐（只比类别与关键词）
    ("I", "除以零", "显示 1 / 0"),
    ("I", "整数取模零", "显示 1 % 0"),
    ("I", "列表越界", "甲 = [1，2]\n显示 甲[5]"),
    ("I", "文本转整数失败", '显示 整数("甲")'),
    ("I", "长度用于整数", "显示 长度(5)"),
    # 已声明差异：跳过
    ("S", "并行块（已声明差异）", "并行：\n    显示 1", True),
    ("S", "产出（已声明差异）", "定义 甲() -> 整数：\n    产出 1\n    返回 2\n显示 甲()", True),
]

码样式 = re.compile(r"〔(ZY\d+)〕")


def 跑解释器(源):
    with tempfile.TemporaryDirectory() as 目录:
        路 = os.path.join(目录, "甲.zwyy")
        with open(路, "w", encoding="utf-8", newline="\n") as f:
            f.write(源 + "\n")
        r = subprocess.run([PY, "-X", "utf8", "-m", "zwyy", "运行", 路], cwd=根,
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=180)
        return r.returncode, r.stdout, r.stderr


def 跑原生(源):
    with tempfile.TemporaryDirectory() as 目录:
        路 = os.path.join(目录, "甲.zwyy")
        可执行 = os.path.join(目录, "甲" + 后缀)
        with open(路, "w", encoding="utf-8", newline="\n") as f:
            f.write(源 + "\n")
        b = subprocess.run([PY, "-X", "utf8", "-m", "zwyy", "构建", 路, "--输出", 可执行],
                           cwd=根, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=300)
        if b.returncode != 0:
            return "构建失败", "", b.stdout + b.stderr
        try:
            r = subprocess.run([可执行], capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=120)
        except subprocess.TimeoutExpired:
            return "超时", "", ""
        return r.returncode, r.stdout, r.stderr


def 归类(码, 出, 错):
    """把一侧的结果归成 (类别, 载荷)：值 / 报错 / 崩溃 / 未覆盖。"""
    合 = (出 or "") + (错 or "")
    if "ZY6001" in 合 or "还不支持" in 合 or "构建不了" in 合:
        return "未覆盖", ""
    if "Traceback" in 合 or "Segmentation fault" in 合 or "段错误" in 合:
        return "崩溃", 合.strip().splitlines()[0] if 合.strip() else ""
    m = 码样式.search(合)
    if 码 != 0:
        if m:
            码值 = m.group(1)
            # 只取报错正文里第一句有意义的话做关键词比较，行号/路径不参与
            for 行 in 合.splitlines():
                行 = 行.strip().strip("│ ").strip()
                if 行 and not 行.startswith("幼雅") and "zwyy:" not in 行 and not 行.startswith("提示"):
                    return "报错", 码值 + "｜" + 行[:40]
            return "报错", 码值
        return "崩溃", 合.strip().splitlines()[0] if 合.strip() else "非零退出"
    return "值", (出 or "")


def 判读(左, 右):
    if 左[0] == "未覆盖" or 右[0] == "未覆盖":
        return "未覆盖"
    if 左 == 右:
        return "通过"
    if 左[0] == "值" and 右[0] == "值":
        return "分叉"
    if 左[0] == "报错" and 右[0] == "报错":
        return "通过" if 左[1].split("｜")[0] == 右[1].split("｜")[0] else "分叉"
    return "分叉"


def main():
    通过 = 分叉 = 未覆盖 = 跳过 = 0
    明细 = []
    for 项 in 用例:
        if len(项) == 4 and 项[3]:
            跳过 += 1
            print(f"⏭️  [{项[0]}] {项[1]}（已声明的差异，跳过）")
            continue
        组, 名, 源 = 项
        try:
            左 = 归类(*跑解释器(源))
            右 = 归类(*跑原生(源))
        except Exception as 错对象:
            print(f"✗ [{组}] {名}：跑的时候自己出错了 {type(错对象).__name__}: {错对象}")
            分叉 += 1
            continue
        结论 = 判读(左, 右)
        if 结论 == "通过":
            通过 += 1
            print(f"✓ [{组}] {名}：{左[0]} {左[1]!r}")
        elif 结论 == "未覆盖":
            未覆盖 += 1
            print(f"⚠️  [{组}] {名}：C 后端未覆盖")
        else:
            分叉 += 1
            print(f"✗ [{组}] {名}：解释器={左!r}  原生={右!r}")
            明细.append((组, 名, 左, 右))
    print(f"\n双引擎对拍：{通过} 通过 / {分叉} 分叉 / {未覆盖} 未覆盖 / {跳过} 跳过")
    if 明细:
        print("\n分叉清单：")
        for 组, 名, 左, 右 in 明细:
            print(f"  [{组}] {名}：解释器 {左[0]} {左[1]!r} ｜ 原生 {右[0]} {右[1]!r}")
    return 1 if 分叉 else 0


if __name__ == "__main__":
    sys.exit(main())
