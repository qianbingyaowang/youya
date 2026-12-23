# -*- coding: utf-8 -*-
"""幼雅 · 发行打包（图标 + 版本信息）

    python 幼雅.py 打包 主程序.zwyy --名称 记账本 --版本 1.2.0 --图标 图标.ico

Windows 上生成的是「双击就带走」的 exe：

- 资源管理器里看到的是**你给的图标**，不是 gcc 的默认图标；
- 右键「属性 → 详细信息」里能看到 产品名称 / 文件版本 / 公司 / 说明；
- 版本信息写进 PE 资源，杀软和安装包工具都认。

实现路线：生成 `.rc` → `windres` 编成 `.o` → 和幼雅生成的 C 一起交给 gcc 链接。
Linux 上没有 PE 资源这一套，只做普通构建（图标忽略，会明确告诉你）。
"""

import os
import subprocess
import sys

from .错误 import 幼雅错误


def _ascii工作目录():
    """给 windres 用的纯 ASCII 临时目录（中文路径它读不了）。

    先试 D 盘，再试系统盘；都不行就退回到系统临时目录。
    """
    import tempfile
    候选 = []
    for 盘 in ("D:\\", os.environ.get("SystemDrive", "C:") + "\\"):
        if os.path.isdir(盘):
            候选.append(os.path.join(盘, "zy_pack_tmp"))
    for 根 in 候选:
        try:
            os.makedirs(根, exist_ok=True)
            return tempfile.mkdtemp(prefix="p_", dir=根)
        except OSError:
            continue
    return tempfile.mkdtemp(prefix="zy_pack_")


def _找工具(名):
    from .后端C import 找编译器
    gcc = 找编译器()
    if gcc is None:
        return None
    if os.name != "nt":
        return None
    for 候选 in (os.path.join(os.path.dirname(gcc), 名 + ".exe"),
                 os.path.join(os.path.dirname(gcc), 名)):
        if os.path.isfile(候选):
            return 候选
    旁边 = os.path.join(os.path.dirname(gcc), "..", "bin", 名 + ".exe")
    if os.path.isfile(旁边):
        return os.path.abspath(旁边)
    return None


def _转版本号(文本):
    段 = []
    for 块 in str(文本).split("."):
        try:
            段.append(int(块))
        except ValueError:
            段.append(0)
    while len(段) < 4:
        段.append(0)
    return 段[:4]


def _写资源脚本(rc路径, 名称, 版本, 公司, 说明, 图标=None, 版权=None, 语言="0x0804"):
    版 = _转版本号(版本)
    逗号版 = ",".join(str(x) for x in 版)
    行们 = []
    # 语言要显式写：不给的话 windres 默认按 0x0409（英文）存，
    # 而这里 Translation 写的是 0x0804（简体中文），两边对不上，
    # 资源管理器「详细信息」就会一片空白。
    行们.append("LANGUAGE 4, 2")     # 4 = 中文，2 = 简体
    if 图标 and os.path.isfile(图标):
        绝对 = os.path.abspath(图标).replace("\\", "\\\\")
        行们.append(f'1 ICON "{绝对}"')
    语言值 = int(语言, 16) if isinstance(语言, str) else int(语言)
    # StringFileInfo 的块名必须是「语言 4 位十六进制 + 代码页 4 位十六进制」，
    # 写错（比如直接写 "0x0804"）Windows 就一个字符串都读不出来。
    块名 = f"{语言值:04x}{1200:04x}"
    行们.append("""
1 VERSIONINFO
FILEVERSION %s
PRODUCTVERSION %s
FILEFLAGSMASK 0x3fL
FILEFLAGS 0x0L
FILEOS 0x40004L
FILETYPE 0x1L
FILESUBTYPE 0x0L
BEGIN
    BLOCK "StringFileInfo"
    BEGIN
        BLOCK "%s"
        BEGIN
            VALUE "CompanyName", "%s"
            VALUE "FileDescription", "%s"
            VALUE "FileVersion", "%s"
            VALUE "InternalName", "%s"
            VALUE "OriginalFilename", "%s.exe"
            VALUE "ProductName", "%s"
            VALUE "ProductVersion", "%s"
            VALUE "LegalCopyright", "%s"
        END
    END
    BLOCK "VarFileInfo"
    BEGIN
        VALUE "Translation", 0x%04x, 1200
    END
END
""".strip("\n") % (逗号版, 逗号版, 块名,
                   公司, 说明, 版本, 名称, 名称, 名称, 版本,
                   版权 or f"© {公司}", 语言值))
    内容 = "\n".join(行们) + "\n"
    # 关键：windres 这里是按 ANSI（简体中文机器上是 GBK）读 rc 的。
    # 写 UTF-8 它不会报错，只会把汉字悄悄存成空串，所以这里必须写 GBK。
    try:
        with open(rc路径, "w", encoding="gbk", newline="\r\n") as f:
            f.write(内容)
    except UnicodeEncodeError:
        with open(rc路径, "w", encoding="gbk", errors="replace",
                  newline="\r\n") as f:
            f.write(内容)
    return rc路径


