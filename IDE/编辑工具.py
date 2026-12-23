# -*- coding: utf-8 -*-
"""幼雅 IDE · 「工具」菜单背后的文字处理

界面只管按键，真正干活的是这两个函数：
    处理行(种类, 文本) -> 文本
    处理文(种类, 文本) -> 文本

单独放一个文件，是因为这些函数跟 tkinter 一点关系都没有，
以后命令行、批处理脚本也能直接 `from 编辑工具 import 处理行`。
"""

import base64
import json
import urllib.parse


def _行(文):
    return 文.split("\n")


def 处理行(种, 文):
    尾行 = 文.endswith("\n")
    行们 = 文.split("\n")
    if 尾行 and 行们 and 行们[-1] == "":
        行们 = 行们[:-1]

    if 种 == "升序":
        行们 = sorted(行们)
    elif 种 == "降序":
        行们 = sorted(行们, reverse=True)
    elif 种 == "长度":
        行们 = sorted(行们, key=len)
    elif 种 == "去重":
        看 = set()
        新 = []
        for x in 行们:
            if x in 看:
                continue
            看.add(x)
            新.append(x)
        行们 = 新
    elif 种 == "反转":
        行们 = list(reversed(行们))
    elif 种 == "去空行":
        行们 = [x for x in 行们 if x.strip()]
    elif 种 == "去尾空格":
        行们 = [x.rstrip() for x in 行们]
    elif 种 == "合一行":
        行们 = [" ".join(x.strip() for x in 行们 if x.strip())]
    else:
        raise ValueError(f"不认识的行处理：{种}")

    结果 = "\n".join(行们)
    if 尾行:
        结果 += "\n"
    return 结果


_全角表 = {}
for _i in range(0x21, 0x7F):
    _全角表[chr(_i)] = chr(_i + 0xFEE0)
_全角表[" "] = "\u3000"
_半角表 = {v: k for k, v in _全角表.items()}
_标点表 = {
    "，": ",", "。": ".", "：": ":", "；": ";", "？": "?", "！": "!",
    "（": "(", "）": ")", "【": "[", "】": "]", "“": '"', "”": '"',
    "‘": "'", "’": "'", "、": ",", "…": "...", "——": "--", "－": "-",
}


def _转义(文):
    有 = "\\n" in 文 or "\\t" in 文
    if 有:
        return (文.replace("\\r\\n", "\n")
                 .replace("\\n", "\n")
                 .replace("\\t", "\t")
                 .replace('\\"', '"')
                 .replace("\\\\", "\\"))
    return (文.replace("\\", "\\\\")
              .replace("\n", "\\n")
              .replace("\t", "\\t")
              .replace('"', '\\"'))


def 处理文(种, 文):
    if 种 == "大写":
        return 文.upper()
    if 种 == "小写":
        return 文.lower()
    if 种 == "首字母":
        return " ".join(x[:1].upper() + x[1:] for x in 文.split(" "))
    if 种 == "全角→半角":
        return "".join(_半角表.get(c, c) for c in 文)
    if 种 == "半角→全角":
        return "".join(_全角表.get(c, c) for c in 文)
    if 种 == "标点转英文":
        for a, b in _标点表.items():
            文 = 文.replace(a, b)
        return 文
    if 种 == "b64编":
        return base64.b64encode(文.encode("utf-8")).decode("ascii")
    if 种 == "b64解":
        try:
            return base64.b64decode(文.encode("ascii"), validate=False).decode("utf-8")
        except Exception:                           # noqa: BLE001
            raise ValueError("这段不是 Base64")
    if 种 == "url编":
        return urllib.parse.quote(文, safe="")
    if 种 == "url解":
        return urllib.parse.unquote(文)
    if 种 == "json整":
        return json.dumps(json.loads(文), ensure_ascii=False, indent=2)
    if 种 == "json压":
        return json.dumps(json.loads(文), ensure_ascii=False, separators=(",", ":"))
    if 种 == "转义":
        return _转义(文)
    raise ValueError(f"不认识的文字处理：{种}")
