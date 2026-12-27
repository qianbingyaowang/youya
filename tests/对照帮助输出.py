# -*- coding: utf-8 -*-
"""帮助文档第二道自检：示例里的 `# 结果` 注释，必须和真正的控制台输出对得上。

规则：示例里每一行以 `#` 开头的注释都当作「预期输出的一行」，
按顺序在程序 stdout 里找；找不到就报「注释在骗人」。
要窗口 / 要联网 / 要人敲键盘的照旧跳过。

跑法：`python3 tests/对照帮助输出.py`
"""
import os
import subprocess
import sys
import tempfile

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

from zwyy import 帮助  # noqa: E402

只检查 = {"界面.", "网络.", "输入", "服务.", "请求.", "图像.", "声音.", "智能.", "游戏."}

# 每次都不一样、没法逐字对照的（文档里已写明「形如 / 每次不同」）
不对照 = {"时间.现在", "时间.今天", "随机.打乱", "随机.设定种子", "随机.随机小数", "随机.随机整数",
          "调试", "打包", "包", "环境"}   # 后几条的示例是命令行用法，不是幼雅代码
标准输入 = {
    "输入": "青瓷\n",
    "输入整数": "17\n",
    "输入小数": "3.5\n",
    "输入是否": "是\n",
}

对 = 0
错 = []
for 名 in sorted(帮助.全部()):
    条 = 帮助.全部()[名]
    代码 = 条.get("示例", "")
    if not 代码.strip() or 名 in 不对照 \
            or any(名.startswith(x) for x in 只检查):
        continue
    预期 = []
    for 行 in 代码.split("\n"):
        去 = 行.strip()
        if 去.startswith("#"):
            文 = 去.lstrip("#").strip()
            if 文:
                预期.append(文)
    with tempfile.TemporaryDirectory() as 目录:
        路径 = os.path.join(目录, "示例.zwyy")
        with open(路径, "w", encoding="utf-8", newline="\n") as f:
            f.write(代码.rstrip() + "\n")
        环境 = dict(os.environ)
        环境["PYTHONUTF8"] = "1"
        环境["PYTHONIOENCODING"] = "utf-8"
        try:
            r = subprocess.run([sys.executable, os.path.join(根, "幼雅.py"), "运行", 路径],
                               cwd=根, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=60, env=环境,
                               input=标准输入.get(名))
        except subprocess.TimeoutExpired:
            # 卡住也是一种「示例不能跑」——当成失败报出来，别让整个检查器崩掉
            错.append((名, ["（示例跑了 60 秒还没结束：可能要窗口、要按键，或者真卡住了）"], []))
            continue
    真实 = [行.strip() for 行 in r.stdout.split("\n")]
    位 = 0
    缺 = []
    for 期 in 预期:
        找 = 位
        while 找 < len(真实) and 真实[找] != 期:
            找 += 1
        if 找 >= len(真实):
            缺.append(期)
        else:
            位 = 找 + 1
    if 缺:
        错.append((名, 缺, 真实))
    else:
        对 += 1

print(f"帮助输出对照：对上 {对} 条，对不上 {len(错)} 条")
for 名, 缺, 真实 in 错:
    print(f"\n✗ {名}")
    for x in 缺:
        print(f"   文档说会打出：{x}")
    print("   实际打出：" + " / ".join(x for x in 真实 if x))
