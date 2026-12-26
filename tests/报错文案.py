# -*- coding: utf-8 -*-
"""报错文案回归：每条错误该带哪个编号、该不该给动作提示、位置对不对。

为什么单独一套：报错是用户每天要读的东西，改起来最容易「顺手把提示弄丢」。
这里 22 条把六段编号全覆盖一遍，任何一条丢了 `提示：` 都算失败。

    python3 -X utf8 tests/报错文案.py
"""
import os
import re
import subprocess
import sys
import tempfile

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (名字, 源码, 期望编号, 额外要求：消息里必须出现的词, 文件组)
# 文件组 "单" = 单独一个文件；"循环" / "小库" = 需要铺多个文件
用例 = [
    ("未定义名字", "显示 甲", "ZY3101", "没有定义", "单"),
    ("变量改类型", '甲 = 1\n甲 = "文"', "ZY3006", "现在给的是", "单"),
    ("整数加文本", '显示 1 + "2"', "ZY3007", "不能加", "单"),
    ("字符串没闭合", '显示 "abc', "ZY1002", "没有闭合", "单"),
    ("缺冒号", "如果 1 > 0\n    显示 1", "ZY2001", "缩进块", "单"),
    ("中文逗号当分隔", "显示 1，2", "ZY2002", "表达式", "单"),
    ("导入不存在的库", "导入 根本不存在的库", "ZY4001", "找不到模块", "单"),
    ("循环导入", "导入 乙\n显示 1", "ZY4002", "循环导入", "循环"),
    ("导入没导出的名", "导入 小库\n显示 小库.没导出过", "ZY4004", "里没有", "小库"),
    ("列表越界", "列 = [1, 2]\n显示 列[9]", "ZY5002", "越界", "单"),
    ("除以零", "显示 1 / 0", "ZY5001", "0", "单"),
    ("断言失败", "断言 假", "ZY5501", "断言", "单"),
    ("整数上没有方法", "甲 = 1\n显示 甲.随便来个方法()", "ZY3002", "没有", "单"),
    ("参数给少了", "定义 f（a：整数）：\n    返回 a\n显示 f()", "ZY3004", "只给了", "单"),
    ("参数给多了", "定义 g（a：整数）：\n    返回 a\n显示 g(1, 2)", "ZY3008", "多给了", "单"),
    ("遍历整数", "遍历 1 中 x：\n    显示 x", "ZY3009", "遍历", "单"),
    ("改常量", "常量 甲：整数 = 1\n甲 = 2", "ZY3010", "是常量", "单"),
    ("帮助查未知编号", "帮助 ZY9999", "ZY3000", "错误码分段", "单"),
    ("除零那类要有一句怎么改", "显示 5 % 0", "ZY5001", "提示", "单"),
    ("越界要带长度建议", "列 = [1]\n显示 列[5]", "ZY5002", "提示", "单"),
    ("未定义要给相似名字", "总数 = 1\n显示 总树", "ZY3101", "是不是想写", "单"),
    ("引号左右配错", '显示 “你好\"', "ZY1002", "引号", "单"),
    ("无法识别的字符", "显示 1 @ 2", "ZY1003", "无法识别", "单"),
]

前置 = {
    "循环": {"甲.zwyy": "导入 乙\n显示 1\n", "乙.zwyy": "导入 甲\n显示 2\n"},
    "小库": {"小库.zwyy": "定义 有（）-> 整数：\n    返回 1\n"},
}


def 跑(目录, 文件, 额外=()):
    r = subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "zwyy", "运行", 文件, *额外],
        cwd=根, capture_output=True, text=True, encoding="utf-8", errors="replace",
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    return (r.stdout or "") + (r.stderr or "")


