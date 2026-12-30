"""幼雅包管理（0.12.23 起带版本、带锁、带检查）。

目录长这样：

    依赖/
        单位/
            1.2.0/
                幼雅包.zwyy      ← 清单（幼雅语法，纯数据，不参与编译）
                单位.zwyy        ← 入口，`导入 单位` 找的就是它
                单位.帮助.zwyy   ← 可选，库的帮助
        锁.zwyy                  ← 锁文件，`包 检查` 生成

老布局（0.12.22 及以前）`依赖/单位/单位.zwyy` 照旧能用，一个字节都不用改。
没有 `幼雅包.zwyy` 的项目，行为和今天完全一样。
"""

import json
import os
import re
import shutil
import socket
import tempfile
import urllib.request
import zipfile

依赖目录名 = "依赖"
# 直链下载的上限：一个指向大文件的地址不能把磁盘写满。
包大小上限 = 200 * 1024 * 1024
清单名 = "幼雅包.zwyy"
清单别名们 = ("幼雅包.zwyy", "包.zwyy", "包.json")
锁名 = "锁.zwyy"

字段行 = re.compile(r"^\s*包\s+(\S+)\s*=\s*(.+?)\s*$")
依赖行 = re.compile(r"^\s*依赖\s+(.+?)\s*$")
锁行 = re.compile(r"^\s*锁\s+(\S+)\s*=\s*(\S.*?)\s*$")
算子们 = (">=", "<=", "==", ">", "<", "=", "^", "~")


# ─────────────────────────── 清单读写 ───────────────────────────

def _去引号(s):
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'“”‘’":
        return s[1:-1]
    return s


def 版本键(版本):
    """`1.2.0` → (1,2,0)；`1.2` → (1,2,0)；认不出来 → (0,)。"""
    出 = []
    for 段 in str(版本).strip().lstrip("vV").split("."):
        数字 = ""
        for ch in 段:
            if ch.isdigit():
                数字 += ch
            else:
                break
        出.append(int(数字) if 数字 else 0)
    while len(出) < 3:
        出.append(0)
    return tuple(出[:3])


def 版本文本(键):
    甲, 乙, 丙 = (list(键) + [0, 0, 0])[:3]
    return f"{甲}.{乙}.{丙}"


def 清单路径(目录):
    for 名 in 清单别名们:
        路 = os.path.join(目录, 名)
        if os.path.isfile(路):
            return 路
    return None


def 读清单(目录):
    """返回 dict：名称/版本/说明/入口/依赖[…]，没有清单返回 None（不是错误）。"""
    路 = 清单路径(目录)
    if 路 is None:
        return None
    if 路.endswith(".json"):
        try:
            with open(路, encoding="utf-8") as f:
                原 = json.load(f)
        except (OSError, json.JSONDecodeError):
            return None
        return {
            "名称": 原.get("名称") or 原.get("name") or os.path.basename(os.path.normpath(目录)),
            "版本": 原.get("版本") or 原.get("version") or "0.1.0",
            "说明": 原.get("说明") or 原.get("description") or "",
            "入口": 原.get("入口") or 原.get("entry") or "",
            "校验": 原.get("校验") or 原.get("sha256") or 原.get("checksum") or "",
            "依赖": [],
            "清单": 路,
        }
    出 = {"名称": "", "版本": "0.1.0", "说明": "", "入口": "", "校验": "", "依赖": [], "清单": 路}
    try:
        with open(路, encoding="utf-8") as f:
            行们 = f.read().splitlines()
    except OSError:
        return None
    for 行 in 行们:
        干净 = 行.split("#", 1)[0] if not 行.strip().startswith("#") else ""
        m = 字段行.match(干净)
        if m:
            键, 值 = m.group(1), _去引号(m.group(2))
            if 键 in ("名", "名称", "name"):
                出["名称"] = 值
            elif 键 in ("版本", "version"):
                出["版本"] = 值
            elif 键 in ("说明", "描述", "description"):
                出["说明"] = 值
            elif 键 in ("入口", "entry"):
                出["入口"] = 值
            elif 键 in ("校验", "校验和", "sha256", "checksum"):
                出["校验"] = 值.lstrip("sha256:").strip()
            continue
        m = 依赖行.match(干净)
        if m:
            出["依赖"].append(_解依赖(m.group(1)))
    if not 出["名称"]:
        出["名称"] = os.path.basename(os.path.normpath(目录))
    return 出


