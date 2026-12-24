# -*- coding: utf-8 -*-
"""页面判定自测（0.12.14）：第 1 行有没有 `特殊声明`，决定这一页是什么。

涂鸦页：孩子怎么写都行，助写层负责翻译、兜底。
工程文件：一个字都不改，语法该严就严。

跑：python3 -X utf8 tests/页面.py
"""

import os
import subprocess
import sys
import tempfile

根 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, 根)

from zwyy.助写 import 页面类型, 转义           # noqa: E402
from zwyy.错误 import 幼雅错误                  # noqa: E402
from zwyy.运行时 import 跑源                    # noqa: E402
import io                                        # noqa: E402

通过 = 失败 = 0


def 验(名, 条件, 细节=""):
    global 通过, 失败
    if 条件:
        通过 += 1
        print(f"✓ {名}")
    else:
        失败 += 1
        print(f"✗ {名}  {细节}")


# 1. 三种档位都是涂鸦页
for 档 in ("幼儿", "少年", "青年"):
    页, 得档 = 页面类型(f"特殊声明 {档}\n\n我要在屏幕显示你好\n")
    验(f"第 1 行写 {档} → 涂鸦页", 页 == "涂鸦页" and 得档 == 档, f"{页}/{得档}")

# 2. 声明不在第 1 行（前面有注释、有代码）→ 一律工程文件
验("注释在前 → 工程文件", 页面类型("# 说明\n特殊声明 幼儿\n")[0] == "工程文件")
验("代码在前 → 工程文件", 页面类型('显示 "先"\n特殊声明 幼儿\n')[0] == "工程文件")
验("空行在前 → 工程文件", 页面类型("\n特殊声明 幼儿\n")[0] == "工程文件")

# 3. 没有声明 → 工程文件
验("没声明 → 工程文件", 页面类型('显示 "你好"\n')[0] == "工程文件")
验("空文件 → 工程文件", 页面类型("")[0] == "工程文件")

# 4. 声明写错档位 → 不当涂鸦页（交给语法去报「只认三档」）
验("档位写错 → 工程文件", 页面类型("特殊声明 大人\n")[0] == "工程文件")

# 5. 工程文件里写人话：照旧是错，不许偷偷宽容
try:
    跑源('我要在屏幕显示你好\n', "<页面测试>", io.StringIO())
    验("工程文件里写人话要报错", False, "居然跑通了")
except 幼雅错误 as e:
    验("工程文件里写人话要报错", True)

# 6. 涂鸦页：同样的句子能跑
缓 = io.StringIO()
跑源(转义("特殊声明 幼儿\n我要在屏幕显示你好\n")["代码"], "<页面测试>", 缓)
验("涂鸦页里同一句能跑", 缓.getvalue() == "你好\n", 缓.getvalue())

# 7. CLI：没声明的文件，`zwyy 助写` 拒绝动手（退出码 2，话说清楚）
目 = tempfile.mkdtemp()
工程 = os.path.join(目, "工程.zwyy")
open(工程, "w", encoding="utf-8").write('显示 "你好"\n')
r = subprocess.run([sys.executable, "-X", "utf8", os.path.join(根, "幼雅.py"),
                    "助写", 工程], capture_output=True, text=True, encoding="utf-8")
验("CLI 拒绝给工程文件转义", r.returncode == 2 and "不是涂鸦页" in r.stderr,
   f"码={r.returncode} 错={r.stderr[:60]}")

涂 = os.path.join(目, "涂鸦.zwyy")
open(涂, "w", encoding="utf-8").write("特殊声明 幼儿\n\n我要在屏幕显示你好\n")
r = subprocess.run([sys.executable, "-X", "utf8", os.path.join(根, "幼雅.py"),
                    "助写", 涂], capture_output=True, text=True, encoding="utf-8")
验("CLI 给涂鸦页转义成功", r.returncode == 0 and '显示 "你好"' in r.stderr,
   f"码={r.returncode} 错={r.stderr[:80]}")

print(f"\n页面判定自测：{通过} 过 / {失败} 挂")
sys.exit(1 if 失败 else 0)
