# -*- coding: utf-8 -*-
"""幼雅 · 包管理（依赖目录 + 一条命令装包）

一个幼雅项目长这样：

    我的项目\
        主程序.zwyy
        依赖\
            彩色日志\
                包.json
                彩色日志.zwyy

`导入 彩色日志` 会自动去 `依赖\` 里翻，不用改路径、不用配环境变量。

    python 幼雅.py 包 新建 彩色日志     # 在 依赖\ 下生出一个能跑的骨架
    python 幼雅.py 包 安装 https://…/x.zip   # 从网址或本地 zip 装进来
    python 幼雅.py 包 列表
    python 幼雅.py 包 删除 彩色日志
"""

import json
import os
import shutil
import sys
import tempfile
import urllib.request
import zipfile

依赖目录名 = "依赖"
清单名 = "包.json"


def 依赖目录(根=None):
    根 = 根 or os.getcwd()
    return os.path.join(根, 依赖目录名)


def _读清单(目录):
    路径 = os.path.join(目录, 清单名)
    if not os.path.isfile(路径):
        return None
    try:
        with open(路径, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def 列出(根=None):
    根 = 根 or os.getcwd()
    目录 = 依赖目录(根)
    出 = []
    if not os.path.isdir(目录):
        return 出
    for 名 in sorted(os.listdir(目录)):
        子 = os.path.join(目录, 名)
        if not os.path.isdir(子):
            continue
        清单 = _读清单(子) or {}
        出.append({
            "名称": 清单.get("名称", 名),
            "版本": 清单.get("版本", "?"),
            "说明": 清单.get("说明", ""),
            "入口": 清单.get("入口", f"{名}.zwyy"),
        })
    return 出


def 新建(名, 根=None, 版本="0.1.0", 说明="一个幼雅包"):
    根 = 根 or os.getcwd()
    目录 = os.path.join(依赖目录(根), 名)
    if os.path.exists(目录):
        print(f"已经有一个同名包：{目录}")
        return 1
    os.makedirs(目录, exist_ok=True)
    清单 = {"名称": 名, "版本": 版本, "说明": 说明, "入口": f"{名}.zwyy"}
    with open(os.path.join(目录, 清单名), "w", encoding="utf-8", newline="\n") as f:
        json.dump(清单, f, ensure_ascii=False, indent=2)
        f.write("\n")
    源码 = f"""# {名} · 幼雅包
# 这个文件就是包的入口，别的程序 `导入 {名}` 就能用里面的函数。

定义 打招呼（谁：文本）-> 文本：
    返回 “你好，{{谁}}！我来自 {名} 包”

导出 打招呼
"""
    with open(os.path.join(目录, f"{名}.zwyy"), "w", encoding="utf-8", newline="\n") as f:
        f.write(源码)
    print(f"✓ 新建包：{目录}")
    print(f"  入口：{名}.zwyy   清单：{清单名}")
    print(f"  别的程序里写 `导入 {名}` 就能用")
    return 0


def _取压缩包(源):
    """源可以是本地 zip、http(s) 链接；返回 (临时文件路径, 是否要清理)。"""
    if os.path.isfile(源):
        return 源, False
    if 源.startswith(("http://", "https://")):
        临时 = tempfile.mkdtemp(prefix="zy_pkg_")
        目标 = os.path.join(临时, "包.zip")
        print(f"下载 {源} …")
        with urllib.request.urlopen(源, timeout=60) as r, open(目标, "wb") as f:
            shutil.copyfileobj(r, f)
        return 目标, True
    raise FileNotFoundError(f"既不是本地文件也不是网址：{源}")


def 安装(源, 名=None, 根=None):
    根 = 根 or os.getcwd()
    try:
        包路径, 要清理 = _取压缩包(源)
    except (OSError, FileNotFoundError) as e:
        print(f"取不到包：{e}")
        return 1
    if not zipfile.is_zipfile(包路径):
        print(f"这不是 zip 包：{包路径}")
        return 1
    临时 = tempfile.mkdtemp(prefix="zy_unzip_")
    try:
        with zipfile.ZipFile(包路径) as z:
            # 防 zip slip：只解到临时目录里，再整体搬
            for 项 in z.namelist():
                目标 = os.path.normpath(os.path.join(临时, 项))
                if not 目标.startswith(os.path.normpath(临时) + os.sep) and 目标 != os.path.normpath(临时):
                    print(f"包里有可疑路径，拒绝安装：{项}")
                    return 1
            z.extractall(临时)
        # 压缩包里如果只有一层文件夹，就把它当包名
        项们 = [x for x in os.listdir(临时) if not x.startswith(".")]
        源根 = 临时
        if len(项们) == 1 and os.path.isdir(os.path.join(临时, 项们[0])):
            源根 = os.path.join(临时, 项们[0])
            名 = 名 or 项们[0]
        名 = 名 or os.path.splitext(os.path.basename(包路径))[0]
        目标 = os.path.join(依赖目录(根), 名)
        if os.path.exists(目标):
            print(f"已经装过了：{目标}（先 `幼雅 包 删除 {名}` 再来）")
            return 1
        os.makedirs(依赖目录(根), exist_ok=True)
        shutil.copytree(源根, 目标)
        清单 = _读清单(目标)
        if 清单 is None:
            清单 = {"名称": 名, "版本": "?", "说明": "外部安装",
                    "入口": f"{名}.zwyy"}
            with open(os.path.join(目标, 清单名), "w", encoding="utf-8") as f:
                json.dump(清单, f, ensure_ascii=False, indent=2)
        print(f"✓ 已安装 {清单.get('名称', 名)} {清单.get('版本', '?')} → {目标}")
        return 0
    finally:
        shutil.rmtree(临时, ignore_errors=True)
        if 要清理:
            shutil.rmtree(os.path.dirname(包路径), ignore_errors=True)


def 删除(名, 根=None):
    根 = 根 or os.getcwd()
    目录 = os.path.join(依赖目录(根), 名)
    if not os.path.isdir(目录):
        print(f"没装过这个包：{名}")
        return 1
    shutil.rmtree(目录)
    print(f"已删除：{目录}")
    return 0


def 命令包(参数):
    """python 幼雅.py 包 <新建|安装|列表|删除> …"""
    if not 参数:
        print("用法：")
        print("  幼雅 包 新建 <名字>         在 依赖\\ 下生一个骨架包")
        print("  幼雅 包 安装 <zip或网址> [名字]")
        print("  幼雅 包 列表")
        print("  幼雅 包 删除 <名字>")
        return 1
    子 = 参数[0]
    余 = 参数[1:]
    if 子 in ("新建", "生成", "new"):
        if not 余:
            print("用法：幼雅 包 新建 <名字>")
            return 1
        return 新建(余[0])
    if 子 in ("安装", "装", "install"):
        if not 余:
            print("用法：幼雅 包 安装 <zip 文件或网址> [名字]")
            return 1
        return 安装(余[0], 余[1] if len(余) > 1 else None)
    if 子 in ("列表", "list", "ls"):
        包们 = 列出()
        if not 包们:
            print(f"依赖目录里还没有包（{依赖目录()}）")
            print("先 幼雅 包 新建 随便一个名字 试试")
            return 0
        print(f"依赖目录：{依赖目录()}")
        for 项 in 包们:
            print(f"  {项['名称']}  {项['版本']}  {项['说明']}")
        return 0
    if 子 in ("删除", "卸载", "remove", "rm"):
        if not 余:
            print("用法：幼雅 包 删除 <名字>")
            return 1
        return 删除(余[0])
    print(f"不认识的子命令：{子}（新建 / 安装 / 列表 / 删除）")
    return 1