def main():
    目录 = tempfile.mkdtemp(prefix="zy_err_")
    通过 = 失败 = 0
    for 名, 源, 期望码, 期望词, 组 in 用例:
        子 = os.path.join(目录, re.sub(r"[^\w]", "_", 名))
        os.makedirs(子, exist_ok=True)
        for f, t in 前置.get(组, {}).items():
            with open(os.path.join(子, f), "w", encoding="utf-8") as fp:
                fp.write(t)
        主 = "主.zwyy" if 组 == "循环" else "主.zwyy"
        路 = os.path.join(子, 主)
        with open(路, "w", encoding="utf-8") as fp:
            fp.write(源)
        出 = 跑(根, 路)
        码们 = re.findall(r"〔(ZY\d{4})〕", 出)
        问题 = []
        if 期望码 not in 码们:
            问题.append(f"编号对不上：期望 {期望码}，实际 {码们[:3]}")
        if 期望词 and 期望词 not in 出:
            问题.append(f"输出里没有 {期望词!r}")
        # 除了「帮助 ZY9999」那条本身，其余每条都该有一句动作
        if 名 != "帮助查未知编号" and "提示：" not in 出 and "是不是想写" not in 出:
            问题.append("没有动作提示（提示：/ 是不是想写）")
        # 位置必须落到 文件:行:列
        if 期望码 in 码们 and not re.search(r"\.zwyy:\d+:\d+", 出):
            问题.append("缺 文件:行:列")
        if 问题:
            失败 += 1
            print(f"✗ {名}")
            for p in 问题:
                print("   " + p)
            print("   实际输出：" + 出.strip().splitlines()[0][:110] if 出.strip() else "   （空）")
        else:
            通过 += 1
            print(f"✓ {名}  {期望码}")

    # 多条错误：默认只打 5 条，加 --全部错误 全打
    多 = os.path.join(目录, "多错")
    os.makedirs(多, exist_ok=True)
    路 = os.path.join(多, "主.zwyy")
    with open(路, "w", encoding="utf-8") as fp:
        fp.write("".join(f"显示 甲{i}\n" for i in range(9)))
    出 = 跑(根, 路)
    默认条数 = len(re.findall(r"〔ZY\d{4}〕", 出))
    全 = 跑(根, 路, ("--全部错误",))
    全条数 = len(re.findall(r"〔ZY\d{4}〕", 全))
    if 默认条数 == 5 and "还有 4 个错误没列出" in 出 and 全条数 == 9:
        通过 += 1
        print("✓ 多条错误：默认 5 条 + 提示，--全部错误 打全 9 条")
    else:
        失败 += 1
        print(f"✗ 多条错误：默认 {默认条数} 条 / 全 {全条数} 条 / 提示句中"
              f"{'有' if '还有' in 出 else '无'}")

    # 帮助能查编号
    码文件 = os.path.join(目录, "查码")
    os.makedirs(码文件, exist_ok=True)
    p = os.path.join(码文件, "主.zwyy")
    with open(p, "w", encoding="utf-8") as fp:
        fp.write("帮助 ZY3101\n")
    出 = 跑(根, p)
    if "ZY3101" in 出 and "没有定义" not in 出 and "错误码" in 出:
        通过 += 1
        print("✓ 帮助 ZY3101 查得到")
    else:
        失败 += 1
        print(f"✗ 帮助 ZY3101 查不到：{出.strip()[:160]}")

    # 码表别撞号
    sys.path.insert(0, 根)
    from zwyy.错误 import 码条目
    号们 = [码 for 码, *_ in 码条目]
    if len(号们) == len(set(号们)):
        通过 += 1
        print(f"✓ 编号不重复（{len(号们)} 条具体码）")
    else:
        重复 = sorted({x for x in 号们 if 号们.count(x) > 1})
        失败 += 1
        print(f"✗ 编号重复：{重复}")

    # 教学档（幼儿 / 少年 / 青年）也得带编号，不能两套口径
    教 = os.path.join(目录, "教学档")
    os.makedirs(教, exist_ok=True)
    p = os.path.join(教, "主.zwyy")
    with open(p, "w", encoding="utf-8") as fp:
        fp.write("特殊声明 少年\n定义 f（a：整数）：\n    返回 a\n显示 f()\n")
    出 = 跑(根, p)
    if "编号 ZY3004" in 出:
        通过 += 1
        print("✓ 教学档报错也带编号")
    else:
        失败 += 1
        print(f"✗ 教学档报错没带编号：{出.strip().splitlines()[-1][:120]}")

    # 文档与码表不能漂
    sys.path.insert(0, os.path.join(根, "tools"))
    import importlib.util
    规 = importlib.util.spec_from_file_location(
        "生成错误码文档", os.path.join(根, "tools", "生成错误码文档.py"))
    模 = importlib.util.module_from_spec(规)
    规.loader.exec_module(模)
    文档路 = os.path.join(根, "文档", "错误码.md")
    with open(文档路, encoding="utf-8") as fp:
        旧 = fp.read()
    if 旧 == 模.生成():
        通过 += 1
        print("✓ 文档/错误码.md 与码表一致")
    else:
        失败 += 1
        print("✗ 文档/错误码.md 与码表不一致，跑 tools/生成错误码文档.py")

    print(f"\n报错文案：通过 {通过} 个，失败 {失败} 个")
    return 0 if not 失败 else 1


if __name__ == "__main__":
    sys.exit(main())