def 命令打包(路径, 参数=None):
    from .语法 import 解析
    from .类型检查 import 检查
    from .模块合并 import 合并
    from .后端C import 构建, 后端不支持
    from .cli import 设置语言头, _读文件, _报错, _打印类型错误, 版本 as 引擎版本
    import tempfile

    参数 = list(参数 or [])

    def 取值(键, 默认=None):
        if 键 in 参数:
            i = 参数.index(键)
            if i + 1 < len(参数):
                return 参数[i + 1]
        return 默认

    设置语言头(f"幼雅 {引擎版本}")
    名称 = 取值("--名称") or os.path.splitext(os.path.basename(路径))[0]
    版本 = 取值("--版本", "1.0.0")
    公司 = 取值("--公司", "")
    说明 = 取值("--说明", f"用幼雅写的 {名称}")
    图标 = 取值("--图标")
    版权 = 取值("--版权")
    输出 = 取值("--输出")
    无控制台 = "--窗口" in 参数 or "--无控制台" in 参数

    if os.name != "nt":
        print("提示：图标和版本信息是 Windows 的 PE 资源，Linux 下只做普通构建")
    if 图标 and not os.path.isfile(图标):
        print(f"图标文件不存在：{图标}")
        return 1
    if 图标 and not 图标.lower().endswith(".ico"):
        print("提示：Windows 图标要用 .ico（png 得先转）")

    源码 = _读文件(路径)
    try:
        树, 提示 = 解析(源码, 路径)
        合并(树, 路径)
    except 幼雅错误 as e:
        _报错(e)
        return 1
    错误 = 检查(树, 路径, 源码)
    if 错误:
        sys.stderr.write(f"幼雅 类型错误 · {路径}（{len(错误)} 个问题）\n\n")
        _打印类型错误(错误)
        return 1

    资源 = None
    if os.name == "nt" and (图标 or 版本):
        风 = _找工具("windres")
        if 风 is None:
            print("找不到 windres（gcc 同目录），图标和版本信息这一步跳过")
        else:
            # windres 用的是 ANSI 文件接口，路径里有汉字（图标名、临时目录）就会
            # `can't open icon file … Invalid argument`。所以在纯 ASCII 的
            # 目录里做这件事，图标先复制成 ASCII 名字。
            临时 = _ascii工作目录()
            rc = os.path.join(临时, "res.rc")
            ob = os.path.join(临时, "res.o")
            图复制 = None
            if 图标:
                图复制 = os.path.join(临时, "app.ico")
                with open(图标, "rb") as 源, open(图复制, "wb") as 去:
                    去.write(源.read())
            _写资源脚本(rc, 名称, 版本, 公司, 说明, 图复制, 版权)
            r = subprocess.run([风, "-i", "res.rc", "-o", "res.o"],
                               cwd=临时,
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace")
            if r.returncode != 0 or not os.path.exists(ob):
                print("windres 编资源失败：")
                print((r.stderr or r.stdout).strip())
                return 1
            资源 = ob

    目标输出 = 输出 or os.path.join(os.path.dirname(os.path.abspath(路径)) or ".",
                                名称)
    try:
        exe, C文件, 编译器 = 构建(树, 路径, 源码, 目标输出,
                                 允许溢出=("--允许溢出" in 参数),
                                 资源=资源, 无控制台=无控制台)
    except 后端不支持 as e:
        _报错(e)
        return 1
    print(f"✓ 打包完成 · {名称} {版本}")
    print(f"  可执行  {exe}")
    if 资源:
        print(f"  图标    {图标 or '（没给）'}")
        print(f"  版本    文件版本 {版本} · 产品 {名称} · 公司 {公司 or '（没填）'}")
    print("  发给别人就能双击跑，不需要装 Python 和幼雅")
    return 0
