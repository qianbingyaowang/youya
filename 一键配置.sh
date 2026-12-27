#!/bin/sh
# 幼雅 一键配置（Linux / macOS）：看缺什么，能修的自动修。
cd "$(dirname "$0")" || exit 1

PY=""
for c in "./python/bin/python3" "./python/bin/python"; do
    if [ -x "$c" ]; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
    for c in python3 python; do
        if command -v "$c" >/dev/null 2>&1; then PY="$c"; break; fi
    done
fi

if [ -z "$PY" ]; then
    echo
    echo "  [!] 没找到 python3，幼雅 跑不起来。"
    echo
    echo "  Debian/Ubuntu：sudo apt install python3 python3-tk"
    echo "  Fedora：       sudo dnf install python3 python3-tkinter"
    echo "  macOS：        brew install python python-tk"
    echo
    echo "  装完再跑一次 sh 一键配置.sh"
    echo
    exit 1
fi

"$PY" -u -m zwyy 环境 --修
结果=$?

if [ -t 0 ]; then
    printf "\nPress Enter to close ... "
    read -r _
fi
exit $结果
