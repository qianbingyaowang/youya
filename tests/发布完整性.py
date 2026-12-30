# -*- coding: utf-8 -*-
"""0.12.49 新增：发版这一环会不会「安静地坏掉」。

一个真实回归（GPT 第四轮指出，本地核对成立）：0.12.48 那版站点生成出来，
llms.txt 里写着「本版没记 commit，没生成固定快照」——上一轮刚建立起来的
「每版一个永久地址」当场作废。读者手里那份 `/code/` 可能已经被缓存成旧内容，
而全树指纹又不能反查，于是没有任何办法确认「我读的是不是你改的这一份」。

这一条比任何代码 bug 都严重：评审评在一份过期文件上，后面全白做。
而且它坏得极其安静——页面照常生成，内容照常更新，只有一行小字写着「未记录」。

所以这里钉四件事：
1. 生成器拿不到 commit、又没显式 `--按指纹` 时必须**失败**，不许生成「没有固定快照」的页面；
2. `--按指纹` 时固定快照地址真实存在，且目录名就是全树指纹；
3. `指纹.txt` 里记的 all.txt sha256 与磁盘上的 all.txt 一致（这才叫能核对）；
4. 类型系统里 `实例<猫>` 不再显示成「实例」，文件流的 行们/全部 语义不变。

作者：青瓷听雨（用户要求，2026-12-30）
"""
import hashlib
import os
import re
import subprocess
import sys
import tempfile

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

from zwyy.类型检查 import 实例型, 整数, 或型, 文本, _描述   # noqa: E402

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


生成器 = os.path.join(根, "tools", "生成代码站.py")
PY = sys.executable


def 跑生成器(参数, 超时=300):
    return subprocess.run([PY, "-X", "utf8", 生成器, *参数], cwd=根,
                          capture_output=True, text=True, timeout=超时)


def 测生成器():
    """没 commit 又不 --按指纹 → 必须非 0；--按指纹 → 必须给出可核对的固定快照。"""
    # 用一个只有三个文件的小基线，别每次扫全树
    临时 = tempfile.mkdtemp(prefix="zwyy_pub_")
    基线 = os.path.join(临时, "src")
    os.makedirs(os.path.join(基线, "zwyy"))
    with open(os.path.join(基线, "a.py"), "w", encoding="utf-8", newline="\n") as f:
        f.write("print('甲')\n")
    with open(os.path.join(基线, "zwyy", "b.py"), "w", encoding="utf-8", newline="\n") as f:
        f.write("print('乙')\n")

    出1 = os.path.join(临时, "out1")
    r1 = 跑生成器([出1, "--版本", "0.12.49", "--基线", 基线])
    检查("没有 commit 也没 --按指纹：生成器失败（不再生成「没固定快照」的页面）",
         r1.returncode != 0, f"returncode={r1.returncode}\n{r1.stdout[-400:]}")
    检查("失败时报错说清了为什么、以及两条出路",
         ("固定快照" in (r1.stderr + r1.stdout)) and ("--按指纹" in (r1.stderr + r1.stdout)),
         r1.stderr[-400:])
    检查("失败时不产出站点目录（不留半成品给人误用）",
         not os.path.exists(os.path.join(出1, "index.html")))

    出2 = os.path.join(临时, "out2")
    r2 = 跑生成器([出2, "--版本", "0.12.49", "--基线", 基线, "--按指纹"])
    检查("--按指纹：生成成功", r2.returncode == 0, r2.stderr[-400:])
    if r2.returncode != 0:
        return 临时

    llms = open(os.path.join(出2, "llms.txt"), encoding="utf-8").read()
    指纹表 = os.path.join(出2, "指纹.txt")
    检查("指纹.txt 生成了", os.path.exists(指纹表))
    if not os.path.exists(指纹表):
        return 临时
    指纹文 = open(指纹表, encoding="utf-8").read()

    指纹 = re.search(r"全树指纹：([0-9a-f]{16})", 指纹文)
    检查("指纹.txt 里有全树指纹", bool(指纹), 指纹文[:200])
    检查("llms.txt 里有真实的固定快照地址（/code/v/<指纹>/），不是「没生成固定快照」",
         bool(指纹) and f"/code/v/{指纹.group(1)}/" in llms
         and "没生成固定快照" not in llms,
         llms[:600])
    检查("llms.txt 不再写「对应仓库提交：未记录」这种空壳",
         "未记录" not in llms, llms[:600])

    真摘要 = hashlib.sha256(open(os.path.join(出2, "all.txt"), "rb").read()).hexdigest()
    检查("指纹.txt 里 all.txt 的 sha256 与磁盘上的 all.txt 一致（读者真能核对）",
         f"all.txt sha256：{真摘要}" in 指纹文, 指纹文[:300])

    # 指纹.txt 写的算法必须是「别人照着能算出同一个数」的算法，不能只是本机能验
    if 指纹:
        行们 = []
        for 目, 子, 文件们 in os.walk(os.path.join(出2, "raw")):
            子[:] = sorted(d for d in 子 if not d.startswith(".git"))
            for 名 in sorted(文件们):
                全 = os.path.join(目, 名)
                相 = os.path.relpath(全, os.path.join(出2, "raw")).replace(os.sep, "/")
                行们.append((相, hashlib.sha256(open(全, "rb").read()).hexdigest()[:16]))
        行们.sort(key=lambda x: x[0])
        复算 = hashlib.sha256("".join(f"{a} {b}\n" for a, b in 行们).encode()).hexdigest()[:16]
        检查("按 指纹.txt 里写的算法独立复算，得到的指纹与它自称的一致",
             复算 == 指纹.group(1), f"复算={复算} 自称={指纹.group(1)}")

    # 首页与纯文本也不许残留空壳
    for 名 in ("index.html", "all.txt"):
        文 = open(os.path.join(出2, 名), encoding="utf-8", errors="replace").read()
        检查(f"{名} 里没有「<commit>」这类占位符", "<commit>" not in 文 and "<sha>" not in 文)
        检查(f"{名} 里给出了同一个固定快照地址",
              bool(指纹) and f"v/{指纹.group(1)}/" in 文)
    return 临时


