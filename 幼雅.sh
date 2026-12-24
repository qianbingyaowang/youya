#!/bin/sh
# 幼雅（zwyy）launcher for Linux / macOS.
# Logic is ASCII-only; all the Chinese wording is printed by Python,
# so a terminal with any locale still behaves.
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
    echo ""
    echo "  [!] Python 3.9+ not found."
    echo "      macOS:        brew install python-tk    (or the python.org installer)"
    echo "      Debian/Ubuntu: sudo apt install python3 python3-tk"
    echo ""
    if [ -f README.md ]; then
        if command -v xdg-open >/dev/null 2>&1; then xdg-open README.md >/dev/null 2>&1; fi
        if command -v open >/dev/null 2>&1; then open README.md >/dev/null 2>&1; fi
    fi
    exit 2
fi

if ! "$PY" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)" >/dev/null 2>&1; then
    echo "  [!] Python too old, 3.9 or newer required. Yours:"
    "$PY" -V
    exit 3
fi

if [ "$#" -eq 0 ]; then
    exec "$PY" -u -m zwyy repl
fi

case "$1" in
    *.zwyy) exec "$PY" -u -m zwyy run "$@" ;;
    *)      exec "$PY" -u -m zwyy "$@" ;;
esac
