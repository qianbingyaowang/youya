#!/bin/sh
# 幼雅 IDE launcher for Linux / macOS.
cd "$(dirname "$0")" || exit 1

PY=""
for c in "./python/bin/python3" "./python/bin/python3.12" "./python/bin/python3.11" "./python/bin/python"; do
    if [ -x "$c" ]; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
    for c in python3 python; do
        if command -v "$c" >/dev/null 2>&1; then PY="$c"; break; fi
    done
fi

if [ -z "$PY" ]; then
    echo "  [!] python3 not found. macOS: brew install python-tk ; Debian/Ubuntu: sudo apt install python3 python3-tk"
    exit 2
fi

if ! "$PY" -c "import tkinter" >/dev/null 2>&1; then
    echo "  [!] tkinter is missing (the IDE needs it)."
    echo "      Debian/Ubuntu: sudo apt install python3-tk"
    echo "      Fedora:        sudo dnf install python3-tkinter"
    echo "      macOS:         brew install python-tk"
    exit 3
fi

for f in IDE/*.pyw; do
    [ -f "$f" ] && exec "$PY" "$f"
done

echo "  [!] IDE/*.pyw not found next to this script."
exit 4
