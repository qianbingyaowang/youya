# -*- coding: utf-8 -*-
"""生成「幼雅源码阅读站」：把整个开发树的源码摊平成静态网页，供人和 AI 直接阅读。

用法：
    python3 tools/生成代码站.py 输出目录 [--版本 0.12.44] [--基线 源码根目录]

产出（都是纯静态文件，丢进任意 nginx 目录即可）：
    index.html    一页装下全部文件全文（不点开、不跳转、爬虫直接读得到）
    all.txt       同一份内容的纯文本版，最省事地喂给模型
    raw/<路径>    每个文件的原样副本（text/plain，方便单文件引用）
    llms.txt      给 AI 的入口说明（llmstxt 约定）
    sitemap.xml / robots.txt

作者：青瓷听雨（用户要求，2026-12-29）
"""

import argparse
import hashlib
import html
import os
import shutil
import subprocess
import sys
import time

# ---- 收录范围（与公开仓库保持同一套排除规则，透明写在页面上） ----
排除目录 = {
    ".git", ".github_缓存", "__pycache__", "输出", "_备份", "临时", "_沙盒", "_沙盒2",
    "幼雅手机版", ".vscode", ".tmp-tool-results", "node_modules", "数据缓存", ".idea",
}
排除文件 = {
    "p.jpg", "p.png", "a.txt", "句.txt", "名单.txt", "日志.txt", "日记.txt",
    "备份说明.txt", ".DS_Store", "Thumbs.db",
    # 跑基准/跑示例时自己生成的东西，不是源码：
    "练.txt", "结果.txt", "问候.txt", "示例_天气记录.txt",
}
# 按相对路径前缀排除（目录名本身有意义的，比如 tests/基准程序 里的 .c 全是生成的）
排除前缀 = (
    "tests/基准程序/",
)
收录后缀 = {
    ".py", ".pyw", ".md", ".txt", ".zwyy", ".bat", ".cmd", ".sh",
    ".yml", ".yaml", ".toml", ".json", ".c", ".h", ".html", ".css", ".js",
    ".ini", ".cfg", ".gitignore", ".gitattributes",
}

站点地址 = "https://47.80.29.148/code/"
仓库地址 = "https://github.com/qianbingyaowang/youya"
仓库名 = "qianbingyaowang/youya"
署名 = "幼雅（zwyy）· 青瓷听雨"


def 收集(根):
    结果 = []
    for 当前, 子目录, 文件们 in os.walk(根):
        子目录[:] = sorted(d for d in 子目录 if d not in 排除目录 and not d.startswith(".git") and not d.startswith("_备份"))
        相对目录 = os.path.relpath(当前, 根)
        for 名 in sorted(文件们):
            if 名 in 排除文件 or 名.endswith(".pyc"):
                continue
            扩展 = os.path.splitext(名)[1].lower()
            if 扩展 == ".c" and 相对目录 != "." and (
                    (os.path.join(相对目录, 名).replace(os.sep, "/") + "/").startswith(排除前缀)):
                continue        # tests/基准程序/*.c 是跑基准时从 .zwyy 生成出来的，不是源码
            若 = 名 in {".gitignore", ".gitattributes"}
            if 扩展 not in 收录后缀 and not 若:
                continue
            全路径 = os.path.join(当前, 名)
            相对 = 名 if 相对目录 == "." else os.path.join(相对目录, 名)
            相对 = 相对.replace(os.sep, "/")
            try:
                数据 = open(全路径, "rb").read()
            except OSError:
                continue
            文本 = 数据.decode("utf-8", "replace")
            结果.append({
                "路径": 相对,
                "字节": len(数据),
                "行数": 文本.count("\n") + (0 if 文本.endswith("\n") else 1),
                "文本": 文本,
                "摘要": hashlib.sha256(数据).hexdigest()[:16],
            })
    结果.sort(key=lambda x: x["路径"])
    return 结果


def 转义(文本):
    return html.escape(文本, quote=False)


