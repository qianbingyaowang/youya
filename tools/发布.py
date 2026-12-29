# -*- coding: utf-8 -*-
"""一键发版：升版本号 → 变更日志骨架 → 全量回归 → 同步包 →（便携包）。

用法：
    python tools/发布.py 0.12.38 "配置门槛归零：便携免安装版"      # 正经发版
    python tools/发布.py 0.12.38 "…" --只看                       # 只打印会做什么
    python tools/发布.py 0.12.38 "…" --快                         # 跳过便携包
    python tools/发布.py 0.12.38 "…" --不回归                     # 跳过测试（不建议）

它做的事（顺序固定，每一步都打印）：
    1. 校验版本号：只许前进一位（0.12.37 → 0.12.38，不能跳 0.13.0 或 0.12.39）
    2. 备份要被改的五个文件到 _备份/发布_<旧版>_<时间>/
    3. 改四处版本口径 + 变更日志顶部插 0.12.38 条目（新增/修正/验证 三段留空给你填）
    4. 全量回归（8 项），有失败就不打同步包，直接把失败摘要摆出来
    5. 打同步包 输出/同步/youya-sync.zip（给云主机用）
    6. 打便携包 输出/幼雅-便携版-<版本>.zip（--快 可跳过）
    7. 打印关键文件 MD5 和「下一步」

上传和云机解压仍归调度它的那位（我这里没有外网通道），所以最后一步是打印清单。
"""
import argparse
import datetime
import hashlib
import os
import re
import shutil
import subprocess
import sys
import zipfile

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
解释器 = sys.executable

要改的 = [
    ("zwyy/__init__.py", "版本号"),
    ("先看我.txt", "首行版本"),
    ("文档/AI知识包.md", "知识包版本行"),
    ("README.md", "README 当前版本"),
    ("文档/变更日志.md", "变更日志"),
]

回归 = [
    ("核心测试", ["tests/跑测试.py"]),
    ("帮助示例", ["tests/检查帮助示例.py"]),
    ("帮助对照", ["tests/对照帮助输出.py"]),
    ("库自检", ["tests/库自检.py", "--离线"]),
    ("库帮助", ["tools/检查库帮助.py", "--严"]),
    ("教程示例", ["tools/检查教程示例.py"]),
    ("速查示例", ["tools/检查速查示例.py"]),
    ("知识包", ["tools/检查知识包.py"]),
    ("文档API", ["tools/检查文档API.py"]),
    ("成熟度登记", ["tools/生成成熟度表.py", "--查"]),
]

树外 = {"输出", "_备份", ".git", "__pycache__", ".vscode", ".idea"}
后缀外 = {".c", ".exe", ".pyc", ".pyo", ".zip", ".bin", ".log"}
关键文件 = ["zwyy/环境.py", "zwyy/cli.py", "zwyy/帮助_扩展.py", "IDE/幼雅IDE.pyw",
            "文档/变更日志.md", "文档/配置与排错.md", "README.md"]


def 读(相对):
    with open(os.path.join(根, 相对), encoding="utf-8") as f:
        return f.read()


def 写(相对, 文):
    全 = os.path.join(根, 相对)
    os.makedirs(os.path.dirname(全), exist_ok=True)
    with open(全, "w", encoding="utf-8", newline="") as f:
        f.write(文)


def 当前版本():
    m = re.search(r"^版本\s*=\s*[\"']([^\"']+)[\"']", 读("zwyy/__init__.py"), re.M)
    return m.group(1) if m else "0.0.0"


def 版本元组(文):
    return tuple(int(x) for x in re.findall(r"\d+", 文)[:3])