def _解依赖(文本):
    """`单位 >= 1.2 < 2` → {"名":"单位","约束":[(">=",(1,2,0)),("<",(2,0,0))]}"""
    文本 = 文本.strip()
    若 = 文本.split()
    if not 若:
        return {"名": "", "约束": [], "本地": True, "路径": ""}
    if 若[0] in ("本地", "路径", "path", "local"):
        return {"名": os.path.basename(os.path.normpath(若[1])) if len(若) > 1 else "",
                "约束": [], "本地": True, "路径": 若[1] if len(若) > 1 else ""}
    名 = 若[0]
    余 = 文本[len(名):].strip()
    约束 = []
    位置 = 0
    while 位置 < len(余):
        while 位置 < len(余) and 余[位置].isspace():
            位置 += 1
        if 位置 >= len(余):
            break
        算 = None
        for 候选 in 算子们:
            if 余.startswith(候选, 位置):
                算 = 候选
                break
        if 算 is None:
            # 裸写版本号 = 精确匹配
            算 = "="
        else:
            位置 += len(算)
        while 位置 < len(余) and 余[位置].isspace():
            位置 += 1
        开头 = 位置
        while 位置 < len(余) and not 余[位置].isspace() and 余[位置] not in "<>=^~":
            位置 += 1
        目标 = 余[开头:位置]
        if 目标:
            约束.append((算, 版本键(目标)))
    if not 约束:
        约束 = [("", (0, 0, 0))]        # 写了名字不给版本 = 随便哪个版本都行
    return {"名": 名, "约束": 约束, "本地": False, "路径": ""}


def 写清单(目录, 名称, 版本="0.1.0", 说明="", 入口="", 依赖=None, 校验=""):
    os.makedirs(目录, exist_ok=True)
    入口 = 入口 or f"{名称}.zwyy"
    行们 = [f"# {名称} · 幼雅包清单",
            f"# 这个文件只是数据，`幼雅 包 检查` 读它；改完跑一遍检查就生效。",
            "",
            f'包 名 = "{名称}"',
            f'包 版本 = "{版本}"']
    if 说明:
        行们.append(f'包 说明 = "{说明}"')
    行们.append(f'包 入口 = "{入口}"')
    if 校验:
        行们.append(f'包 校验 = "sha256:{str(校验).lstrip("sha256:").strip()}"')
    if 依赖:
        行们.append("")
        for 项 in 依赖:
            行们.append("依赖 " + 项 if isinstance(项, str) else "依赖 " + 项["原名"])
    with open(os.path.join(目录, 清单名), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(行们) + "\n")


# ─────────────────────────── 版本约束 ───────────────────────────

def 满足(版本, 约束):
    v = 版本键(版本)
    for 算, 目标 in 约束:
        if 算 == "":
            continue
        if 算 == ">=" and not v >= 目标:
            return False
        if 算 == ">" and not v > 目标:
            return False
        if 算 == "<=" and not v <= 目标:
            return False
        if 算 == "<" and not v < 目标:
            return False
        if 算 in ("=", "==") and not v == 目标:
            return False
        if 算 == "^":
            if not v >= 目标:
                return False
            if 目标[0] > 0 and v[0] != 目标[0]:
                return False
            if 目标[0] == 0 and v[:2] != 目标[:2]:
                return False
        if 算 == "~":
            if not v >= 目标:
                return False
            if v[:2] != 目标[:2]:
                return False
    return True


def 约束文本(约束):
    若 = []
    for 算, 目标 in 约束:
        若.append(("%s %s" % (算, 版本文本(目标))).strip())
    return " ".join(若) if 若 else "任意版本"


# ─────────────────────────── 目录与查找 ───────────────────────────

def 依赖目录(根=None):
    return os.path.join(根 or os.getcwd(), 依赖目录名)


