# -*- coding: utf-8 -*-
"""支持 `python -m zwyy`。批处理脚本走这条路径，避免中文文件名在 cmd 里的编码问题。"""

import sys

from .cli import 主, 收管道, 是断管

if __name__ == "__main__":
    try:
        sys.exit(主(sys.argv[1:]))
    except OSError as 错:
        # 下游先关管道（`| head`、`| more`）：POSIX 抛 BrokenPipeError，
        # Windows 抛 EINVAL/109/232，一律安静收场，别甩 traceback。
        if not 是断管(错):
            raise
        sys.exit(收管道(0))
    except KeyboardInterrupt:
        sys.stderr.write("\n已停下（Ctrl-C）。\n")
        sys.exit(130)
