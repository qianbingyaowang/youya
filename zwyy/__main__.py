# -*- coding: utf-8 -*-
"""支持 `python -m zwyy`。批处理脚本走这条路径，避免中文文件名在 cmd 里的编码问题。"""

import sys

from .cli import 主

if __name__ == "__main__":
    sys.exit(主(sys.argv[1:]))
