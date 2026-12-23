# -*- coding: utf-8 -*-
"""抓「幼雅 IDE」窗口图（PrintWindow，保留真实像素）"""
import ctypes
from ctypes import wintypes
import sys
from PIL import Image

ctypes.windll.shcore.SetProcessDpiAwareness(1)

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

标题含 = sys.argv[1] if len(sys.argv) > 1 else "幼雅 IDE"
输出 = sys.argv[2] if len(sys.argv) > 2 else r"D:\dev\tmp\_shot.png"

结果 = []


def 回调(hwnd, lparam):
    if not user32.IsWindowVisible(hwnd):
        return True
    长 = user32.GetWindowTextLengthW(hwnd)
    if 长 <= 0:
        return True
    缓冲 = ctypes.create_unicode_buffer(长 + 1)
    user32.GetWindowTextW(hwnd, 缓冲, 长 + 1)
    if 标题含 in 缓冲.value:
        结果.append((hwnd, 缓冲.value))
    return True


枚举类型 = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows(枚举类型(回调), 0)

if not 结果:
    print("没找到窗口")
    sys.exit(1)

hwnd, 标题 = 结果[0]
print("窗口：", 标题, hwnd)

矩形 = wintypes.RECT()
user32.GetWindowRect(hwnd, ctypes.byref(矩形))
宽, 高 = 矩形.right - 矩形.left, 矩形.bottom - 矩形.top
print("尺寸：", 宽, 高)

hdc = user32.GetWindowDC(hwnd)
mdc = gdi32.CreateCompatibleDC(hdc)
位图 = gdi32.CreateCompatibleBitmap(hdc, 宽, 高)
gdi32.SelectObject(mdc, 位图)
user32.PrintWindow(hwnd, mdc, 2)

class 位图信息头(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]

信息 = 位图信息头()
信息.biSize = ctypes.sizeof(位图信息头)
信息.biWidth = 宽
信息.biHeight = -高          # 负值 = 自上而下
信息.biPlanes = 1
信息.biBitCount = 32
信息.biCompression = 0

像素 = ctypes.create_string_buffer(宽 * 高 * 4)
gdi32.GetDIBits(mdc, 位图, 0, 高, 像素, ctypes.byref(信息), 0)

图 = Image.frombuffer("RGBA", (宽, 高), 像素, "raw", "BGRA", 0, 1).convert("RGB")
图.save(输出)
print("已保存：", 输出, 图.size)

gdi32.DeleteObject(位图)
gdi32.DeleteDC(mdc)
user32.ReleaseDC(hwnd, hdc)
