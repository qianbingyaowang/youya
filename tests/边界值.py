# -*- coding: utf-8 -*-
"""0.12.51 新增：边界值——只在「数字不是正常数」时才崩的那种 bug。

真实问题（GPT 第五轮指出，本地核对成立）：`显示` 是全项目最常被调用的函数，
而它在 inf / nan 上直接抛 Python 异常：

    if v == int(v) and abs(v) < 1e16:   # int(inf) → OverflowError；int(nan) → ValueError

两个异常都不在任何 try 里，于是 `显示 小数("inf")` 吐出的是一段 Python traceback，
不是中文报错——恰好击穿「报错必须说人话」这条最紧的承诺。
字符串插值也走 转显示，所以 `显示 "值={甲}"` 一样会炸。

顺带两处同类：
- `整数(小数("inf"))` 在 内置.py 里同样 `int(v)`，同样吐 traceback；
- 原生（C）后端打的是 `inf` / `nan`，解释器这边要改成中文之后两边就对不上了，
  所以 运行时C.py 的 `zy_小数文本` 一起改成「无穷大 / 负无穷大 / 非数」。

另外还有一个「只增不减」的缓存：`快译表` 的每个条目都强引用语句列表，
常驻服务跑几十万次请求就会一直长；现在封顶 4096，满了整张清掉（重编译，不会错）。

作者：青瓷听雨（用户要求，2026-12-30）
"""
import os
import subprocess
import sys
import tempfile

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

from zwyy.运行时 import 解释器, 快译表上限        # noqa: E402

PY = sys.executable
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


源 = '''甲 = 小数("inf")
显示 甲
显示 小数("nan")
显示 小数("1e400")
显示 0 - 甲
显示 "值={甲}"
'''
期望 = "无穷大\n非数\n无穷大\n负无穷大\n值=无穷大\n"


def 跑解释器(目录, 名="边界.zwyy"):
    路 = os.path.join(目录, 名)
    with open(路, "w", encoding="utf-8", newline="\n") as f:
        f.write(源)
    r = subprocess.run([PY, "-X", "utf8", "-m", "zwyy", "运行", 路], cwd=根,
                       capture_output=True, text=True, timeout=120)
    return r


def 测显示():
    目录 = tempfile.mkdtemp(prefix="zwyy_edge_")
    r = 跑解释器(目录)
    检查("解释器：inf / nan / 1e400 / -inf / 插值 五种写法都不崩",
         r.returncode == 0, (r.stdout + r.stderr)[-500:])
    检查("解释器：输出逐字等于「无穷大/非数/无穷大/负无穷大/值=无穷大」",
         r.stdout == 期望, repr(r.stdout))
    检查("解释器：不再出现 Python traceback 或「内部错误」",
         "Traceback" not in (r.stdout + r.stderr) and "内部错误" not in (r.stdout + r.stderr),
         (r.stdout + r.stderr)[-400:])

    # 原生后端必须打同一句话，否则「两套引擎不一样」又多一处
    r2 = subprocess.run([PY, "-X", "utf8", "-m", "zwyy", "构建",
                         os.path.join(目录, "边界.zwyy")], cwd=根,
                        capture_output=True, text=True, timeout=300)
    if r2.returncode != 0:
        检查("原生：构建成功", False, (r2.stdout + r2.stderr)[-400:])
    else:
        可执行 = os.path.join(目录, "边界")
        检查("原生：构建出可执行文件", os.path.exists(可执行))
        if os.path.exists(可执行):
            r3 = subprocess.run([可执行], capture_output=True, text=True, timeout=120)
            检查("原生：输出与解释器逐字节一致（inf/nan 也说中文）",
                 r3.stdout == 期望, repr(r3.stdout))
    return 目录


def 测整数转换():
    目录 = tempfile.mkdtemp(prefix="zwyy_edge2_")
    路 = os.path.join(目录, "转.zwyy")
    with open(路, "w", encoding="utf-8", newline="\n") as f:
        f.write('甲 = 小数("inf")\n显示 整数(甲)\n')
    r = subprocess.run([PY, "-X", "utf8", "-m", "zwyy", "运行", 路], cwd=根,
                       capture_output=True, text=True, timeout=120)
    合 = r.stdout + r.stderr
    检查("整数(无穷大)：给出中文运行错误，而不是 Python traceback",
         r.returncode != 0 and "无穷大" in 合 and "Traceback" not in 合 and "内部错误" not in 合,
         合[-500:])
    return 目录


def 测快译表():
    I = 解释器()
    检查("快译表 有上限常数", 快译表上限 > 0 and 快译表上限 <= 65536, str(快译表上限))
    I.快译表 = {}
    for i in range(快译表上限 + 500):
        I._快块([])          # 每传一个新列表，键就不同，模拟「每段代码都不重样」
    检查(f"快译表 不会长过上限（{快译表上限}）", len(I.快译表) <= 快译表上限, str(len(I.快译表)))
    检查("快译表 满了之后仍然可用（清空重编译，不是禁用）", len(I.快译表) > 0, str(len(I.快译表)))