def 测类型显示():
    检查("实例型 带类名：实例<猫>", _描述(实例型("猫")) == "实例<猫>", _描述(实例型("猫")))
    检查("两个不同类不再显示成同一个词",
         _描述(实例型("猫")) != _描述(实例型("狗")),
         _描述(实例型("猫")) + " / " + _描述(实例型("狗")))
    或 = 或型(实例型("猫"), 实例型("猫"), 整数)
    件 = sorted(_描述(t) for t in 或.参数)
    检查("或型 去重有效：重复的实例只留一个", 件 == ["实例<猫>", "整数"], str(件))
    长 = 或型(*([整数, 文本] * 200))
    检查("或型 大量重复不炸、仍然只有两个", len(长.参数) == 2, str(len(长.参数)))


def 测文件流():
    临时 = tempfile.mkdtemp(prefix="zwyy_stream_")
    路 = os.path.join(临时, "样本.txt")
    原 = "a\n\nb\n\n\n"
    with open(路, "w", encoding="utf-8", newline="") as f:
        f.write(原)

    from zwyy.内置 import 读流对象
    流 = 读流对象(路)
    行1 = 流.行们()
    行2 = 流.行们()
    检查("行们 读两次结果一样", 行1 == 行2, f"{行1} vs {行2}")
    检查("行们 与 str.splitlines() 完全一致（含中间空行）", 行1 == 原.splitlines(), str(行1))
    检查("行数 与行列表长度一致", 流.行数() == len(原.splitlines()))
    检查("只看行时不额外留一整份原文（内存里不留原串）", 流.内容 is None, str(流.内容))
    检查("全部() 仍返回逐字节原文（连续空行与末尾换行都不许丢）", 流.全部() == 原, repr(流.全部()))
    流.关闭()
    检查("关闭后行们 报错", _抛(流.行们), "")


def _抛(函数):
    try:
        函数()
        return False
    except Exception:
        return True


if __name__ == "__main__":
    临时们 = []
    try:
        临时们.append(测生成器())
    except Exception as 错对象:
        检查("测生成器 本身跑通", False, f"{type(错对象).__name__}: {错对象}")
    try:
        测类型显示()
    except Exception as 错对象:
        检查("测类型显示 本身跑通", False, f"{type(错对象).__name__}: {错对象}")
    try:
        测文件流()
    except Exception as 错对象:
        检查("测文件流 本身跑通", False, f"{type(错对象).__name__}: {错对象}")
    import shutil
    for 目 in 临时们:
        shutil.rmtree(目, ignore_errors=True)
    print(f"\n发布完整性与类型显示：{对} 过 / {错} 挂")
    sys.exit(0 if 错 == 0 else 1)