def 已装版本(名字, 根=None):
    """`依赖/名字/` 下所有版本号（不带路径），从高到低。"""
    根目录 = os.path.join(依赖目录(根), 名字)
    if not os.path.isdir(根目录):
        return []
    版本们 = [x for x in os.listdir(根目录)
              if os.path.isdir(os.path.join(根目录, x)) and x[:1].isdigit()]
    版本们.sort(key=版本键, reverse=True)
    return 版本们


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
        版本们 = 已装版本(名, 根)
        if 版本们:
            for v in 版本们:
                清单 = 读清单(os.path.join(子, v)) or {}
                出.append({"名称": 清单.get("名称", 名), "版本": 清单.get("版本", v),
                           "说明": 清单.get("说明", ""),
                           "入口": 清单.get("入口") or f"{名}.zwyy",
                           "目录": os.path.join(子, v), "旧布局": False})
        else:
            清单 = 读清单(子) or {}
            出.append({"名称": 清单.get("名称", 名), "版本": 清单.get("版本", "?"),
                       "说明": 清单.get("说明", ""),
                       "入口": 清单.get("入口") or f"{名}.zwyy",
                       "目录": 子, "旧布局": True})
    return 出


def 读锁(根=None):
    路 = os.path.join(依赖目录(根), 锁名)
    if not os.path.isfile(路):
        return {}
    出 = {}
    try:
        with open(路, encoding="utf-8") as f:
            for 行 in f:
                m = 锁行.match(行.split("#", 1)[0] if not 行.strip().startswith("#") else "")
                if m:
                    出[m.group(1)] = _去引号(m.group(2))
    except OSError:
        return {}
    return 出


def 写锁(映射, 根=None):
    目录 = 依赖目录(根)
    os.makedirs(目录, exist_ok=True)
    行们 = ["# 幼雅 依赖锁 —— `幼雅 包 检查` 生成，别手改。",
            "# 它只记录「检查时实际选中的是哪个版本」，让下次装出来的东西一样。",
            ""]
    for 名 in sorted(映射):
        行们.append(f"锁 {名} = {映射[名]}")
    with open(os.path.join(目录, 锁名), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(行们) + "\n")


# ─────────────────────────── 新建 ───────────────────────────

def 新建(名, 根=None, 版本="0.1.0", 说明="一个幼雅包"):
    根 = 根 or os.getcwd()
    目录 = os.path.join(依赖目录(根), 名, 版本)
    if os.path.exists(目录):
        print(f"已经有一个同名同版本的包：{目录}")
        return 1
    os.makedirs(目录, exist_ok=True)
    写清单(目录, 名, 版本, 说明, f"{名}.zwyy")
    源码 = f"""# {名} · 幼雅包 v{版本}
# 这个文件就是包的入口，别的程序里 `导入 {名}` 就能用里面的东西。

定义 打招呼（谁：文本）-> 文本：
    返回 "你好，{{谁}}！我来自 {名} 包"

导出 打招呼
"""
    with open(os.path.join(目录, f"{名}.zwyy"), "w", encoding="utf-8", newline="\n") as f:
        f.write(源码)
    帮助源码 = f"""# {名} · 帮助（纯数据，不参与编译）
# 一行一个：帮助 名字 = "一句话说明"
# IDE 补全时会把它显示在候选右边，`帮助 {名}` 也能查。

帮助 打招呼 = "输入一个名字，返回一句问候"
"""
    with open(os.path.join(目录, f"{名}.帮助.zwyy"), "w", encoding="utf-8", newline="\n") as f:
        f.write(帮助源码)
    print(f"✓ 新建包：{目录}")
    print(f"  入口 {名}.zwyy   清单 {清单名}   帮助 {名}.帮助.zwyy")
    print(f"  别的程序里写 `导入 {名}` 就能用")
    return 0


# ─────────────────────────── 校验和 ───────────────────────────

清单文件名们 = (清单名,) + tuple(名 for 名 in 清单别名们 if 名 != 清单名)