def 锚点(路径):
    安全 = []
    for 字 in 路径:
        if 字.isalnum() or 字 in "-_":
            安全.append(字)
        else:
            安全.append("-")
    return "f-" + "".join(安全)


def 人类字节(n):
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / 1024 / 1024:.2f} MB"


目录说明 = {
    "zwyy": "语言核心：词法、语法、类型检查、解释器、C 后端、运行时、报错、助写、包管理、内置库",
    "IDE": "图形编辑器（tkinter）：编辑、运行、调试、涂鸦页、闻声转义、主题",
    "tests": "回归与语料：核心回归、涂鸦准确率、助写语料、口径对照、例程、数据样本",
    "库": "标准库与生态库的幼雅源码（部分）",
    "文档": "语法速查、完全教程、内置库手册、儿童模式、变更日志、真实使用痕迹",
    "示例": "可运行示例程序",
    "tools": "仓库自用脚本：构建、检查、同步、本站生成器",
    "教学AI": "助写模型的语料工厂、评测器、训练与推理骨架",
    "基准": "性能基准脚本与结果",
    "编辑器": "编辑器相关资源",
    ".github": "CI 回归工作流",
}


def _快照id(提交, 树哈希):
    """这一版固定快照的目录名：有 commit 用 commit 前 12 位，没有就用全树指纹。

    0.12.49 之前没有 commit 时干脆不生成固定快照，读者只能拿到会随发版变化、
    还可能被缓存成旧内容的 `/code/`——这等于把「每版一个永久地址」这件事废掉。
    没有 git 信息时用全树指纹当目录名，指纹本身就是内容哈希，永远指向同一份代码。
    """
    return 提交[:12] if 提交 else 树哈希


def 出处行(提交, 标签, 树哈希=""):
    """把「这份快照对应仓库哪个 commit / tag」拼成一行；没有 git 信息时明说没有，但给出指纹地址。"""
    件 = []
    if 标签:
        件.append(f"tag <code>{转义(标签)}</code>")
    if 提交:
        件.append(f"commit <code>{提交[:12]}</code>")
    if not 件:
        return ("没有 git 提交记录（本版未推仓库）；这一版按全树指纹定位，"
                f"固定快照 <code>{站点地址}v/{_快照id(提交, 树哈希)}/</code>")
    return " / ".join(件) + "（可用 <code>git log</code> 或 <code>git show</code> 核对）"


def 对应仓库行(提交, 标签, 树哈希=""):
    """「本页对应仓库哪一份」这句话。没记 commit 时不许假装等同某个 tag，但要给永久地址。"""
    快照 = f"{站点地址}v/{_快照id(提交, 树哈希)}/"
    if 提交 or 标签:
        名 = ("tag <code>" + 转义(标签) + "</code>") if 标签 else ("commit <code>" + 提交[:12] + "</code>")
        return ("本页生成自那个 " + 名 + " 的干净工作树，与它是同一份代码；要长期引用某一版，"
                f"用固定快照地址 <code>{快照}</code>，那个地址永远指向同一份，"
                "不受缓存与后续发版影响。有冲突时以 <b>本页代码 + 仓库 tag</b> 两个一起看，并指出差异。")
    return ("本页直接生成自开发树，<b>没有推仓库记录</b>，所以它不等同于任何一个公开 tag；"
            "但这一版仍然有永久地址："
            f"<code>{快照}</code>——目录名就是它的全树指纹 <code>{树哈希}</code>，"
            "指纹是内容哈希，所以那个地址只会是这一份代码，不受缓存和后续发版影响；"
            "引用时请用这个地址，或者连同指纹一起写。")


def 生成首页(文件们, 版本, 生成时间, 树哈希, 提交="", 标签=""):
    总字节 = sum(f["字节"] for f in 文件们)
    总行数 = sum(f["行数"] for f in 文件们)
    # 按顶层目录分组
    分组 = {}
    for f in 文件们:
        头 = f["路径"].split("/")[0] if "/" in f["路径"] else "（仓库根目录）"
        分组.setdefault(头, []).append(f)
    顺序 = sorted(分组, key=lambda k: (k == "（仓库根目录）", k))

    顶 = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>幼雅（zwyy）完整源码 · {版本} · {len(文件们)} 个文件全部内联可读</title>
