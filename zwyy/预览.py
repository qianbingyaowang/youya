# -*- coding: utf-8 -*-
"""教学模式预览（0.12.57）。

孩子把程序跑出来了，光看黑底白字很难有成就感。这个模块把「这一页」变成
一张能看的卡片：左边代码（带行号，按朗读分组），右边是运行结果，下面写
「每一行在做什么」「用了哪些库」「下一步练什么」。

三条硬口径（用户定的，写死在这里）：

  1. **默认不常驻。** 生成的是一个本地 HTML 文件，用系统浏览器打开，
     后台 5 分钟就删掉；不启本地服务、不起端口、不在项目目录留垃圾。
     要留档才加 `--留档`，存到 `文档/预览/`。
  2. **只在教学模式里能开。** 没写 `特殊声明 幼儿/少年/青年` 的工程文件
     不给预览——那是给工程用的，不需要这种卡片。
  3. **不联网。** 页面里没有任何外部链接、字体、脚本，纯本地 HTML+CSS。
"""
from __future__ import annotations

import html
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser

from . import 教学

样式 = """
:root{
  --墨:#101619; --墨淡:#18222a; --瓷:#8fb9b3; --瓷淡:#c6ddd8;
  --金:#c8a355; --字:#e8efee; --灰:#8a9aa0;
}
*{box-sizing:border-box}
body{margin:0;background:var(--墨);color:var(--字);
     font:15px/1.75 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif}
.脊{display:flex;align-items:baseline;gap:12px;padding:18px 24px 12px;
     border-bottom:1px solid #23313a}
.脊 h1{margin:0;font-size:19px;font-weight:600;letter-spacing:.5px}
.脊 .档{color:var(--金);font-size:13px}
.脊 .时{margin-left:auto;color:var(--灰);font-size:12px}
.格{display:grid;grid-template-columns:minmax(0,1.15fr) minmax(0,1fr);
     gap:18px;padding:18px 24px}
@media(max-width:900px){.格{grid-template-columns:1fr}}
.卡{display:block;background:var(--墨淡);border:1px solid #223038;
   border-radius:10px;overflow:hidden}
.卡>.头{display:flex;gap:8px;align-items:center;padding:9px 14px;
      border-bottom:1px solid #223038;color:var(--瓷);font-size:13px;
      letter-spacing:.5px}
.卡>.体{padding:12px 14px}
pre{margin:0;overflow:auto;font:13px/1.9 ui-monospace,Menlo,Consolas,monospace}
码行{display:flex;gap:12px;white-space:pre}
码行 .号{width:2.2em;text-align:right;color:#4d6068;user-select:none}
码行 .文{flex:1}
说{color:var(--瓷淡)}
.out{background:#0b1114;border:1px solid #1d2a31;border-radius:8px;padding:10px 12px;
     font:13px/1.85 ui-monospace,Menlo,Consolas,monospace;white-space:pre-wrap;
     max-height:340px;overflow:auto}
.红{color:#e9a1a1}
.朗读 li{color:var(--瓷淡);margin:2px 0}
.朗读 ul,.库 ul{margin:6px 0 0;padding-left:18px}
.尾{padding:10px 24px 26px;color:var(--灰);font-size:12px;
     border-top:1px solid #23313a;line-height:1.9}
.金{color:var(--金)}
.步{border-left:2px solid var(--金);padding-left:10px;margin-top:10px;color:var(--瓷淡)}
"""


def _分钟话(秒) -> str:
    秒 = max(5, int(秒 or 300))
    if 秒 % 60 == 0:
        return f"{秒 // 60} 分钟"
    return f"{秒} 秒"


def _转(s) -> str:
    return html.escape("" if s is None else str(s), quote=False)


def 跑(路径: str, 超时: int = 20, 额外=None) -> dict:
    """用独立进程跑一遍，把 stdout / stderr / 退出码收回来。"""
    根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    命令 = [sys.executable, "-X", "utf8", "-m", "zwyy", 路径] + list(额外 or [])
    try:
        p = subprocess.run(
            命令,
            cwd=根, capture_output=True, text=True, timeout=超时,
            encoding="utf-8", errors="replace",
        )
        return {"出": p.stdout, "错": p.stderr, "码": p.returncode}
    except subprocess.TimeoutExpired:
        return {"出": "", "错": f"运行超过 {超时} 秒还没结束，先看看是不是循环停不下来。", "码": 124}
    except OSError as e:
        return {"出": "", "错": f"没能跑起来：{type(e).__name__}: {e}", "码": 1}


def 用库(源码: str) -> list:
    out = []
    for 行 in (源码 or "").splitlines():
        净 = 行.strip()
        if 净.startswith("导入 "):
            名 = 净[3:].strip().split(" ")[0]
            if 名 and 名 not in out:
                out.append(名)
    return out