def 检查版本(旧, 新):
    try:
        a, b = 版本元组(旧), 版本元组(新)
    except ValueError:
        return f"版本号得是 0.12.38 这种样子，收到的是 {新}"
    if len(b) != 3:
        return f"版本号要三段：{新}"
    if b <= a:
        return f"{新} 不比现在（{旧}）大"
    差 = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    if 差[0] > 0 or 差[1] > 1 or 差[2] > 1 or (差[1] == 1 and 差[2] != 0):
        return (f"{旧} → {新} 一次跨太多了。规矩是一次只前进一位："
                f"下一个小版本是 {a[0]}.{a[1]}.{a[2] + 1}")
    return ""


def 备份(旧):
    时间 = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    到 = os.path.join(根, "_备份", f"发布_{旧}_{时间}")
    os.makedirs(到, exist_ok=True)
    for 相对, _ in 要改的:
        全 = os.path.join(根, 相对)
        if os.path.exists(全):
            目标 = os.path.join(到, 相对.replace("/", os.sep))
            os.makedirs(os.path.dirname(目标), exist_ok=True)
            shutil.copy2(全, 目标)
    print(f"   备份到 {到}")
    return 到


def 改四处(旧, 新):
    改过 = 0
    t = 读("zwyy/__init__.py")
    新_t, n = re.subn(r"(^版本\s*=\s*[\"'])" + re.escape(旧), r"\g<1>" + 新, t, flags=re.M)
    if n:
        写("zwyy/__init__.py", 新_t)
        改过 += 1

    t = 读("先看我.txt")
    行们 = t.split("\n")
    if 行们 and 旧 in 行们[0]:
        行们[0] = 行们[0].replace(旧, 新)
        写("先看我.txt", "\n".join(行们))
        改过 += 1

    for 相对 in ("文档/AI知识包.md", "README.md"):
        t = 读(相对)
        if 旧 in t:
            写(相对, t.replace(旧, 新))
            改过 += 1

    # 0.12.39 起 pyproject.toml 里也有版本号，别让它跟主版本脱节
    if os.path.exists(os.path.join(根, "pyproject.toml")):
        t = 读("pyproject.toml")
        新_t, n = re.subn(r'(^version\s*=\s*")' + re.escape(旧) + r'(")',
                          r"\g<1>" + 新 + r"\g<2>", t, flags=re.M)
        if n:
            写("pyproject.toml", 新_t)
            改过 += 1
    print(f"   版本口径改了 {改过} 处")
    return 改过


def 写日志(旧, 新, 主题):
    t = 读("文档/变更日志.md")
    if f"## {新}（" in t:
        print(f"   变更日志里已经有 {新}，没重复插")
        return
    日期 = datetime.date.today().strftime("%Y-%m-%d")
    条目 = (f"## {新}（{日期}）\n\n主题：**{主题}**\n\n"
            "### 新增\n\n- （待补）\n\n"
            "### 修正\n\n- （待补）\n\n"
            "### 验证\n\n- （待补）\n\n")
    写("文档/变更日志.md", 条目 + t)
    print(f"   变更日志顶部插入 {新} 骨架（三段待填）")


def 跑(cmd):
    r = subprocess.run([解释器, "-X", "utf8", *cmd], cwd=根,
                       capture_output=True, text=True, errors="replace")
    尾巴 = [x for x in (r.stdout or "").strip().splitlines() if x.strip()]
    return r.returncode, (尾巴[-1] if 尾巴 else (r.stderr or "").strip()[-160:])


def 回归全跑():
    失败 = []
    for 名, cmd in 回归:
        print(f"   {名:<6} …", end="", flush=True)
        段, 尾 = 跑(cmd)
        好 = 段 == 0
        print(f" {'OK' if 好 else '失败了'}  {尾[:80]}")
        if not 好:
            失败.append((名, 尾))
    return 失败