def 目录指纹(目录):
    """整包指纹：按路径排序，把「相对路径 + 文件字节」逐个喂进 sha256。

    清单文件自己不算进去（否则校验和会引用它自己，永远对不上）。
    """
    import hashlib
    h = hashlib.sha256()
    for 当前, 子, 文件 in os.walk(目录):
        子[:] = sorted(d for d in 子 if d not in (".git", "__pycache__"))
        for 名 in sorted(文件):
            if 名 in 清单文件名们:
                continue
            全 = os.path.join(当前, 名)
            相 = os.path.relpath(全, 目录).replace(os.sep, "/")
            h.update(相.encode("utf-8"))
            with open(全, "rb") as f:
                for 块 in iter(lambda: f.read(1 << 20), b""):
                    h.update(块)
    return "sha256:" + h.hexdigest()


def 算校验(目录):
    """算整包指纹（清单文件本身不计入）。写清单时把这个值填进 校验 字段。"""
    return 目录指纹(目录)


def 核对校验(目录, 清单):
    """返回 (是否通过, 期望, 实际)。清单没有校验字段时一律通过（老包照装）。"""
    期望 = str((清单 or {}).get("校验") or "").strip()
    if not 期望:
        return True, "", ""
    if not 期望.startswith("sha256:"):        # 清单里可能只存了裸的十六进制
        期望 = "sha256:" + 期望.lstrip("sha256:")
    实际 = 目录指纹(目录)
    return 实际 == 期望, 期望, 实际


# ─────────────────────────── 添加 / 安装 ───────────────────────────

def _取压缩包(源):
    if os.path.isfile(源):
        return 源, False
    if 源.startswith(("http://", "https://")):
        临时 = tempfile.mkdtemp(prefix="zy_pkg_")
        目标 = os.path.join(临时, "包.zip")
        print(f"下载 {源} …")
        try:
            _流式下载(源, 目标)
        except (TimeoutError, socket.timeout):
            raise OSError(f"等太久没回应（超过 60 秒）：{源}")
        return 目标, True
    raise FileNotFoundError(f"既不是本地文件也不是网址：{源}")


def _流式下载(源, 目标):
    """边收边写，超 `包大小上限` 就停。0.12.48：超时单独处理，别只报个 timed out。"""
    已下 = 0
    with urllib.request.urlopen(源, timeout=60) as r, open(目标, "wb") as f:
        while True:
            块 = r.read(1 << 20)
            if not 块:
                break
            已下 += len(块)
            if 已下 > 包大小上限:
                raise OSError(f"包太大了（超过 {包大小上限 // (1024 * 1024)}MB），不装了")
            f.write(块)


def 添加(源, 名=None, 根=None):
    根 = 根 or os.getcwd()
    try:
        包路径, 要清理 = _取压缩包(源)
    except (OSError, FileNotFoundError) as e:
        print(f"取不到包：{e}")
        return 1
    临时 = tempfile.mkdtemp(prefix="zy_unzip_")
    try:
        源根 = 包路径 if os.path.isdir(包路径) else None
        if 源根 is None:
            if not zipfile.is_zipfile(包路径):
                print(f"这不是 zip 包也不是目录：{包路径}")
                return 1
            with zipfile.ZipFile(包路径) as z:
                for 项 in z.namelist():
                    目标 = os.path.normpath(os.path.join(临时, 项))
                    根规范 = os.path.normpath(临时)
                    if not (目标 == 根规范 or 目标.startswith(根规范 + os.sep)):
                        print(f"包里有可疑路径，拒绝安装：{项}")
                        return 1
                z.extractall(临时)
            项们 = [x for x in os.listdir(临时) if not x.startswith(".")]
            源根 = 临时
            if len(项们) == 1 and os.path.isdir(os.path.join(临时, 项们[0])):
                源根 = os.path.join(临时, 项们[0])
                名 = 名 or 项们[0]
        else:
            名 = 名 or os.path.basename(os.path.normpath(源根))
        清单 = 读清单(源根)
        通过, 期望, 实际 = 核对校验(源根, 清单)
        if not 通过:
            print("包的内容和清单里的校验和对不上，拒绝安装：")
            print(f"  期望 {期望}")
            print(f"  实际 {实际}")
            print("  （要么包被人改过，要么清单里的校验和是旧的；确认无误再重打一次包）")
            return 1
        名字 = 名 or (清单 or {}).get("名称") or os.path.splitext(os.path.basename(包路径))[0]
        版本 = (清单 or {}).get("版本") or "0.1.0"
        目标 = os.path.join(依赖目录(根), 名字, 版本)
        if os.path.exists(目标):
            print(f"已经装过 {名字} {版本} 了：{目标}")
            print(f"  （要重装先 `幼雅 包 删除 {名字} {版本}`）")
            return 1
        os.makedirs(os.path.dirname(目标), exist_ok=True)
        if os.path.abspath(源根) == os.path.abspath(目标):
            打印 = f"✓ 已经在位：{目标}"
            print(打印)
            return 0
        shutil.copytree(源根, 目标)
        if 读清单(目标) is None:
            写清单(目标, 名字, 版本, "外部安装（原来没有清单，自动补了一个）", f"{名字}.zwyy")
        print(f"✓ 已装 {名字} {版本} → {目标}")
        return 0
    finally:
        shutil.rmtree(临时, ignore_errors=True)
        if 要清理:
            shutil.rmtree(os.path.dirname(包路径), ignore_errors=True)