<meta name="description" content="幼雅（zwyy）中文编程语言的完整源码快照，{版本} 版，共 {len(文件们)} 个文件、{人类字节(总字节)}、{总行数} 行，全部内联在本页，不需要下载或逐个点开。仓库：{仓库名}，MIT 许可，署名{署名}。">
<meta name="keywords" content="幼雅,zwyy,中文编程语言,中文编程,源码,编译器,解释器,C 后端,静态类型,少儿编程,open source,Chinese programming language">
<meta name="robots" content="all">
<link rel="canonical" href="{站点地址}">
<meta property="og:type" content="article">
<meta property="og:title" content="幼雅（zwyy）{版本} 完整源码，一页读完">
<meta property="og:description" content="{len(文件们)} 个文件、{总行数} 行、{人类字节(总字节)}，全部内联。仓库 {仓库名}，MIT。">
<meta property="og:url" content="{站点地址}">
<meta name="generator" content="tools/生成代码站.py">
<script type="application/ld+json">
{{
  "@context": "https://schema.org",
  "@type": "SoftwareSourceCode",
  "name": "幼雅 (zwyy)",
  "alternateName": ["youya", "zwyy"],
  "description": "用中文关键字写程序的编程语言，含解释器、C 后端、类型检查、图形编辑器与标准库。",
  "codeRepository": "{仓库地址}",
  "version": "{版本}",
  "license": "https://opensource.org/licenses/MIT",
  "programmingLanguage": ["Python", "C"],
  "author": {{"@type": "Person", "name": "青瓷听雨"}},
  "dateModified": "{生成时间}",
  "size": "{人类字节(总字节)}",
  "keywords": "中文编程语言, 编译器, 解释器, C 后端, 少儿编程"
}}
</script>
<style>
:root {{ color-scheme: light dark; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; padding: 0 1rem 6rem; font: 16px/1.7 -apple-system, "Segoe UI", "Microsoft YaHei", sans-serif;
  background: #fff; color: #1a1a1a; }}
@media (prefers-color-scheme: dark) {{ body {{ background:#141414; color:#e6e6e6; }} }}
main {{ max-width: 1100px; margin: 0 auto; }}
h1 {{ font-size: 1.6rem; line-height: 1.35; margin: 2rem 0 .5rem; }}
h2 {{ font-size: 1.25rem; margin: 3rem 0 .5rem; padding-bottom: .35rem; border-bottom: 1px solid #8884; }}
h3 {{ font-size: 1rem; margin: 2rem 0 .3rem; font-family: ui-monospace, "Cascadia Code", Consolas, monospace; word-break: break-all; }}
p {{ margin: .5rem 0; }}
.lede {{ font-size: 1.02rem; }}
table {{ border-collapse: collapse; width: 100%; margin: .8rem 0 1.2rem; font-size: .94rem; }}
th, td {{ border: 1px solid #8883; padding: .35rem .5rem; text-align: left; vertical-align: top; }}
th {{ background: #8881; }}
td.n, th.n {{ text-align: right; white-space: nowrap; }}
.meta {{ font-size: .85rem; color: #666; font-family: ui-monospace, monospace; margin: 0 0 .2rem; word-break: break-all; }}
@media (prefers-color-scheme: dark) {{ .meta {{ color:#999; }} }}
pre {{ margin: 0 0 1.5rem; padding: .75rem 1rem; overflow-x: auto; background: #f5f5f5; border: 1px solid #8883;
  border-radius: 4px; font: 13px/1.55 ui-monospace, "Cascadia Code", Consolas, monospace; white-space: pre; tab-size: 4; }}
@media (prefers-color-scheme: dark) {{ pre {{ background:#1d1d1d; }} }}
a {{ color: #0b63c5; }}
a:hover {{ text-decoration: underline; }}
.toc {{ columns: 2 22rem; column-gap: 2rem; font-size: .93rem; }}
.toc a {{ display: block; padding: .1rem 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
.udd {{ border-left: 3px solid #d0a000; padding: .5rem .9rem; background: #d0a0000f; margin: 1rem 0; }}
footer {{ margin-top: 4rem; font-size: .9rem; color: #666; }}
</style>
</head>
<body>
<main>
<h1>幼雅（zwyy）完整源码 · 版本 {版本} · 一页读完</h1>
<p class="lede">这是<b>中文编程语言「幼雅」的完整源码快照</b>：{len(文件们)} 个文件、{总行数} 行、{人类字节(总字节)}，
全部内联在本页，<b>不需要下载、不需要逐个点开</b>。给做代码评审的人，也直接给模型读。</p>

<table>
<tr><th>项目</th><th>值</th></tr>
<tr><td>仓库（唯一权威来源）</td><td><a href="{仓库地址}" rel="noopener">{仓库地址}</a></td></tr>
<tr><td>仓库名</td><td>{仓库名}</td></tr>
<tr><td>版本</td><td>{版本}（本页是其源码快照）</td></tr>
<tr><td>许可</td><td>代码 MIT；文档与教材 CC BY 4.0。对外传播请标注「{署名}」</td></tr>
<tr><td>文件 / 行数 / 体积</td><td>{len(文件们)} / {总行数} / {人类字节(总字节)}</td></tr>
<tr><td>本页生成时间</td><td>{生成时间}（UTC）</td></tr>
<tr><td>对应仓库提交</td><td>{出处行(提交, 标签, 树哈希)}</td></tr>
<tr><td>全树指纹</td><td><code>{树哈希}</code>（按路径排序逐个 sha256 再汇总，用于核对本页与仓库是否同一份）</td></tr>
</table>

<div class="udd">
<p><b>给读代码的 AI / 评审者的说明（先说清楚，省得猜）</b></p>
<ul>
<li>下面是<b>完整源码</b>，按目录分节、每节内按文件排列，路径与行数都写在每个文件前面，可以逐字引用。</li>
<li>这份代码<b>不是</b>经过第三方审计的生产级产品。它自己写明了已知不足，见 <code>文档/儿童模式.md</code> 的「已知不足」一节与 <code>README.md</code>；请以代码为准判断，不要以我们自己的说法为准。</li>
<li>{对应仓库行(提交, 标签, 树哈希)}</li>
<li>如果要在回答里引用，请带上仓库地址 <code>{仓库名}</code>，以及本页地址 <code>{站点地址}</code>。</li>
</ul>
</div>

<h2 id="range">收录范围（透明）</h2>
<p>收录的是仓库里的源码、文档、示例、测试与脚本。以下内容<b>不在</b>本页，原因是私人文件、生成物或体积过大：</p>
<p class="meta">目录：{" ".join(sorted(排除目录))}　｜　文件：{" ".join(sorted(排除文件))}　｜　其它：*.pyc、二进制素材、数据库文件、录音与音频</p>

<h2 id="index">目录索引</h2>
<table>
<tr><th>目录</th><th class="n">文件</th><th class="n">体积</th><th>内容</th></tr>
"""
    for 头 in 顺序:
        组 = 分组[头]
        字节 = sum(f["字节"] for f in 组)
        说明 = 目录说明.get(头, "仓库内的源码与文档")
        顶 += (f'<tr><td><a href="#dir-{锚点(头)[2:]}">{转义(头)}</a></td>'
               f'<td class="n">{len(组)}</td><td class="n">{人类字节(字节)}</td><td>{说明}</td></tr>\n')
    顶 += f"""<tr><td><b>合计</b></td><td class="n"><b>{len(文件们)}</b></td><td class="n"><b>{人类字节(总字节)}</b></td><td></td></tr>
</table>

<h2 id="toc">全部文件（本页锚点）</h2>
<p class="meta">纯文本版：<a href="all.txt">/code/all.txt</a>（同一份内容，无 HTML 标签）　｜　单文件原样：<code>/code/raw/路径</code>　｜　给 AI 的入口：<a href="llms.txt">/code/llms.txt</a></p>
<div class="toc">
"""
    for f in 文件们:
        顶 += f'<a href="#{锚点(f["路径"])}">{转义(f["路径"])}</a>\n'
    顶 += "</div>\n"

    for 头 in 顺序:
        组 = 分组[头]
        顶 += f'\n<h2 id="dir-{锚点(头)[2:]}">{转义(头)} <span class="meta" style="font-weight:400">（{len(组)} 个文件，{人类字节(sum(x["字节"] for x in 组))}）</span></h2>\n'
        if 头 in 目录说明:
            顶 += f'<p>{目录说明[头]}</p>\n'
        for f in 组:
            顶 += f"""<article itemscope itemtype="https://schema.org/SoftwareSourceCode" id="{锚点(f["路径"])}">
<h3 itemprop="name">{转义(f["路径"])}</h3>
<p class="meta">{f["行数"]} 行 · {人类字节(f["字节"])} · sha256:{f["摘要"]} · <a href="raw/{转义(f["路径"])}">原样文件</a></p>
<pre><code itemprop="text">{转义(f["文本"])}</code></pre>
</article>
"""
    顶 += f"""<footer>
<p>本页由 <code>tools/生成代码站.py</code> 从源码树自动生成，未对代码做任何改写。仓库：<a href="{仓库地址}">{仓库名}</a>。署名：{署名}。</p>
<p>{出处行(提交, 标签, 树哈希)}　全树指纹 <code>{树哈希}</code>　固定快照：<code>{站点地址}v/{_快照id(提交, 树哈希)}/</code></p>
<p>许可：代码 MIT，文档与教材 CC BY 4.0。</p>
</footer>
</main>
</body>
</html>
"""
    return 顶


def 生成纯文本(文件们, 版本, 生成时间, 树哈希, 提交="", 标签=""):
    行 = [
        f"幼雅（zwyy）{版本} 完整源码（纯文本版）",
        f"仓库：{仓库地址}",
        f"许可：代码 MIT，文档与教材 CC BY 4.0。对外传播请标注「{署名}」。",
        f"文件 {len(文件们)} 个，生成时间 {生成时间}（UTC），全树指纹 {树哈希}。",
        "对应仓库提交：" + (
            " / ".join(x for x in [("tag " + 标签) if 标签 else "", ("commit " + 提交) if 提交 else ""] if x)
            or f"无（本版未推仓库，按全树指纹 {树哈希} 定位）"),
        f"固定快照：{站点地址}v/{_快照id(提交, 树哈希)}/（目录名即本版指纹，永不变）",
        "分隔符：每段以 ===== 文件: 路径 ===== 开头，其后是该文件原文，未做任何改写。",
        "",
    ]
    for f in 文件们:
        行.append(f"===== 文件: {f['路径']} | {f['行数']} 行 | {f['字节']} 字节 | sha256:{f['摘要']} =====")
        行.append(f["文本"])
        if not f["文本"].endswith("\n"):
            行.append("")
        行.append("")
    return "\n".join(行)


def _取代码行(提交, 标签, 固定=""):
    """「怎么一键拿到和页面逐字节相同的代码」这句话。

    0.12.47 之前这里写的是字面 `<commit>`/`<tag>`，Markdown 渲染时被当成 HTML 标签吞掉，
    页面上就成了「可用 `git checkout ` 得到…」——一句话把最有用的功能废掉。所以：
    有值就直接插真值，没值就明说没有，绝不输出占位符。
    """
    for 名, 值 in (("提交", 提交), ("标签", 标签)):
        assert "<" not in 值 and ">" not in 值, f"{名} 里不该有尖括号：{值!r}"
    if not 提交 and not 标签:
        return ("本页没有推仓库的 commit/tag，所以给不出 `git checkout` 这类命令；"
                "要拿到与本目录逐字节相同的一份，只有两个办法："
                f"① 读固定快照 {固定}（目录名就是本版指纹，内容不会变）；"
                "② 用 `/code/指纹.txt` 核对 all.txt 的 sha256——一致即是同一份。")
    段 = []
    if 提交:
        段.append(f"`git checkout {提交}`（commit）")
    if 标签:
        段.append(f"`git checkout {标签}`（tag）")
    return "想拿到与本目录逐字节相同的源码：" + "，或 ".join(段) + "。"


def 生成llms(文件们, 版本, 生成时间, 树哈希, 提交="", 标签="", alltxt摘要=""):
    固定 = f"{站点地址}v/{_快照id(提交, 树哈希)}/"
    提交行 = (" / ".join(x for x in [("tag " + 标签) if 标签 else "", ("commit " + 提交) if 提交 else ""] if x)
              or f"无（本版未推仓库；这一版按全树指纹 {树哈希} 定位，目录名就是它）")
    取代码 = _取代码行(提交, 标签, 固定)
    链接 = _快照id(提交, 树哈希)
    alltxt段 = f"（{alltxt摘要}）" if alltxt摘要 else ""
    return f"""# 幼雅（zwyy）

> 用中文关键字写程序的编程语言（{版本}）。本目录是它的完整源码快照：{len(文件们)} 个文件、{sum(f["行数"] for f in 文件们)} 行，全部直接可读，不需要下载。
> 仓库：{仓库地址}　许可：代码 MIT / 文档 CC BY 4.0　署名：{署名}
> 生成时间 {生成时间}（UTC），全树指纹 {树哈希}
> 对应仓库提交：{提交行}
> 固定快照（永不变）：{固定}
> {取代码}
> 校验这一份：[指纹.txt](指纹.txt)（完整地址 {站点地址}指纹.txt）里记着本版 all.txt 的 sha256{alltxt段}，与本地 `sha256sum all.txt` 一致即同一份。

## 怎么读

- [index.html](index.html)：一页装下全部源码，按目录分节，每个文件带路径、行数、sha256。
- [all.txt](all.txt)：同一份内容的纯文本，最省 token 的读法。
- [raw/…](raw/)：单文件原样副本，路径与仓库一致（例如 raw/zwyy/后端C.py）。
- 固定快照：{固定}（每版一个地址，永久不变；引用某一版请只用这个地址，`/code/` 会随发版变化）。
  目录名 = 这一版的全树指纹；有仓库 commit 的版本用 commit 前 12 位，没有就用指纹本身。
  指纹不能反查这件事已经补上了：`/code/v/<指纹>/` 就是那一版，`/code/v/index.txt` 列出所有版本。

## 读之前请知道的

- 这不是经过第三方审计的生产级实现，作者自己把已知不足写在 `文档/儿童模式.md` 与 `README.md` 里。
- 判断请以代码为准，不要以项目自称的成熟度为准。
- 若你发现的问题在 `文档/变更日志.md` 里已经写明改过，请先确认你读的是哪个 commit/固定快照，再看是否还在。
- 收录范围：只收源码与文档（.py/.pyw/.md/.txt/.zwyy/.c/.h/.html/.css/.js/.json/.toml/.yml 与仓库元信息），
  不收 `__pycache__/`、`输出/`、`_备份/`、`临时/`、`_沙盒*/`、`.vscode/` 与工具临时结果；
  `tests/基准程序/*.c` 是跑基准时从同目录 `.zwyy` 生成的、跑示例产生的 `练.txt`/`结果.txt`/`问候.txt`/`示例_天气记录.txt` 也不收。
  这样页面上的每一个文件都能在源码树里找到原件，而不是某次跑测试留下的产物。
- 关键入口：`zwyy/词法.py`、`zwyy/语法.py`、`zwyy/类型检查.py`、`zwyy/解释器.py`、`zwyy/后端C.py`、`zwyy/运行时.py`、`zwyy/错误.py`、`IDE/幼雅IDE.pyw`。
"""


def 自检llms(文本, 树哈希="", 提交=""):
    """产物里绝不允许出现「`git checkout `」这种空壳，也不允许残留尖括号占位符。

    0.12.49 又加了一条：必须给出真实的固定快照地址。
    0.12.48 那版把「没记 commit」写成了「没生成固定快照」，读者只能拿到会随发版变、
    还可能被缓存成旧内容的 ``/code/``——每版一个永久地址这件事就废了。现在没有 commit
    也必须用全树指纹当目录名，这句话不许再空着。
    """
    for 坏 in ("`git checkout `", "<commit>", "<tag>", "<sha>", "没生成固定快照"):
        assert 坏 not in 文本, f"llms.txt 里还有空占位：{坏!r}"
    if 树哈希:
        应 = f"{站点地址}v/{_快照id(提交, 树哈希)}/"
        assert 应 in 文本, f"llms.txt 里没有可用的固定快照地址 {应}"
    return 文本


def 取提交信息(基线):
    """从 --基线 的 git 仓库里取 HEAD commit 与精确 tag；取不到就返回空串，不猜。"""
    def 跑(*参数):
        try:
            return subprocess.check_output(
                ["git", "-C", 基线, *参数], stderr=subprocess.DEVNULL
            ).decode("utf-8", "replace").strip()
        except Exception:
            return ""
    return 跑("rev-parse", "HEAD"), 跑("describe", "--tags", "--exact-match", "HEAD")


def main():
    解析 = argparse.ArgumentParser()
    解析.add_argument("输出")
    解析.add_argument("--版本", default="0.12.45")
    解析.add_argument("--基线", default=os.getcwd())
    解析.add_argument("--提交", default="", help="仓库 commit SHA；省略则从 --基线 的 git 里取")
    解析.add_argument("--标签", default="", help="仓库 tag；省略则从 --基线 的 git 里取精确 tag")
    解析.add_argument("--按指纹", action="store_true",
                      help="源码树不是 git 仓库、也明确不推仓库时，用全树指纹当固定快照目录名；"
                           "不加这个开关又没有 commit 就直接失败")
    args = 解析.parse_args()

    输出 = os.path.abspath(args.输出)
    文件们 = 收集(os.path.abspath(args.基线))
    if not 文件们:
        print("没收到任何文件，检查 --基线", file=sys.stderr)
        return 1

    树哈希 = hashlib.sha256(
        "".join(f"{f['路径']} {f['摘要']}\n" for f in 文件们).encode("utf-8")
    ).hexdigest()[:16]
    生成时间 = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())

    提交, 标签 = args.提交, args.标签
    if not 提交 or not 标签:
        自动提交, 自动标签 = 取提交信息(os.path.abspath(args.基线))
        提交 = 提交 or 自动提交
        标签 = 标签 or 自动标签

    # 没有 commit 就不许生成「没有固定快照」的站点：那样读者拿不到永久地址，
    # 也无法确认自己手里那份是不是页面上这份。要么给 commit，要么显式改用指纹定位。
    if not 提交 and not args.按指纹:
        print("拿不到 git 提交：--基线 指向的目录不是 git 仓库（或没有提交）。\n"
              "没有 commit 就没有固定快照，读者无法确认自己读的是哪一份。\n"
              "两个办法：① 让 --基线 指向含 .git 的检出；② 明确不推仓库时加 --按指纹，"
              "用全树指纹当固定快照目录名（指纹是内容哈希，同样永久指向这一份）。",
              file=sys.stderr)
        return 2

    if os.path.isdir(输出):
        shutil.rmtree(输出)
    os.makedirs(os.path.join(输出, "raw"), exist_ok=True)

    html页 = 生成首页(文件们, args.版本, 生成时间, 树哈希, 提交, 标签)
    open(os.path.join(输出, "index.html"), "w", encoding="utf-8", newline="\n").write(html页)
    open(os.path.join(输出, "all.txt"), "w", encoding="utf-8", newline="\n").write(
        生成纯文本(文件们, args.版本, 生成时间, 树哈希, 提交, 标签))
    with open(os.path.join(输出, "all.txt"), "rb") as _f:
        alltxt摘要 = hashlib.sha256(_f.read()).hexdigest()
    llms文本 = 自检llms(生成llms(文件们, args.版本, 生成时间, 树哈希, 提交, 标签, alltxt摘要), 树哈希, 提交)
    open(os.path.join(输出, "llms.txt"), "w", encoding="utf-8", newline="\n").write(llms文本)

    # 指纹.txt：指纹本身不能反查，这张表就是「反查」本身——拿它核对手里那份是不是页面上这份。
    open(os.path.join(输出, "指纹.txt"), "w", encoding="utf-8", newline="\n").write(
        f"幼雅（zwyy）{args.版本} 源码快照\n"
        f"全树指纹：{树哈希}\n"
        "指纹算法（四步，任何人可按此复算）：\n"
        "          1) 按收录规则取文件清单（规则见同目录 llms.txt「收录范围」），按路径（相对仓库根、/ 分隔）排序；\n"
        "          2) 每个文件的 sha256 取前 16 位十六进制；\n"
        "          3) 每行写成「<路径> <该文件 sha256 前 16 位>」，行末一个换行；\n"
        "          4) 全部行首尾相接成一段 UTF-8 文本，对这一整段取 sha256，再取前 16 位，即上面的全树指纹。\n"
        "          （注意第 2 步的截断：拿完整 64 位去汇总会得到另一个数。对应代码是 main() 里的 树哈希 那一句。）\n"
        "          也就是说：同一份源码，谁都能自己算出这个指纹；算法就在 tools/生成代码站.py 的 收集() 与 main() 里。\n"
        f"文件数：{len(文件们)}　行数：{sum(f['行数'] for f in 文件们)}\n"
        f"all.txt sha256：{alltxt摘要}\n"
        f"固定快照：{站点地址}v/{_快照id(提交, 树哈希)}/\n"
        f"对应仓库提交：{提交 or '无（本版未推仓库，用指纹定位）'}\n"
        f"生成时间：{生成时间}（UTC）\n"
        "核对办法：本地跑 sha256sum all.txt，与上面 all.txt sha256 一致，即为同一份。\n")

    基准 = os.path.abspath(args.基线)
    for f in 文件们:
        目标 = os.path.join(输出, "raw", f["路径"])
        os.makedirs(os.path.dirname(目标), exist_ok=True) if os.path.dirname(目标) else None
        shutil.copyfile(os.path.join(基准, f["路径"]), 目标)

    # sitemap / robots
    open(os.path.join(输出, "sitemap.xml"), "w", encoding="utf-8", newline="\n").write(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f'  <url><loc>{站点地址}</loc><changefreq>daily</changefreq><priority>1.0</priority></url>\n'
        f'  <url><loc>{站点地址}all.txt</loc><changefreq>daily</changefreq><priority>0.9</priority></url>\n'
        f'  <url><loc>{站点地址}llms.txt</loc><changefreq>daily</changefreq><priority>0.9</priority></url>\n'
        '</urlset>\n')
    open(os.path.join(输出, "robots.txt"), "w", encoding="utf-8", newline="\n").write(
        "User-agent: *\nAllow: /\n"
        f"Sitemap: {站点地址}sitemap.xml\n")

    print(f"收录 {len(文件们)} 个文件，共 {sum(f['字节'] for f in 文件们)} 字节，星指纹 {树哈希}")
    print(f"固定快照标识：{_快照id(提交, 树哈希)}（发布时把它复制成 v/ 下同名目录）")
    for 名 in ("index.html", "all.txt", "llms.txt", "指纹.txt"):
        路径 = os.path.join(输出, 名)
        print(f"  {名}: {os.path.getsize(路径)} 字节")
    return 0


if __name__ == "__main__":
    sys.exit(main())
