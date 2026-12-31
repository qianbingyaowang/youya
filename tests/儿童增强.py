# -*- coding: utf-8 -*-
"""儿童模式 / 教学模式 的检测（0.12.57）。

这份测试只测「教学这一层」：库清单、样例能不能跑、出题判题、学习记录、
代码朗读、py 段解析、裸 py 放行、预览卡片、报错里的下一步、命令行入口。

它不改任何语言语义，也不碰用户的真实学习记录 —— 跑之前把 HOME 指到临时
目录，跑完删掉。
"""
from __future__ import annotations

import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

库目录 = os.path.join(根, "库", "辅助工程师开发专用文件夹")

通过 = 0
失败 = []


def 查(名, 条件, 细节=""):
    global 通过
    if 条件:
        通过 += 1
        print(f"  ok  {名}")
    else:
        失败.append(名 + ("：" + 细节 if 细节 else ""))
        print(f"  FAIL {名}" + ("：" + 细节 if 细节 else ""))


def 跑(doc, 参数=(), 环境=None):
    命 = [sys.executable, "-X", "utf8", "-m", "zwyy"] + list(参数)
    e = dict(os.environ)
    e.pop("ZWYY_AI", None)
    if 环境:
        e.update(环境)
        # Windows 上 `~` 认 USERPROFILE、不认 HOME：两边一起改，
        # 再把记录路径直接钉到临时目录，别让测试写进孩子真正的学习记录。
        家 = 环境.get("HOME")
        if 家:
            e["USERPROFILE"] = 家
            e.setdefault("ZWYY_学习记录", os.path.join(家, ".youya", "学习记录.json"))
    p = subprocess.run(命, cwd=根, capture_output=True, text=True, timeout=120,
                       env=e, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout, p.stderr


def 收尾(通过, 失败):
    print()
    print(f"通过 {通过} 项，失败 {len(失败)} 项")
    for 名 in 失败:
        print("  失败：" + 名)
    return 0 if not 失败 else 1


def main():
    from zwyy import 教学, 预览, 错误, 助写
    from zwyy.语法 import 解析
    from zwyy.错误 import 幼雅错误

    旧home = os.environ.get("HOME")
    临时 = tempfile.mkdtemp(prefix="youya-儿童-")
    os.environ["HOME"] = 临时
    # Windows 的 `~` 走 USERPROFILE：不一起改，测试会写进真实学习记录
    os.environ["USERPROFILE"] = 临时
    os.environ["ZWYY_学习记录"] = os.path.join(临时, ".youya", "学习记录.json")

    try:
        print("一、库清单（56 个 / 7 组）")
        总 = sum(len(v) for v in 教学.库分组.values())
        查("七组", len(教学.库分组) == 7, str(len(教学.库分组)))
        查("总数 56", 总 == 56, str(总))
        缺说明 = [n for g in 教学.库分组.values() for n in g if not 教学.库说明(n)]
        查("每个库都有一句人话", not 缺说明, str(缺说明[:5]))
        缺样例 = [n for n in (n for g in 教学.库分组.values() for n in g)
                  if n not in 教学.样例]
        查("每个库都有最小样例", not 缺样例, str(缺样例[:5]))
        多 = set(教学.样例) - {n for g in 教学.库分组.values() for n in g}
        查("样例表里没有多余的库", not 多, str(sorted(多)[:5]))

        print("二、样例真能跑（56 个，逐个起进程）")
        坏 = []
        for 名, 码 in 教学.样例.items():
            路 = os.path.join(库目录, f"_儿童测_{名}.zwyy")
            with io.open(路, "w", encoding="utf-8", newline="\n") as f:
                f.write("特殊声明 少年\n" + 码 + "\n")
            try:
                码值, 出, 错 = 跑(None, ["运行", 路, "--不助写"])
            finally:
                try:
                    os.remove(路)
                except OSError:
                    pass
            if 码值 != 0 or 错.strip():
                坏.append((名, (错.strip().splitlines() or ["?"])[-1][:90]))
            查(f"样例可跑 · {名}", 码值 == 0 and not 错.strip(),
               "" if 码值 == 0 else str(坏[-1][1] if 坏 else ""))
        print(f"  连跑结果：{56 - len(坏)}/56 通过")

        print("三、找库 / 建议")
        查("乘法口诀 → 九九表", 教学.找库("我想做乘法口诀表") == "九九表")
        查("猜谜 → 谜语", 教学.找库("给我出个谜语") == "谜语")
        查("没头绪不硬猜", 教学.找库("我想飞") == "")
        建 = 教学.建议("我要写日记")
        查("建议带能跑的码", 建["库"] == "日记" and 建["码"].startswith("导入 日记"))
        查("猜不到也给下一步", 教学.建议("我想飞")["下一步"])

        print("四、出题 / 判题")
        a = 教学.出题(1, 6, 种子=7)
        b = 教学.出题(1, 6, 种子=7)
        查("同种子同题（可复现）", a == b)
        查("六道题", len(a) == 6)
        查("题目都是 a+b", all(re.fullmatch(r"\d+\+\d+", t) for t, _ in a))
        查("答案对得上", all(教学.判题(t, v) for t, v in a))
        查("错答案判错", not 教学.判题("2+3", 6))
        查("写了字的答案判错", not 教学.判题("2+3", "五"))
        查("减法不出负数", all(int(t.split("-")[0]) >= int(t.split("-")[1])
                              for t, _ in 教学.出题(2, 30, 种子=3)))
        查("除法整除", all(教学.判题(t, v) for t, v in 教学.出题(4, 20, 种子=9)))

        print("五、学习记录（连对 6 题算掌握）")
        查("记录落在临时 HOME 里",
           os.path.normcase(教学.记录路径()).startswith(os.path.normcase(临时)),
           教学.记录路径())
        状 = None
        for i in range(6):
            状 = 教学.记一题("加法", True)
        查("第 6 次刚掌握", 状["刚掌握"] and 状["掌握"], str(状))
        查("记录里写上了", "加法" in 教学.已掌握())
        查("掌握后下一档是减法", 教学.下一档() == 2, str(教学.下一档()))
        状2 = 教学.记一题("减法", False)
        查("错一题连对归零", 状2["连对"] == 0, str(状2))
        d = json.load(io.open(教学.记录路径(), encoding="utf-8"))
        查("记录文件是正经 JSON", isinstance(d, dict) and "连对" in d)

        print("六、代码朗读 / py 段解析")
        源 = ('特殊声明 幼儿\n甲 = 1\n如果 甲 > 0：\n    显示 "正数"\n'
              'py\nprint("来自 py")\nend\n')
        读 = 教学.朗读(源)
        查("朗读逐行给出", len(读) >= 5, str(len(读)))
        查("朗读认得出 如果", any("条件成立" in x for x in 读))
        查("朗读认得出 py 段", any("Python" in x for x in 读))
        解 = 教学.py解析(源)
        查("py 段被翻成人话", "调用 print" in 解, 解[:60])
        查("没有 py 段就闭嘴", 教学.py解析("显示 1\n") == "")
        查("py 段找得准", 教学.找py段(源)[0][0] == 5, str(教学.找py段(源)))
        坏 = 教学.py解析("py\nprint(1\nend\n")
        查("py 语法错就老实说看不懂", "没能解析" in 坏, 坏[:60])

        print("七、页面类型（修 L11）")
        查("第 1 行 特殊声明 → 涂鸦页",
            助写.页面类型("特殊声明 幼儿\n显示 1\n") == ("涂鸦页", "幼儿"))
        查("预声明 打头、第 2 行 特殊声明 → 仍是涂鸦页",
            助写.页面类型("预声明 非 py\n特殊声明 幼儿\n显示 1\n")
            == ("涂鸦页", "幼儿"))
        查("工程文件不受影响",
            助写.页面类型("甲 = 1\n") == ("工程文件", ""))

        print("八、裸 py 段（教学模式放行，工程口径照旧拦）")
        e = 错误.教学模式
        try:
            错误.教学模式 = ""
            try:
                解析("py\nprint(1)\nend\n")
                查("工程口径拦裸 py", False)
            except 幼雅错误 as ex:
                查("工程口径拦裸 py", "前面要写" in str(ex.消息), str(ex.消息)[:40])
            # 档位是「文件自己的身份」（第 1 行 特殊声明），不是全局开关：
            # 解析时会按这一页重设，所以裸 py 的放行也随这一页走。
            树, _ = 解析("特殊声明 幼儿\npy\nprint(1)\nend\n")
            查("教学档放行裸 py", 树 is not None)
            try:
                解析("特殊声明 幼儿\npy\nprint(1\nend\n")
                查("教学档也拦 py 语法错", False)
            except 幼雅错误 as ex:
                查("教学档也拦 py 语法错", "Python 语法错了" in str(ex.消息),
                   str(ex.消息)[:40])
        finally:
            错误.教学模式 = e

        print("九、py 段闸门与回写")
        路 = os.path.join(库目录, "_儿童测_py.zwyy")
        with io.open(路, "w", encoding="utf-8", newline="\n") as f:
            f.write('特殊声明 幼儿\n导入 九九表\npy\nprint("py在跑", 1 + 2)\nend\n'
                    '显示 "收尾"\n')
        try:
            码, 出, 错 = 跑(None, ["运行", 路, "--不助写"])
            查("幼儿档默认拦 py", 码 != 0 and "不开放" in 错, 错.strip()[:60])
            查("拦的时候告诉孩子两条路", "允许py" in 错)
            码, 出, 错 = 跑(None, ["运行", 路, "--不助写", "--允许py"])
            查("--允许py 放行", 码 == 0, 错.strip()[-120:])
            查("py 输出进了 stdout", "py在跑 3" in 出, 出)
            查("导入的库常量不被回写搞坏", "常量" not in 错, 错.strip()[:80])
        finally:
            try:
                os.remove(路)
            except OSError:
                pass

        print("十、预览卡片")
        路 = os.path.join(库目录, "_儿童测_预览.zwyy")
        with io.open(路, "w", encoding="utf-8", newline="\n") as f:
            f.write('特殊声明 幼儿\n导入 九九表\n显示 九九表.口诀(3, 7)\n'
                    'py\nprint("卡片里的py")\nend\n')
        try:
            错误.教学模式 = "幼儿"
            教学.允许一次py()
            页 = 预览.建页(路)
            查("页面是完整 HTML", 页.startswith("<!doctype html>") and "</html>" in 页)
            查("自包含（没有外链）", "http://" not in 页 and "https://" not in 页)
            查("有代码区", "这一页写了什么" in 页)
            查("有输出区", "跑出来的样子" in 页)
            查("输出真的在里面", "三七二十一" in 页)
            查("py 段那块也在", "卡片里的py" in 页)
            查("有朗读区", "每一行在做什么" in 页)
            查("统计了用到的库", "九九表" in 页 and "用到的库" in 页)
            查("有 py 段解析区", "Python 段在做什么" in 页)
            查("页脚写明不常驻", "不常驻" in 页)
            import html.parser
            class _P(html.parser.HTMLParser):
                def __init__(self):
                    super().__init__()
                    self.栈 = []
                def handle_starttag(self, t, a):
                    if t not in ("meta", "br", "hr", "img", "input", "link"):
                        self.栈.append(t)
                def handle_endtag(self, t):
                    if self.栈 and self.栈[-1] == t:
                        self.栈.pop()
            pp = _P()
            pp.feed(页)
            查("标签全闭合", not pp.栈, str(pp.栈[:4]))
            查("没有转义残留", "\\&quot;" not in 页 and '\\"' not in 页)

            出 = 预览.预览(路, 留档=False, 自动打开=False, 保留秒=5)
            查("默认写临时文件", os.path.dirname(os.path.abspath(出)) ==
               os.path.dirname(os.path.abspath(tempfile.gettempdir() + "/x")), 出)
            查("临时文件真的在", os.path.exists(出))
            存档 = 预览.预览(路, 留档=True, 自动打开=False)
            查("留档落在 文档/预览/",
               os.path.dirname(存档) == os.path.join(根, "文档", "预览"), 存档)
            查("留档文件存在", os.path.exists(存档))
            os.remove(存档)
            页2 = 预览.建页(路, {"出": "", "错": "假的错", "码": 1})
            查("出错时卡片给下一步", "下一步" in 页2 and "假的错" in 页2)
        finally:
            错误.教学模式 = e
            try:
                os.remove(路)
            except OSError:
                pass

        print("十一、报错里的「下一步」")
        e = 错误.教学模式
        try:
            错误.教学模式 = "幼儿"
            try:
                解析("显示 没定义的名字\n")
            except 幼雅错误 as ex:
                文 = ex.教学渲染()
                查("教学渲染有下一步", "下一步：" in 文, 文[:120])
                查("幼儿档不用术语", "未绑定" not in 文)
        finally:
            错误.教学模式 = e

        print("十二、命令行入口")
        码, 出, 错 = 跑(None, ["查库", "我想做乘法口诀表"])
        查("查库给出库名", 码 == 0 and "九九表" in 出, 出[:60])
        码, 出, 错 = 跑(None, ["查库"])
        查("查库不带参数列分组", 码 == 0 and "学堂" in 出 and "过日子" in 出)
        码, 出, 错 = 跑(None, ["练习"], 环境={"HOME": 临时})
        查("练习出 6 题", 码 == 0 and 出.count(" = ") >= 6, 出[:80])
        码, 出, 错 = 跑(None, ["练习", "记录"], 环境={"HOME": 临时})
        查("练习记录能看", 码 == 0 and "学习记录" in 出, 出[:80])
        码, 出, 错 = 跑(None, ["帮助", "儿童"])
        查("帮助 儿童 有分组", 码 == 0 and "【玩局】" in 出)
        查("帮助 儿童 说清版本", 码 == 0 and "0.12.57" in 出, 出[:200])
        查("帮助 儿童 列全 56 库", 码 == 0 and "56 个库" in 出)
        码, 出, 错 = 跑(None, ["预览"])
        查("预览缺参数提示用法", 码 == 2 or "用法" in 错 or "缺参数" in 错, 错[:40])
        码, 出, 错 = 跑(None, ["预览", os.path.join(根, "例程", "猜数字.zwyy")]
                       if os.path.exists(os.path.join(根, "例程", "猜数字.zwyy"))
                       else ["预览", "zwyy/cli.py"])
        查("工程文件不给预览", 码 != 0 or "只在教学模式" in 错, 错[:60])
        from zwyy.cli import 别名, 用法表
        查("别名齐", 别名.get("preview") == "预览" and 别名.get("practice") == "练习"
           and 别名.get("libs") == "查库")
        查("用法表齐", all(k in 用法表 for k in ("预览", "练习", "查库")))
        码, 出, 错 = 跑(None, ["帮助"])
        查("帮助总表提到三条新命令",
           all(x in 出 for x in ("预览", "练习", "查库")), 出[:40])

        print("十三、自蒸馏（不联网、引擎自己写自己验）")
        出json = os.path.join(临时, "自蒸馏.jsonl")
        种子文件 = os.path.join(根, "教学AI", "数据", "讲错.jsonl")
        if not os.path.exists(种子文件):
            # 语料是生成物，仓库里可能不带；没种子就跳过这一组，不算失败
            print("  skip 没有 教学AI/数据/讲错.jsonl，跳过自蒸馏（先跑 教学AI/语料工厂.py）")
            return 收尾(通过, 失败)
        p2 = subprocess.run(
            [sys.executable, "-X", "utf8", "教学AI/自蒸馏.py", "--上限", "2", "--出", 出json],
            cwd=根, capture_output=True, text=True, timeout=180)
        码, 出, 错 = p2.returncode, p2.stdout, p2.stderr
        查("自蒸馏能跑", 码 == 0, 错.strip()[-160:])
        if os.path.exists(出json):
            with io.open(出json, encoding="utf-8") as f:
                样本 = [json.loads(x) for x in f if x.strip()]
        else:
            样本 = []
        查("2 源 × 3 档 = 6 条", len(样本) == 6, str(len(样本)))
        查("三档都齐", {d["档位"] for d in 样本} == {"幼儿", "少年", "青年"})
        查("都标了来源", all("自蒸馏" in d["来源"] for d in 样本))
        查("讲解里没有临时路径", not any("/tmp/" in d["讲解"] for d in 样本))
        查("讲了下一步", all("下一步：" in d["讲解"] for d in 样本))
        越界 = [d for d in 样本 if d["校验"]["退出码"] != 0
                and not d["校验"]["行号在源码范围内"]]
        查("行号都在源码范围内（L12 除外）", len(越界) <= 1,
           f"{len(越界)} 条越界")
    finally:
        if 旧home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = 旧home
        shutil.rmtree(临时, ignore_errors=True)


    print("\n十七、细处（同一版 0.12.57 内又磨的一批）")
    from zwyy import 教学 as _教

    临时 = tempfile.mkdtemp(prefix="youya_细_")

    # 意图表：单字/泛词别乱猜
    for 话 in ("我不信你", "我最近很累", "买"):
        查(f"「{话}」不硬猜库", _教.建议(话)["库"] == "",
            str(_教.建议(话)["库"]))
    查("写信能认", _教.建议("我想写信")["库"] == "书信")
    查("一句话多命中都给出", _教.候选("算乘法口诀再写封信") == ["九九表", "书信"],
       str(_教.候选("算乘法口诀再写封信")))

    # 判题：全角、空白
    查("全角数字判对", _教.判题("3+5", "　８") is True)
    查("全角数字判对 2", _教.判题("7÷1", "７") is True)

    # 朗读：tab 与 CRLF
    行们 = _教.朗读("如果 真：\r\n\t显示 1\r\n")
    查("朗读认 tab 缩进", any("缩进 4 格" in x for x in 行们), str(行们))

    # 记录：坏文件要留备份，别静默清零
    旧home = os.environ.get("HOME")
    os.environ["HOME"] = 临时
    os.environ["USERPROFILE"] = 临时
    os.environ["ZWYY_学习记录"] = os.path.join(临时, ".youya", "学习记录.json")
    try:
        os.makedirs(os.path.join(临时, ".youya"), exist_ok=True)
        with io.open(os.path.join(临时, ".youya", "学习记录.json"), "w",
                     encoding="utf-8") as f:
            f.write("{坏掉的")
        记 = _教.读记录()
        份 = sorted(x for x in os.listdir(os.path.join(临时, ".youya"))
                    if ".坏-" in x)
        查("坏记录改名备份", len(份) == 1 and 记.get("_坏了备份在"), str(份))
        码, 出, 错 = 跑(None, ["练习", "记录"], 环境={"HOME": 临时})
        查("记录坏了当面说", "读不出来" in 错 and ".坏-" in 错, 错[:120])
    finally:
        if 旧home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = 旧home
        os.environ.pop("USERPROFILE", None)
        os.environ.pop("ZWYY_学习记录", None)

    # 记录路径可配
    另存 = os.path.join(临时, "换个地方.json")
    码, 出, 错 = 跑(None, ["练习", "1", "2"], 环境={"HOME": 临时,
                                             "ZWYY_学习记录": 另存})
    查("ZWYY_学习记录 生效", 码 == 0 and os.path.exists(另存))

    # 练习：空答案不记分、幂等、答案放最后一行、中文逗号也认
    家 = tempfile.mkdtemp(prefix="youya_练_")
    try:
        码, 出, 错 = 跑(None, ["练习", "1", "3"], 环境={"HOME": 家})
        查("出题成功", 码 == 0 and 出.count(" = ") >= 3, 出[:80])
        码, 出, 错 = 跑(None, ["练习", "答"], 环境={"HOME": 家})
        查("空答案挡在外面", 码 == 2 and "不记分" in 错, 错[:80])
        码, 出, 错 = 跑(None, ["练习", "1", "3", "--答案"], 环境={"HOME": 家})
        with io.open(os.path.join(家, ".youya", "学习记录.json"),
                     encoding="utf-8") as f:
            记 = json.load(f)
        案 = str(记["上次题"][0][1])
        答案们 = [str(t[1]) for t in 记["上次题"]]
        码, 出, 错 = 跑(None, ["练习", "答"] + 答案们, 环境={"HOME": 家})
        查("全对不误判", 码 == 0 and "3/3" in 出, 出[-80:])
        with io.open(os.path.join(家, ".youya", "学习记录.json"),
                     encoding="utf-8") as f:
            记 = json.load(f)
        查("分数真的落盘（没被旧快照盖掉）",
           any(项.get("对") for 项 in 记.get("掌握", []) if isinstance(项, dict))
           or 记.get("总对", 0) > 0 or "已交卷" in 记, str(记)[:160])
        码, 出, 错 = 跑(None, ["练习", "答"] + 答案们, 环境={"HOME": 家})
        查("同一组不能重复交卷", 码 == 2 and "交过" in 错, 错[:80])

        码, 出, 错 = 跑(None, ["练习", "1", "1", "--答案"], 环境={"HOME": 家})
        末 = 出.strip().splitlines()[-1]
        查("第二个数是题数（练习 1 1 出 1 题）",
           末.count("、") == 0 and 出.count(" = ") == 1, 末[:40])

        码, 出, 错 = 跑(None, ["练习", "1", "4", "--答案"], 环境={"HOME": 家})
        查("答案在最后一行", 出.strip().splitlines()[-1].startswith("答案："),
           出.strip().splitlines()[-1][:40])
        答案行 = 出.strip().splitlines()[-1].replace("答案：", "").replace("、", "，")
        码, 出, 错 = 跑(None, ["练习", "答", 答案行], 环境={"HOME": 家})
        查("一个参数里用中文逗号分隔也认", 码 == 0 and "4/4" in 出, 出[-80:])

        码, 出, 错 = 跑(None, ["练习", "1", "4"], 环境={"HOME": 家})
        码, 出, 错 = 跑(None, ["练习", "答", "1"], 环境={"HOME": 家})
        查("答案不够只判写了的那几题", "没写" in 错 and "不算错" in 错, 错[:100])
        码, 出, 错 = 跑(None, ["练习", "？？"], 环境={"HOME": 家})
        查("认不出的参数给提示", "看不懂" in 错, 错[:80])
    finally:
        shutil.rmtree(家, ignore_errors=True)

    # 预览：中文/空格路径要能打开（file:// 拼字符串会坏）
    from zwyy import 预览 as _览
    import pathlib
    路 = os.path.join(临时, "有 空格", "我 的.zwyy")
    os.makedirs(os.path.dirname(路), exist_ok=True)
    with io.open(路, "w", encoding="utf-8") as f:
        f.write('显示 "你好"\n')
    uri = pathlib.Path(路).resolve().as_uri()
    查("中文空格路径变百分号编码", "%20" in uri and " " not in uri, uri)
    页 = _览.建页(路)
    查("预览页能生成", "我 的" in 页 or "你好" in 页)
    空文件 = os.path.join(临时, "空页.zwyy")
    io.open(空文件, "w", encoding="utf-8").close()
    查("空页有话说", "这一页还是空的" in _览.建页(空文件))
    查("预览子进程按 UTF-8 收", "encoding=" in io.open(
        os.path.join(根, "zwyy", "预览.py"), encoding="utf-8").read())

    # 管道提前关掉：不许把 traceback 甩出来。
    # 不用 `| head`：Windows 的 cmd 没有 head，测试本身会先挂。改成把读端立刻关掉。
    命 = [sys.executable, "-X", "utf8", "-m", "zwyy", "帮助", "儿童"]
    p = subprocess.Popen(命, cwd=根, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, encoding="utf-8", errors="replace")
    p.stdout.close()
    错 = p.stderr.read()
    p.wait()
    查("管道断了不甩 traceback", "Traceback" not in 错 and "OSError" not in 错,
       错[-120:])

    # 查库：中文按两格对齐、多命中要说
    码, 出, 错 = 跑(None, ["查库", "算乘法口诀再写封信"])
    查("多命中会提示还提到谁", "还提到" in 出 and "书信" in 出, 出[:200])
    码, 出, 错 = 跑(None, ["查库"])
    查("库名对齐成一列", "九九表  " in 出, 出[:120])

    shutil.rmtree(临时, ignore_errors=True)

    return 收尾(通过, 失败)


if __name__ == "__main__":
    sys.exit(main())