def 测六四位():
    """0.12.53：随机对拍翻出来的——字面量和一元运算原来不守 64 位。

    `显示 9223372036854775808` 解释器会安静地打印出来，而 `显示 9223372036854775807 + 1`
    报「整数溢出」——同一个承诺两种结果。原生端更糟：`-9223372036854775808` 被读成
    「对 2^63 取负」，那一步在 C 里已经溢出，所以**最小整数写不出来**。
    """
    用例 = [
        ("最小整数能写出来", "显示 -9223372036854775808", "整数",
         "-9223372036854775808"),
        ("超出上限的字面量要报错", "显示 9223372036854775808", "报错", "整数溢出"),
        ("对最小整数取负要报错", "显示 -(-9223372036854775808)", "报错", "整数溢出"),
        ("对最小整数取反仍然合法", "显示 ~(-9223372036854775808)", "整数",
         "9223372036854775807"),
        ("移位 62 位合法", "显示 1 << 62", "整数", "4611686018427387904"),
        ("移位 63 位报错", "显示 1 << 63", "报错", "移位数要在 0~62"),
        ("量整数的长度要报错（不许构建期就拒）", "显示 长度(5)", "报错",
         "`长度` 不能用于「整数」"),
        # 小数 → 整数：解释器 int(1e300) 会很轻松地给出一个大整数，原生端硬转给 INT64_MIN，
        # 两边都在「悄悄给错值」。现在两边都报溢出。
        ("小数转整数越界要报错", '显示 整数(小数("1e300"))', "报错", "整数溢出"),
        ("普通小数转整数仍按截断", "显示 整数(-1.9)", "整数", "-1"),
        ("十六进制最小整数能写出来", "显示 -0x8000000000000000", "整数",
         "-9223372036854775808"),
        ("二进制最小整数能写出来",
         "显示 -0b1000000000000000000000000000000000000000000000000000000000000000",
         "整数", "-9223372036854775808"),
    ]
    目录 = tempfile.mkdtemp(prefix="zwyy_i64_")
    for 名, 源, 应有, 载荷 in 用例:
        p = os.path.join(目录, "甲.zwyy")
        with open(p, "w", encoding="utf-8") as f:
            f.write(源 + "\n")
        r = subprocess.run([PY, "-X", "utf8", "-m", "zwyy", "运行", p],
                           cwd=根, capture_output=True, text=True, timeout=120)
        合 = (r.stdout or "") + (r.stderr or "")
        if 应有 == "整数":
            检查("解释器·" + 名, r.stdout.strip() == 载荷, repr(r.stdout))
        else:
            检查("解释器·" + 名, r.returncode != 0 and 载荷 in 合,
                 (合[-200:] + repr(r.stdout)))
        # 原生端必须和解释器同结论：值一样、或报同一句话
        可执行 = os.path.join(目录, "甲")
        b = subprocess.run([PY, "-X", "utf8", "-m", "zwyy", "构建", p,
                            "--输出", 可执行], cwd=根, capture_output=True,
                           text=True, timeout=300)
        if b.returncode != 0:
            检查("原生·" + 名 + "（构建）", False, (b.stdout + b.stderr)[-300:])
            continue
        rr = subprocess.run([可执行], capture_output=True, text=True, timeout=120)
        合2 = (rr.stdout or "") + (rr.stderr or "")
        if 应有 == "整数":
            检查("原生·" + 名, rr.stdout.strip() == 载荷, repr(rr.stdout))
        else:
            检查("原生·" + 名, rr.returncode != 0 and 载荷 in 合2, 合2[-200:])
    return 目录


def 测模块名段():
    from zwyy.语法 import 解析
    try:
        解析("导入 (\n", "/tmp/模块名.zwyy")
        检查("模块名段：坏输入必须报错", False, "没有报错")
    except Exception as 错对象:
        文 = str(错对象)
        检查("模块名段 报错仍说「模块名」（合并两个同名函数后文案不许丢）",
             "模块名" in 文, 文[:200])


if __name__ == "__main__":
    临时们 = []
    for 函数 in (测显示, 测整数转换, 测快译表, 测六四位):
        try:
            出 = 函数()
            if 出:
                临时们.append(出)
        except Exception as 错对象:
            检查(函数.__name__ + " 本身跑通", False, f"{type(错对象).__name__}: {错对象}")
    try:
        测模块名段()
    except Exception as 错对象:
        检查("测模块名段 本身跑通", False, f"{type(错对象).__name__}: {错对象}")
    import shutil
    for 目 in 临时们:
        shutil.rmtree(目, ignore_errors=True)
    print(f"\n边界值：{对} 过 / {错} 挂")
    sys.exit(0 if 错 == 0 else 1)
