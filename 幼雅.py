# -*- coding: utf-8 -*-
"""幼雅启动器

用法：
    python 幼雅.py 运行 示例\你好.zwyy
    python 幼雅.py 交互
"""

import os
import sys

根 = os.path.dirname(os.path.abspath(__file__))
if 根 not in sys.path:
    sys.path.insert(0, 根)

from zwyy.cli import 主  # noqa: E402

if __name__ == "__main__":
    sys.exit(主(sys.argv[1:]))