安装 = 添加


def 删除(名, 版本=None, 根=None):
    根 = 根 or os.getcwd()
    根目录 = os.path.join(依赖目录(根), 名)
    if not os.path.isdir(根目录):
        print(f"没装过这个包：{名}")
        return 1
    if 版本:
        目标 = os.path.join(根目录, 版本)
        if not os.path.isdir(目标):
            print(f"{名} 没有 {版本} 这个版本，现有：" + ("、".join(已装版本(名, 根)) or "无"))
            return 1
        shutil.rmtree(目标)
        print(f"已删除：{目标}")
    else:
        shutil.rmtree(根目录)
        print(f"已删除：{根目录}")
    锁 = 读锁(根)
    if 名 in 锁:
        锁.pop(名)
        写锁(锁, 根)
        print("  锁文件里也去掉了它")
    return 0


# ─────────────────────────── 检查 ───────────────────────────

def 检查(根=None, 静=False):
    """校验：清单写对了没、依赖能不能凑齐、锁要不要更新。返回 0/1。"""
    根 = 根 or os.getcwd()
    问题 = []
    提示 = []
    项目清单 = 读清单(根)
    需求 = {}                     # 名字 → [(约束, 出自哪)]
    if 项目清单:
        if not 项目清单["名称"]:
            问题.append("项目清单缺 `包 名 = \"…\"`")
        if 项目清单["入口"] and not os.path.isfile(os.path.join(根, 项目清单["入口"])):
            问题.append(f"清单写的入口 `{项目清单['入口']}` 找不到文件")
        for 项 in 项目清单["依赖"]:
            if 项["本地"]:
                if not os.path.isdir(os.path.join(根, 项["路径"])):
                    问题.append(f"本地依赖 `{项['路径']}` 目录不存在")
                continue
            需求.setdefault(项["名"], []).append((项["约束"], 清单名))

    for 项 in 列出(根):
        清单 = 读清单(项["目录"])
        if 清单 is None:
            if not 项["旧布局"]:
                问题.append(f"{项['名称']} {项['版本']} 缺清单 {清单名}")
            continue
        if not os.path.isfile(os.path.join(项["目录"], 清单.get("入口") or f"{项['名称']}.zwyy")):
            问题.append(f"{项['名称']} {项['版本']} 的入口文件不在"
                        f"（清单写的是 `{清单.get('入口') or 项['名称'] + '.zwyy'}`）")
        for 子 in 清单["依赖"]:
            if 子["本地"]:
                本地 = os.path.normpath(os.path.join(项["目录"], 子["路径"]))
                if not os.path.isdir(本地):
                    问题.append(f"{项['名称']} 的本地依赖 `{子['路径']}` 不存在")
                continue
            需求.setdefault(子["名"], []).append((子["约束"], f"{项['名称']} {项['版本']}"))

    选中 = {}
    for 名 in sorted(需求):
        版本们 = 已装版本(名, 根)
        全部约束 = []
        for 约束, 来自 in 需求[名]:
            全部约束.extend(约束)
        合格 = [v for v in 版本们 if 满足(v, 全部约束)]
        if not 版本们:
            问题.append(f"缺包：`{名}`（{约束文本(全部约束)}）需要装一下")
            continue
        if not 合格:
            谁 = "；".join(f"{来源} 要 {约束文本(约束)}" for 约束, 来源 in 需求[名])
            问题.append(f"版本对不上：`{名}` 装的是 {'、'.join(版本们)}，但 {谁}")
            continue
        选中[名] = 合格[0]
        if len(合格) > 1:
            提示.append(f"`{名}` 有 {len(合格)} 个版本都满足，选了最高的 {合格[0]}")

    旧锁 = 读锁(根)
    变动 = {k: v for k, v in 选中.items() if 旧锁.get(k) != v}
    if not 静:
        print(f"检查目录：{根}")
        if 项目清单:
            print(f"  清单：{清单名}   {项目清单['名称']} {项目清单['版本']}")
        else:
            print(f"  清单：没有（项目根没有 {清单名}，那就只检查依赖目录）")
        if 选中:
            for 名 in sorted(选中):
                print(f"  ✓ {名} {选中[名]}")
        else:
            print("  依赖：没有需要解析的")
        for 句 in 提示:
            print(f"  · {句}")
        if 问题:
            print(f"\n发现 {len(问题)} 个问题：")
            for 句 in 问题:
                print(f"  ✗ {句}")
            print("\n一条一条改完再跑 `幼雅 包 检查`；改对了这里就全打勾。")
            return 1
        print("\n全部对得上。")
        if 变动:
            写锁(选中, 根)
            print(f"锁文件已更新（{len(变动)} 项变动）→ {os.path.join(依赖目录(根), 锁名)}")
        elif not os.path.isfile(os.path.join(依赖目录(根), 锁名)):
            写锁(选中, 根)
            print(f"锁文件已生成 → {os.path.join(依赖目录(根), 锁名)}")
    return 0 if not 问题 else 1