def 打同步包(版):
    到 = os.path.join(根, "输出", "同步")
    os.makedirs(到, exist_ok=True)
    包 = os.path.join(到, "youya-sync.zip")
    if os.path.exists(包):
        os.remove(包)
    最新包 = None
    for 当前, 目录们, 文件们 in os.walk(根):
        相对 = os.path.relpath(当前, 根)
        目录们[:] = [d for d in 目录们 if d not in 树外]
        for f in 文件们:
            后 = os.path.splitext(f)[1].lower()
            相对路径 = os.path.join(相对, f) if 相对 != "." else f
            if 相对路径.split(os.sep)[0] == "输出":
                continue
            if 后 == ".zip":
                if 最新包 is None or os.path.getmtime(os.path.join(当前, f)) > \
                        os.path.getmtime(最新包):
                    最新包 = os.path.join(当前, f)
    件数 = 0
    with zipfile.ZipFile(包, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for 当前, 目录们, 文件们 in os.walk(根):
            相对 = os.path.relpath(当前, 根)
            目录们[:] = [d for d in 目录们 if d not in 树外]
            for f in 文件们:
                后 = os.path.splitext(f)[1].lower()
                相对路径 = os.path.join(相对, f) if 相对 != "." else f
                if 相对路径.split(os.sep)[0] == "输出":
                    continue
                if 后 in 后缀外:
                    continue
                z.write(os.path.join(当前, f), 相对路径)
                件数 += 1
        if 最新包:
            z.write(最新包, os.path.relpath(最新包, 根))
            件数 += 1
    print(f"   同步包：{件数} 个文件，{os.path.getsize(包) / 1048576:.2f} MB"
          f"  →  {os.path.relpath(包, 根)}")
    return 包


def md5(相对):
    with open(os.path.join(根, 相对), "rb") as f:
        return hashlib.md5(f.read()).hexdigest()[:8]


def 主():
    ap = argparse.ArgumentParser()
    ap.add_argument("版本")
    ap.add_argument("主题", nargs="?", default="（这次没写主题）")
    ap.add_argument("--只看", action="store_true")
    ap.add_argument("--快", action="store_true")
    ap.add_argument("--不回归", action="store_true")
    a = ap.parse_args()

    旧 = 当前版本()
    错 = 检查版本(旧, a.版本)
    if 错:
        print("不行：" + 错)
        return 2

    print(f"发版 {旧} → {a.版本}    主题：{a.主题}")
    print("1) 校验版本号  OK")
    print(f"2) 备份将被改动的文件")
    if a.只看:
        print("   （--只看：不真的动文件）")
    else:
        备份(旧)
    print("3) 改版本口径 + 变更日志")
    if a.只看:
        print("   （--只看：略过）")
    else:
        改四处(旧, a.版本)
        写日志(旧, a.版本, a.主题)

    失败 = []
    if a.不回归:
        print("4) 回归：被 --不回归 跳过（不建议）")
    else:
        print("4) 全量回归")
        失败 = 回归全跑()

    if 失败:
        print("\n有回归没过，同步包先不打。失败摘要：")
        for 名, 尾 in 失败:
            print(f"  · {名}：{尾}")
        return 1

    if a.只看:
        print("5) 同步包（--只看：略过）")
        print("6) 便携包（--只看：略过）")
        return 0

    print("5) 打同步包")
    打同步包(a.版本)
    if a.快:
        print("6) 便携包：--快，跳过")
    else:
        print("6) 打便携包（自带 Python，可能要两分钟）")
        段, 尾 = 跑(["tools/做便携版.py"])
        print("   " + ("OK  " if 段 == 0 else "失败了  ") + 尾[:90])

    print("\n7) 关键文件 MD5（发完拿这个和云主机比）")
    for 相对 in 关键文件:
        if os.path.exists(os.path.join(根, 相对)):
            print(f"   {md5(相对)}  {相对}")
    print("\n下一步：")
    print("   · 上传 输出/同步/youya-sync.zip → 云主机 curl 下载 + 解压覆盖 + md5sum 对照")
    print("   · 便携包 输出/幼雅-便携版-%s.zip 自己留一份，发给别人时用" % a.版本)
    print("   · 变更日志的三段（新增/修正/验证）现在还空着，别忘填")
    return 0


if __name__ == "__main__":
    sys.exit(主())
