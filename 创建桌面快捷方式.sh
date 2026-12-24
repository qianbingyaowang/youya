#!/bin/sh
# 幼雅：给 Linux / macOS 建桌面图标（Windows 请用 创建桌面快捷方式.bat）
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
    echo "  [!] python3 not found, cannot create the desktop entries."
    exit 2
fi

"$PY" -u tools/make_shortcut.py "$@"
结果=$?

if [ -t 0 ]; then
    printf "\nPress Enter to close ... "
    read -r _
fi
exit $结果