# ─────────────────────────── 命令行 ───────────────────────────

def 命令包(参数):
    if not 参数:
        print("用法：")
        print("  幼雅 包 新建 <名字> [版本]        在 依赖/ 下生一个骨架包")
        print("  幼雅 包 添加 <目录|zip|网址> [名] 装进 依赖/<名>/<版本>/")
        print("  幼雅 包 列表                     看装了什么")
        print("  幼雅 包 检查                     查清单、查依赖、写锁")
        print("  幼雅 包 删除 <名字> [版本]        删掉")
        return 1
    子 = 参数[0]
    余 = 参数[1:]
    if 子 in ("新建", "生成", "new"):
        if not 余:
            print("用法：幼雅 包 新建 <名字> [版本]")
            return 1
        return 新建(余[0], None, 余[1] if len(余) > 1 else "0.1.0")
    if 子 in ("添加", "安装", "装", "add", "install"):
        if not 余:
            print("用法：幼雅 包 添加 <目录 / zip 文件 / 网址> [名字]")
            return 1
        return 添加(余[0], 余[1] if len(余) > 1 else None)
    if 子 in ("列表", "list", "ls"):
        包们 = 列出()
        if not 包们:
            print(f"依赖目录里还没有包（{依赖目录()}）")
            print("先 `幼雅 包 新建 随便一个名字` 试试")
            return 0
        print(f"依赖目录：{依赖目录()}")
        锁 = 读锁()
        for 项 in 包们:
            钉 = "  ← 锁" if 锁.get(项["名称"]) == 项["版本"] else ""
            旧 = "  （老布局，无版本目录）" if 项["旧布局"] else ""
            print(f"  {项['名称']}  {项['版本']}  {项['说明']}{钉}{旧}")
        return 0
    if 子 in ("检查", "check", "verify"):
        return 检查()
    if 子 in ("删除", "卸载", "remove", "rm"):
        if not 余:
            print("用法：幼雅 包 删除 <名字> [版本]")
            return 1
        return 删除(余[0], 余[1] if len(余) > 1 else None)
    print(f"不认识的子命令：{子}（新建 / 添加 / 列表 / 检查 / 删除）")
    return 1