def 建页(路径: str, 结果: dict = None, 保留秒: int = 300) -> str:
    源码 = ""
    try:
        with open(路径, "r", encoding="utf-8") as f:
            源码 = f.read()
    except OSError as e:
        源码 = f"# 读不出来：{e}"

    档 = 教学.当前档() or "（未声明档位）"
    结果 = 结果 or 跑(路径)
    行们 = 源码.splitlines()
    码块 = []
    if not 行们:
        码块.append('<div class="码行"><span class="号"> </span>'
                    '<span class="文">（这一页还是空的：先写一行 `显示 "你好"`）</span></div>')
    for 号, 行 in enumerate(行们, 1):
        码块.append(
            '<div class="码行"><span class="号">%d</span><span class="文">%s</span></div>'
            % (号, _转(行) if 行.strip() else "&nbsp;")
        )
    朗读 = 教学.朗读(源码)
    解析 = 教学.py解析(源码)
    库们 = 用库(源码)

    输 = 结果["出"]
    错 = 结果["错"]
    错块 = '<div class="out 红">' + _转(错) + "</div>" if 错.strip() else ""
    码文 = "".join(码块)
    读文 = "".join("<li>" + _转(x) + "</li>" for x in 朗读)
    if 库们:
        库文 = "".join(
            "<li><span class=\"金\">" + _转(n) + "</span> · "
            + _转(教学.库说明(n) or "（不是本轮的生态库）") + "</li>"
            for n in 库们
        )
    else:
        库文 = "<li>这一页只用了语言本身，没有调库。</li>"
    解析块 = ""
    if 解析:
        解析块 = ('<div class="卡"><div class="头">Python 段在做什么</div>'
                  '<div class="体"><div class="out">' + _转(解析) + "</div></div></div>")
    步文 = "下一步：" + _转(教学.下一步("运行" if 结果["码"] else "语法", 教学.当前档()))
    出文 = _转(输) if 输.strip() else "（没有输出。想看见东西，就加一行 显示 …）"

    页 = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>{_转(os.path.basename(路径))} · 幼雅预览</title>
<style>{样式}</style></head>
<body>
<div class="脊">
  <h1>{_转(os.path.basename(路径))}</h1>
  <span class="档">教学模式 · {_转(档)}</span>
  <span class="时">{time.strftime("%Y-%m-%d %H:%M")} · 不进服务器、不联网</span>
</div>
<div class="格">
  <div class="卡"><div class="头">这一页写了什么（{len(行们)} 行）</div><div class="体">
    <pre>{码文}</pre>
  </div></div>
  <div class="卡"><div class="头">跑出来的样子（退出码 {结果["码"]}）</div><div class="体">
    <div class="out">{出文}</div>
    {错块}
    <div class="步">{步文}</div>
  </div></div>
</div>
<div class="格">
  <div class="卡"><div class="头">每一行在做什么</div><div class="体"><div class="朗读"><ul>
    {读文}
  </ul></div></div></div>
  <div class="卡"><div class="头">用到的库（{len(库们)} 个）</div><div class="体"><div class="库"><ul>
    {库文}
  </ul></div></div></div>
</div>
{解析块}
<div class="尾">
  这张卡片是这次运行临时做出来的，{_分钟话(保留秒)}后就删掉（不常驻）。要留一份给大人看，
  下次运行加 <span class="金">--留档</span>，会存到 <span class="金">文档/预览/</span>
  （同名文件每次覆盖上一次）。<br>
  幼雅 · 教学模式预览
</div>
</body></html>
"""
    return 页


def 预览(路径: str, 留档: bool = False, 自动打开: bool = True,
         超时: int = 20, 保留秒: int = 300) -> str:
    """生成预览页并打开。返回 HTML 文件的路径（不常驻时也会给，但随后删除）。"""
    根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    额外 = ["--允许py"] if 教学.允许py段() else []
    页 = 建页(路径, 跑(路径, 超时=超时, 额外=额外), 保留秒=保留秒)

    if 留档:
        目录 = os.path.join(根, "文档", "预览")
        os.makedirs(目录, exist_ok=True)
        名 = os.path.splitext(os.path.basename(路径))[0] + ".预览.html"
        出 = os.path.join(目录, 名)
    else:
        fd, 出 = tempfile.mkstemp(prefix="youya-预览-", suffix=".html")
        os.close(fd)

    with open(出, "w", encoding="utf-8", newline="\n") as f:
        f.write(页)

    if 自动打开:
        try:
            # 不能用 "file://" + 路径 拼：路径里有空格或中文时，浏览器会把整串当坏地址
            webbrowser.open(pathlib.Path(出).resolve().as_uri())
        except Exception:                          # noqa: BLE001  打不开浏览器不算失败
            pass

    if not 留档:
        def _删():
            time.sleep(max(5, int(保留秒)))
            for i in range(3):
                try:
                    os.remove(出)
                    return
                except FileNotFoundError:
                    return
                except OSError:                   # Windows：浏览器还占着这个文件
                    if i == 2:
                        return
                    time.sleep(2)
        threading.Thread(target=_删, daemon=True).start()
    return 出
