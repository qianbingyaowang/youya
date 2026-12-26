# -*- coding: utf-8 -*-
"""帮助文档自检：把 `帮助` 里每一条示例都真跑一遍。

规则：
- 每条示例都必须是 **能跑通的程序**（退出码 0），否则说明文档在骗人。
- 界面 / 网络 这类要窗口、要联网的示例只做「能过语法 + 类型检查」，
  不真跑（服务器上没有显示器，也不该在测试里发真实请求）。
- 示例里可以出现 `时间.现在()` 这种会变的输出，只看「不报错」。

跑法：`python3 tests/检查帮助示例.py`（云机 / Windows 都一样）
"""
import os
import subprocess
import sys
import tempfile

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

from zwyy import 帮助  # noqa: E402

# 要窗口 / 要联网的：只检查语法和类型
只检查 = {"界面.", "网络.", "服务.", "请求.", "图像.", "游戏.",
           "声音.", "智能."}

# 要人敲键盘的示例：喂这些输入进去
标准输入 = {
    "输入": "青瓷\n",
    "输入整数": "17\n",
    "输入小数": "3.5\n",
    "输入是否": "是\n",
}

表 = 帮助.全部()
好 = 0
坏 = []
跳过 = 0

for 名 in sorted(表):
    条 = 表[名]
    代码 = 条.get("示例", "")
    if not 代码.strip():
        continue
    真正要跑 = not any(名.startswith(x) for x in 只检查)
    文 = 代码.rstrip() + "\n"
    with tempfile.TemporaryDirectory() as 目录:
        路径 = os.path.join(目录, "示例.zwyy")
        with open(路径, "w", encoding="utf-8", newline="\n") as f:
            f.write(文)
        命 = [sys.executable, os.path.join(根, "幼雅.py"), "检查", 路径]
        if 真正要跑:
            命 = [sys.executable, os.path.join(根, "幼雅.py"), "运行", 路径]
        环境 = dict(os.environ)
        环境["PYTHONUTF8"] = "1"
        环境["PYTHONIOENCODING"] = "utf-8"
        try:
            r = subprocess.run(命, cwd=根, capture_output=True, text=True,
                               encoding="utf-8", errors="replace",
                               timeout=60, env=环境,
                               input=标准输入.get(名))
        except subprocess.TimeoutExpired:
            坏.append((名, "超时 60 秒"))
            continue
    if r.returncode == 0:
        好 += 1
    else:
        出 = (r.stdout + r.stderr).strip().splitlines()
        坏.append((名, " / ".join(出[:6])))

print(f"帮助示例：跑通 {好} 条，失败 {len(坏)} 条")
for 名, 原 in 坏:
    print(f"\n✗ {名}\n  {原}")
sys.exit(0 if not 坏 else 1)
