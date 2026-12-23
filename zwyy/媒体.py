# -*- coding: utf-8 -*-
"""幼雅 · 媒体（图像 + 声音）

不装 Pillow 也能干活的最小一套：

    图像.尺寸("照片.png")            # → 【宽，高】
    图 = 图像.读BMP("图.bmp")        # → 【“宽”：…，“高”：…，“像素”：…】
    图像.写BMP("新.bmp", 宽, 高, 像素)
    图像.灰度(图)                    # → 新的图
    声音.响铃()                     # 叮一声
    声音.播放("歌.wav")

像素是整数列表，一个整数一个颜色 `0xRRGGBB`，按行从左到右排。
`图像.取(图, x, y)` / `图像.放(图, x, y, 颜色)` 是给人用的读写入口，
不用自己算 `y * 宽 + x`。
"""

import struct
import zlib

from .值 import 内置函数, 模块, 类型名
from .内置 import _错, _个


# ---------------------------------------------------------------- PNG/GIF/BMP 尺寸

def _尺寸PNG(头):
    if 头[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    宽, 高 = struct.unpack(">II", 头[16:24])
    return 宽, 高


def _尺寸GIF(头):
    if 头[:6] not in (b"GIF87a", b"GIF89a"):
        return None
    宽, 高 = struct.unpack("<HH", 头[6:10])
    return 宽, 高


def _尺寸BMP(头):
    if 头[:2] != b"BM":
        return None
    宽, 高 = struct.unpack("<ii", 头[18:26])
    return abs(宽), abs(高)


def _尺寸JPEG(数据):
    if 数据[:2] != b"\xff\xd8":
        return None
    i = 2
    n = len(数据)
    while i + 9 < n:
        if 数据[i] != 0xFF:
            i += 1
            continue
        标 = 数据[i + 1]
        if 标 in (0xD8, 0xD9) or 0xD0 <= 标 <= 0xD7:
            i += 2
            continue
        段长 = struct.unpack(">H", 数据[i + 2:i + 4])[0]
        if 0xC0 <= 标 <= 0xCF and 标 not in (0xC4, 0xC8, 0xCC):
            高, 宽 = struct.unpack(">HH", 数据[i + 5:i + 9])
            return 宽, 高
        i += 2 + 段长
    return None


def _读BMP像素(数据):
    if 数据[:2] != b"BM":
         raise ValueError("不是 BMP 文件")
    偏移 = struct.unpack("<I", 数据[10:14])[0]
    宽, 高 = struct.unpack("<ii", 数据[18:26])
    位深 = struct.unpack("<H", 数据[28:30])[0]
    if 位深 not in (24, 32):
        raise ValueError(f"只认 24/32 位 BMP，这个是 {位深} 位")
    朝上 = 高 < 0
    高 = abs(高)
    每行 = ((宽 * 位深 // 8) + 3) // 4 * 4
    像素 = [0] * (宽 * 高)
    for 行 in range(高):
        源行 = 行 if 朝上 else (高 - 1 - 行)
        基 = 偏移 + 源行 * 每行
        目标 = 行 * 宽
        for 列 in range(宽):
            位 = 基 + 列 * (位深 // 8)
            b, g, r = 数据[位], 数据[位 + 1], 数据[位 + 2]
            像素[目标 + 列] = (r << 16) | (g << 8) | b
    return 宽, 高, 像素


def _写BMP(路径, 宽, 高, 像素):
    每行 = (宽 * 3 + 3) // 4 * 4
    数据长 = 每行 * 高
    头 = b"BM" + struct.pack("<IHHI", 14 + 40 + 数据长, 0, 0, 14 + 40)
    信息 = struct.pack("<IiiHHIIiiII", 40, 宽, 高, 1, 24, 0, 数据长,
                       2835, 2835, 0, 0)
    体 = bytearray()
    for 行 in range(高 - 1, -1, -1):
        段 = bytearray()
        基 = 行 * 宽
        for 列 in range(宽):
            c = 像素[基 + 列]
            段 += bytes((c & 0xFF, (c >> 8) & 0xFF, (c >> 16) & 0xFF))
        段 += b"\x00" * (每行 - len(段))
        体 += 段
    with open(路径, "wb") as f:
        f.write(头 + 信息 + bytes(体))


# ---------------------------------------------------------------- PNG 读 / 写（0.11.0）

_PNG签名 = b"\x89PNG\r\n\x1a\n"


def _PNG块(型, 数据):
    return (struct.pack(">I", len(数据)) + 型 + 数据
            + struct.pack(">I", zlib.crc32(型 + 数据) & 0xFFFFFFFF))


def _写PNG(路径, 宽, 高, 像素):
    """8 位真彩色（RGB），逐行过滤方式 0 —— 兼容性最好，任何看图软件都认。"""
    体 = bytearray()
    for y in range(高):
        基 = y * 宽
        体.append(0)                     # 过滤方式：none
        for x in range(宽):
            c = 像素[基 + x]
            体 += bytes(((c >> 16) & 0xFF, (c >> 8) & 0xFF, c & 0xFF))
    头 = struct.pack(">IIBBBBB", 宽, 高, 8, 2, 0, 0, 0)
    with open(路径, "wb") as f:
        f.write(_PNG签名)
        f.write(_PNG块(b"IHDR", 头))
        f.write(_PNG块(b"IDAT", zlib.compress(bytes(体), 6)))
        f.write(_PNG块(b"IEND", b""))


def _paeth(左, 上, 左上):
    p = 左 + 上 - 左上
    pa, pb, pc = abs(p - 左), abs(p - 上), abs(p - 左上)
    if pa <= pb and pa <= pc:
        return 左
    return 上 if pb <= pc else 左上


def _读PNG像素(数据):
    if 数据[:8] != _PNG签名:
        raise ValueError("不是 PNG 文件")
    i = 8
    宽 = 高 = 位深 = 色型 = 隔行 = None
    调色板 = None
    压缩体 = bytearray()
    n = len(数据)
    while i + 8 <= n:
        长 = struct.unpack(">I", 数据[i:i + 4])[0]
        型 = 数据[i + 4:i + 8]
        体 = 数据[i + 8:i + 8 + 长]
        i += 12 + 长
        if 型 == b"IHDR":
            宽, 高, 位深, 色型, _, _, 隔行 = struct.unpack(">IIBBBBB", 体)
        elif 型 == b"PLTE":
            调色板 = 体
        elif 型 == b"IDAT":
            压缩体 += 体
        elif 型 == b"IEND":
            break
    if None in (宽, 高):
        raise ValueError("缺 IHDR 头")
    if 位深 != 8:
        raise ValueError(f"只认 8 位 PNG，这个是 {位深} 位（用看图软件另存成 8 位）")
    if 隔行:
        raise ValueError("隔行（interlaced）PNG 还不支持，另存成非隔行再试")
    通道 = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(色型)
    if 通道 is None:
        raise ValueError(f"不认的 PNG 颜色类型 {色型}")
    if 色型 == 3 and not 调色板:
        raise ValueError("调色板 PNG 缺 PLTE")
    原 = zlib.decompress(bytes(压缩体))
    每行 = 宽 * 通道
    上一行 = bytearray(每行)
    像素 = [0] * (宽 * 高)
    位 = 0
    for y in range(高):
        滤 = 原[位]
        位 += 1
        行 = bytearray(原[位:位 + 每行])
        位 += 每行
        if 滤 == 0:
            pass
        elif 滤 == 1:
            for x in range(通道, 每行):
                行[x] = (行[x] + 行[x - 通道]) & 0xFF
        elif 滤 == 2:
            for x in range(每行):
                行[x] = (行[x] + 上一行[x]) & 0xFF
        elif 滤 == 3:
            for x in range(每行):
                左 = 行[x - 通道] if x >= 通道 else 0
                行[x] = (行[x] + ((左 + 上一行[x]) >> 1)) & 0xFF
        elif 滤 == 4:
            for x in range(每行):
                左 = 行[x - 通道] if x >= 通道 else 0
                上 = 上一行[x]
                左上 = 上一行[x - 通道] if x >= 通道 else 0
                行[x] = (行[x] + _paeth(左, 上, 左上)) & 0xFF
        else:
            raise ValueError(f"第 {y + 1} 行用了不认的过滤方式 {滤}")
        上一行 = 行
        基 = y * 宽
        if 通道 == 1:
            for x in range(宽):
                v = 行[x]
                if 色型 == 3:
                    k = v * 3
                    if k + 2 >= len(调色板):
                        raise ValueError("调色板索引越界")
                    r, g, b = 调色板[k], 调色板[k + 1], 调色板[k + 2]
                else:
                    r = g = b = v
                像素[基 + x] = (r << 16) | (g << 8) | b
        elif 通道 == 2:
            for x in range(宽):
                v = 行[x * 2]
                像素[基 + x] = (v << 16) | (v << 8) | v
        elif 通道 == 3:
            for x in range(宽):
                k = x * 3
                像素[基 + x] = (行[k] << 16) | (行[k + 1] << 8) | 行[k + 2]
        else:
            for x in range(宽):
                k = x * 4
                像素[基 + x] = (行[k] << 16) | (行[k + 1] << 8) | 行[k + 2]
    return 宽, 高, 像素


# ---------------------------------------------------------------- JPEG 写（0.11.0）
#
# 纯 Python 的基线（baseline）编码器：4:4:4、8 位、标准量化表（按质量缩放）。
# 熵编码用**自家 Huffman 表**——符号一律 8 位定长码，好处是不用背标准码表，
# 代价是文件比 libjpeg 大约多一成。看图软件、浏览器、Office 都能正常打开。

_锯齿 = [
    0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5,
    12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28,
    35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51,
    58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63,
]

_亮度量化 = [
    16, 11, 10, 16, 24, 40, 51, 61,
    12, 12, 14, 19, 26, 58, 60, 55,
    14, 13, 16, 24, 40, 57, 69, 56,
    14, 17, 22, 29, 51, 87, 80, 62,
    18, 22, 37, 56, 68, 109, 103, 77,
    24, 35, 55, 64, 81, 104, 113, 92,
    49, 64, 78, 87, 103, 121, 120, 101,
    72, 92, 95, 98, 112, 100, 103, 99,
]

_色度量化 = [
    17, 18, 24, 47, 99, 99, 99, 99,
    18, 21, 26, 66, 99, 99, 99, 99,
    24, 26, 56, 99, 99, 99, 99, 99,
    47, 66, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99,
]


_DC亮度位 = [0, 1, 5, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0]
_DC亮度值 = list(range(12))

_DC色度位 = [0, 3, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0]
_DC色度值 = list(range(12))

_AC亮度位 = [0x00, 0x02, 0x01, 0x03, 0x03, 0x02, 0x04, 0x03,
            0x05, 0x05, 0x04, 0x04, 0x00, 0x00, 0x01, 0x7D]
_AC亮度值 = [
    0x01, 0x02, 0x03, 0x00, 0x04, 0x11, 0x05, 0x12,
    0x21, 0x31, 0x41, 0x06, 0x13, 0x51, 0x61, 0x07,
    0x22, 0x71, 0x14, 0x32, 0x81, 0x91, 0xA1, 0x08,
    0x23, 0x42, 0xB1, 0xC1, 0x15, 0x52, 0xD1, 0xF0,
    0x24, 0x33, 0x62, 0x72, 0x82, 0x09, 0x0A, 0x16,
    0x17, 0x18, 0x19, 0x1A, 0x25, 0x26, 0x27, 0x28,
    0x29, 0x2A, 0x34, 0x35, 0x36, 0x37, 0x38, 0x39,
    0x3A, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48, 0x49,
    0x4A, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59,
    0x5A, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68, 0x69,
    0x6A, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79,
    0x7A, 0x83, 0x84, 0x85, 0x86, 0x87, 0x88, 0x89,
    0x8A, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98,
    0x99, 0x9A, 0xA2, 0xA3, 0xA4, 0xA5, 0xA6, 0xA7,
    0xA8, 0xA9, 0xAA, 0xB2, 0xB3, 0xB4, 0xB5, 0xB6,
    0xB7, 0xB8, 0xB9, 0xBA, 0xC2, 0xC3, 0xC4, 0xC5,
    0xC6, 0xC7, 0xC8, 0xC9, 0xCA, 0xD2, 0xD3, 0xD4,
    0xD5, 0xD6, 0xD7, 0xD8, 0xD9, 0xDA, 0xE1, 0xE2,
    0xE3, 0xE4, 0xE5, 0xE6, 0xE7, 0xE8, 0xE9, 0xEA,
    0xF1, 0xF2, 0xF3, 0xF4, 0xF5, 0xF6, 0xF7, 0xF8,
    0xF9, 0xFA,
]

_AC色度位 = [0x00, 0x02, 0x01, 0x02, 0x04, 0x04, 0x03, 0x04,
            0x07, 0x05, 0x04, 0x04, 0x00, 0x01, 0x02, 0x77]
_AC色度值 = [
    0x00, 0x01, 0x02, 0x03, 0x11, 0x04, 0x05, 0x21,
    0x31, 0x06, 0x12, 0x41, 0x51, 0x07, 0x61, 0x71,
    0x13, 0x22, 0x32, 0x81, 0x08, 0x14, 0x42, 0x91,
    0xA1, 0xB1, 0xC1, 0x09, 0x23, 0x33, 0x52, 0xF0,
    0x15, 0x62, 0x72, 0xD1, 0x0A, 0x16, 0x24, 0x34,
    0xE1, 0x25, 0xF1, 0x17, 0x18, 0x19, 0x1A, 0x26,
    0x27, 0x28, 0x29, 0x2A, 0x35, 0x36, 0x37, 0x38,
    0x39, 0x3A, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48,
    0x49, 0x4A, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58,
    0x59, 0x5A, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68,
    0x69, 0x6A, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78,
    0x79, 0x7A, 0x82, 0x83, 0x84, 0x85, 0x86, 0x87,
    0x88, 0x89, 0x8A, 0x92, 0x93, 0x94, 0x95, 0x96,
    0x97, 0x98, 0x99, 0x9A, 0xA2, 0xA3, 0xA4, 0xA5,
    0xA6, 0xA7, 0xA8, 0xA9, 0xAA, 0xB2, 0xB3, 0xB4,
    0xB5, 0xB6, 0xB7, 0xB8, 0xB9, 0xBA, 0xC2, 0xC3,
    0xC4, 0xC5, 0xC6, 0xC7, 0xC8, 0xC9, 0xCA, 0xD2,
    0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0xD8, 0xD9, 0xDA,
    0xE2, 0xE3, 0xE4, 0xE5, 0xE6, 0xE7, 0xE8, 0xE9,
    0xEA, 0xF2, 0xF3, 0xF4, 0xF5, 0xF6, 0xF7, 0xF8,
    0xF9, 0xFA,
]


def _建码表(位们, 值们):
    """JPEG 的规范 Huffman 码表：符号 → (码, 码长)。"""
    码 = {}
    当前 = 0
    k = 0
    for 长 in range(1, 17):
        for _ in range(位们[长 - 1]):
            码[值们[k]] = (当前, 长)
            当前 += 1
            k += 1
        当前 <<= 1
    return 码


_DC亮 = _建码表(_DC亮度位, _DC亮度值)
_DC色 = _建码表(_DC色度位, _DC色度值)
_AC亮 = _建码表(_AC亮度位, _AC亮度值)
_AC色 = _建码表(_AC色度位, _AC色度值)


def _DCT矩阵():
    import math
    表 = []
    for u in range(8):
        cu = math.sqrt(1 / 8) if u == 0 else math.sqrt(2 / 8)
        行 = [cu * math.cos((2 * x + 1) * u * math.pi / 16) for x in range(8)]
        表.append(行)
    return 表


_DCT = _DCT矩阵()


def _量化表(标准, 质量):
    质量 = max(1, min(100, int(质量)))
    倍 = 5000 // 质量 if 质量 < 50 else 200 - 质量 * 2
    表 = []
    for v in 标准:
        q = (v * 倍 + 50) // 100
        表.append(max(1, min(255, q)))
    return 表


def _位长(v):
    v = abs(v)
    n = 0
    while v:
        n += 1
        v >>= 1
    return n


def _写JPEG(路径, 宽, 高, 像素, 质量=85):
    亮表 = _量化表(_亮度量化, 质量)
    色表 = _量化表(_色度量化, 质量)

    def 段(标记, 体):
        return b"\xff" + bytes((标记,)) + struct.pack(">H", len(体) + 2) + 体

    # ---- DQT：两张量化表，都按锯齿序写 ----
    dqt = bytearray()
    for 号, 表 in ((0, 亮表), (1, 色表)):
        dqt.append(号)
        dqt += bytes(表[z] for z in _锯齿)

    # ---- DHT：四张标准 Huffman 表（亮度/色度 × DC/AC） ----
    dht = bytearray()
    for 类号, 位们, 值们 in ((0x00, _DC亮度位, _DC亮度值),
                            (0x10, _AC亮度位, _AC亮度值),
                            (0x01, _DC色度位, _DC色度值),
                            (0x11, _AC色度位, _AC色度值)):
        dht.append(类号)
        dht += bytes(位们)
        dht += bytes(值们)

    # ---- SOF0 ----
    sof = (bytes((8,)) + struct.pack(">HH", 高, 宽) + bytes((3,))
           + bytes((1, 0x11, 0)) + bytes((2, 0x11, 1)) + bytes((3, 0x11, 1)))

    # ---- SOS：Y 用 0 号表，Cb/Cr 用 1 号表 ----
    sos = (bytes((3,)) + bytes((1, 0x00)) + bytes((2, 0x11)) + bytes((3, 0x11))
           + bytes((0, 63, 0)))

    位箱 = bytearray()
    缓存 = [0, 0]                 # [当前字节, 已填几位]

    def 写位(值, 长):
        for k in range(长 - 1, -1, -1):
            缓存[0] = (缓存[0] << 1) | ((值 >> k) & 1)
            缓存[1] += 1
            if 缓存[1] == 8:
                位箱.append(缓存[0])
                if 缓存[0] == 0xFF:
                    位箱.append(0x00)      # 字节填充，别让解码器看成标记
                缓存[0] = 0
                缓存[1] = 0

    def 写符号(表, 符):
        项 = 表.get(符)
        if 项 is None:
            写位(0, 0)                        # 不该发生，稳妥起见什么都不写
            return
        写位(项[0], 项[1])

    def 写数(值, 类):                    # JPEG 的「category + 附加位」
        if 类 == 0:
            return
        if 值 < 0:
            值 = 值 + (1 << 类) - 1
        写位(值 & ((1 << 类) - 1), 类)

    def 块编码(块, 量化, 上次DC, DC表, AC表):
        系数 = []
        for u in range(8):
            行 = []
            上 = _DCT[u]
            for v in range(8):
                下 = _DCT[v]
                和 = 0.0
                for y in range(8):
                    源行 = 块[y]
                    内 = (源行[0] * 下[0] + 源行[1] * 下[1] + 源行[2] * 下[2]
                          + 源行[3] * 下[3] + 源行[4] * 下[4] + 源行[5] * 下[5]
                          + 源行[6] * 下[6] + 源行[7] * 下[7])
                    和 += 内 * 上[y]
                行.append(int(round(和 / 量化[u * 8 + v])))
            系数.append(行)
        平坦 = [0] * 64
        for v in range(8):
            for x in range(8):
                平坦[v * 8 + x] = 系数[v][x]
        序 = [平坦[z] for z in _锯齿]
        差 = 序[0] - 上次DC
        类 = _位长(差)
        写符号(DC表, 类)
        写数(差, 类)
        零 = 0
        for k in range(1, 64):
            v = 序[k]
            if v == 0:
                零 += 1
                continue
            while 零 > 15:
                写符号(AC表, 0xF0)
                零 -= 16
            类 = _位长(v)
            写符号(AC表, (零 << 4) | 类)
            写数(v, 类)
            零 = 0
        if 零 > 0:
            写符号(AC表, 0x00)
        return 序[0]

    上次 = [0, 0, 0]
    for 起y in range(0, 高, 8):
        for 起x in range(0, 宽, 8):
            块Y = [[0.0] * 8 for _ in range(8)]
            块Cb = [[0.0] * 8 for _ in range(8)]
            块Cr = [[0.0] * 8 for _ in range(8)]
            for y in range(8):
                sy = min(高 - 1, 起y + y)
                基 = sy * 宽
                for x in range(8):
                    sx = min(宽 - 1, 起x + x)
                    c = 像素[基 + sx]
                    r = (c >> 16) & 0xFF
                    g = (c >> 8) & 0xFF
                    b = c & 0xFF
                    块Y[y][x] = 0.299 * r + 0.587 * g + 0.114 * b - 128.0
                    块Cb[y][x] = -0.168736 * r - 0.331264 * g + 0.5 * b
                    块Cr[y][x] = 0.5 * r - 0.418688 * g - 0.081312 * b
            上次[0] = 块编码(块Y, 亮表, 上次[0], _DC亮, _AC亮)
            上次[1] = 块编码(块Cb, 色表, 上次[1], _DC色, _AC色)
            上次[2] = 块编码(块Cr, 色表, 上次[2], _DC色, _AC色)

    if 缓存[1]:                        # 收尾：把没满的字节补 1 再写出
        写位((1 << (8 - 缓存[1])) - 1, 8 - 缓存[1])

    with open(路径, "wb") as f:
        f.write(b"\xff\xd8")
        f.write(段(0xDB, bytes(dqt)))
        f.write(段(0xC0, sof))
        f.write(段(0xC4, dht))
        f.write(段(0xDA, sos))
        f.write(bytes(位箱))
        f.write(b"\xff\xd9")


def _要图(I, 节点, 对象):
    if not (isinstance(对象, dict) and "像素" in 对象):
        _错(I, 节点,
            f"这里要一张图（`图像.读BMP` 或 `图像.新建` 的返回值），这里是「{类型名(对象)}」",
            "先 图 = 图像.新建(宽，高)，再画")
    return 对象


def _模块图像(I):
    def 尺寸(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "尺寸")
        路径 = 参[0]
        if not isinstance(路径, str):
            _错(I2, 节点, "`尺寸` 要文件路径（文本）")
        try:
            with open(路径, "rb") as f:
                头 = f.read(32)
                全部 = 头
                if 头[:2] == b"\xff\xd8":
                    f.seek(0)
                    全部 = f.read(256 * 1024)
        except OSError as e:
            _错(I2, 节点, f"图片打不开：{e}", "检查路径和文件名对不对")
        结果 = _尺寸PNG(头) or _尺寸GIF(头) or _尺寸BMP(头) or _尺寸JPEG(全部)
        if 结果 is None:
            _错(I2, 节点, "认不出这个图片格式",
                "现在认 PNG / GIF / BMP / JPEG 的头；别的格式先用 `图像.读BMP` 转一下")
        return [结果[0], 结果[1]]

    def 新建(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 3, "新建")
        宽, 高 = 参[0], 参[1]
        底色 = 参[2] if len(参) > 2 else 0xFFFFFF
        if not isinstance(宽, int) or not isinstance(高, int) or 宽 <= 0 or 高 <= 0:
            _错(I2, 节点, "`新建` 的宽高要正整数",
                "比如 图 = 图像.新建(200，100)")
        if 宽 * 高 > 40000000:
            _错(I2, 节点, f"{宽}×{高} 太大了（超过四千万像素）",
                "先做小一点，或者分块处理")
        return {"宽": 宽, "高": 高, "像素": [底色] * (宽 * 高)}

    def 读BMP(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "读BMP")
        路径 = 参[0]
        try:
            with open(路径, "rb") as f:
                数据 = f.read()
        except OSError as e:
            _错(I2, 节点, f"BMP 打不开：{e}")
        try:
            宽, 高, 像素 = _读BMP像素(数据)
        except (ValueError, struct.error) as e:
            _错(I2, 节点, f"这个 BMP 读不了：{e}",
                "用画图/PS 另存成「24 位 BMP」再试")
        return {"宽": 宽, "高": 高, "像素": 像素}

    def 写PNG(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 2, "写PNG")
        路径 = 参[0]
        if not isinstance(路径, str):
            _错(I2, 节点, "`写PNG` 的第一个参数要文件路径（文本）")
        图 = _要图(I2, 节点, 参[1])
        宽, 高, 像素 = 图["宽"], 图["高"], 图["像素"]
        if not isinstance(像素, list) or len(像素) != 宽 * 高:
            _错(I2, 节点, f"像素个数不对：{宽}×{高} 应该有 {宽 * 高} 个")
        try:
            _写PNG(路径, 宽, 高, 像素)
        except OSError as e:
             _错(I2, 节点, f"PNG 写不出去：{e}", "检查目标目录存不存在、有没有写权限")
        return None

    def 读PNG(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "读PNG")
        路径 = 参[0]
        try:
            with open(路径, "rb") as f:
                数据 = f.read()
        except OSError as e:
            _错(I2, 节点, f"PNG 打不开：{e}")
        try:
            宽, 高, 像素 = _读PNG像素(数据)
        except (ValueError, struct.error, zlib.error) as e:
            _错(I2, 节点, f"这个 PNG 读不了：{e}",
                "另存成 8 位、非隔行的 PNG 再试")
        return {"宽": 宽, "高": 高, "像素": 像素}

    def 写JPEG(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 3, "写JPEG")
        路径 = 参[0]
        if not isinstance(路径, str):
            _错(I2, 节点, "`写JPEG` 的第一个参数要文件路径（文本）")
        图 = _要图(I2, 节点, 参[1])
        质量 = 参[2] if len(参) > 2 else 85
        if not isinstance(质量, int) or isinstance(质量, bool) or not (1 <= 质量 <= 100):
            _错(I2, 节点, "质量要 1～100 的整数（85 最常用，100 最清楚）")
        宽, 高, 像素 = 图["宽"], 图["高"], 图["像素"]
        if 宽 * 高 > 4000000:
            _错(I2, 节点, f"{宽}×{高} 太大，纯 Python 编码会慢（上限四百万像素）",
                "先 图像.缩小 一下，或者用 PNG")
        try:
            _写JPEG(路径, 宽, 高, 像素, 质量)
        except OSError as e:
            _错(I2, 节点, f"JPEG 写不出去：{e}", "检查目标目录存不存在、有没有写权限")
        return None

    def 读图(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "读图")
        import os
        路径 = 参[0]
        if not isinstance(路径, str):
            _错(I2, 节点, "`读图` 要文件路径（文本）")
        后缀 = os.path.splitext(路径)[1].lower()
        if 后缀 == ".bmp":
            return 读BMP(I2, 参, 标, 节点)
        if 后缀 == ".png":
            return 读PNG(I2, 参, 标, 节点)
        _错(I2, 节点, f"`读图` 现在能读 BMP 和 PNG，读不了 {后缀 or '这种'}",
            "JPEG 目前只能写（图像.写JPEG），读的话先用看图软件转成 PNG")

    def 存图(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 3, "存图")
        import os
        路径 = 参[0]
        if not isinstance(路径, str):
            _错(I2, 节点, "`存图` 的第一个参数要文件路径（文本）")
        后缀 = os.path.splitext(路径)[1].lower()
        if 后缀 == ".bmp":
            return 写BMP(I2, [路径, 参[1]], 标, 节点)
        if 后缀 == ".png":
            return 写PNG(I2, [路径, 参[1]], 标, 节点)
        if 后缀 in (".jpg", ".jpeg"):
            return 写JPEG(I2, [路径, 参[1]] + ([参[2]] if len(参) > 2 else []), 标, 节点)
        _错(I2, 节点, f"`存图` 只认 .bmp / .png / .jpg，这里是「{后缀 or '没有后缀'}」",
            "比如 图像.存图(\"结果.png\"，图)")

    def 写BMP(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 4, "写BMP")
        路径 = 参[0]
        if len(参) == 2:
            图 = _要图(I2, 节点, 参[1])
            宽, 高, 像素 = 图["宽"], 图["高"], 图["像素"]
        else:
            图 = None
            宽, 高, 像素 = 参[1], 参[2], 参[3] if len(参) > 3 else None
            if 像素 is None:
                _错(I2, 节点, "`写BMP` 要么给（路径，图），要么给（路径，宽，高，像素）")
        if not isinstance(像素, list) or len(像素) != 宽 * 高:
            _错(I2, 节点, f"像素个数不对：{宽}×{高} 应该有 {宽 * 高} 个，这里是 "
                          f"{len(像素) if isinstance(像素, list) else '非列表'}",
                "像素是按行从左到右排的一维列表")
        try:
            _写BMP(路径, 宽, 高, 像素)
        except OSError as e:
            _错(I2, 节点, f"BMP 写不出去：{e}", "检查目标目录存不存在、有没有写权限")
        return None

    def 取(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 3, 3, "取")
        图 = _要图(I2, 节点, 参[0])
        x, y = 参[1], 参[2]
        if not (0 <= x < 图["宽"] and 0 <= y < 图["高"]):
            _错(I2, 节点, f"坐标 ({x},{y}) 在图外面（图是 {图['宽']}×{图['高']}）",
                "坐标从左上角 (0,0) 起算")
        return 图["像素"][y * 图["宽"] + x]

    def 放(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 4, 4, "放")
        图 = _要图(I2, 节点, 参[0])
        x, y, 色 = 参[1], 参[2], 参[3]
        if not (0 <= x < 图["宽"] and 0 <= y < 图["高"]):
            _错(I2, 节点, f"坐标 ({x},{y}) 在图外面（图是 {图['宽']}×{图['高']}）")
        图["像素"][y * 图["宽"] + x] = 色 & 0xFFFFFF
        return None

    def 灰度(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "灰度")
        图 = _要图(I2, 节点, 参[0])
        新 = []
        for c in 图["像素"]:
            r, g, b = (c >> 16) & 0xFF, (c >> 8) & 0xFF, c & 0xFF
            v = (r * 299 + g * 587 + b * 114) // 1000
            新.append((v << 16) | (v << 8) | v)
        return {"宽": 图["宽"], "高": 图["高"], "像素": 新}

    def 反色(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "反色")
        图 = _要图(I2, 节点, 参[0])
        return {"宽": 图["宽"], "高": 图["高"],
                "像素": [0xFFFFFF ^ c for c in 图["像素"]]}

    def 放大(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 2, "放大")
        图 = _要图(I2, 节点, 参[0])
        倍 = 参[1]
        if not isinstance(倍, int) or 倍 <= 0:
            _错(I2, 节点, "`放大` 的倍数要正整数（最近邻放大）")
        宽, 高 = 图["宽"], 图["高"]
        新宽, 新高 = 宽 * 倍, 高 * 倍
        if 新宽 * 新高 > 40000000:
            _错(I2, 节点, "放大后太大了（超过四千万像素）")
        源 = 图["像素"]
        新 = [0] * (新宽 * 新高)
        for y in range(新高):
            源基 = (y // 倍) * 宽
            目基 = y * 新宽
            for x in range(新宽):
                新[目基 + x] = 源[源基 + (x // 倍)]
        return {"宽": 新宽, "高": 新高, "像素": 新}

    return 模块("图像", {
        "尺寸": 内置函数("尺寸", 尺寸),
        "新建": 内置函数("新建", 新建),
        "读BMP": 内置函数("读BMP", 读BMP),
        "写BMP": 内置函数("写BMP", 写BMP),
        "读PNG": 内置函数("读PNG", 读PNG),
        "写PNG": 内置函数("写PNG", 写PNG),
        "写JPEG": 内置函数("写JPEG", 写JPEG),
        "读图": 内置函数("读图", 读图),
        "存图": 内置函数("存图", 存图),
        "取": 内置函数("取", 取),
        "放": 内置函数("放", 放),
        "灰度": 内置函数("灰度", 灰度),
        "反色": 内置函数("反色", 反色),
        "放大": 内置函数("放大", 放大),
    })


def _模块声音(I):
    def 响铃(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 0, 2, "响铃")
        频率 = 参[0] if len(参) > 0 else 880
        毫秒 = 参[1] if len(参) > 1 else 200
        import sys
        if sys.platform.startswith("win"):
            import winsound
            try:
                winsound.Beep(int(频率), int(毫秒))
                return None
            except RuntimeError:
                pass
        I2.输出("\a")
        return None

    def 播放(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "播放")
        路径 = 参[0]
        if not isinstance(路径, str):
            _错(I2, 节点, "`播放` 要 wav 文件路径")
        import os
        import sys
        if not os.path.exists(路径):
            _错(I2, 节点, f"找不到这个音频文件：{路径}")
        if sys.platform.startswith("win"):
            import winsound
            try:
                winsound.PlaySound(路径, winsound.SND_FILENAME)
                return None
            except RuntimeError:
                _错(I2, 节点, "这个 wav 播不了（格式不对？）",
                    "winsound 只认 PCM wav")
        _错(I2, 节点, "播放音频目前只在 Windows 上支持",
            "Linux 下可以 系统.执行(\"aplay 文件.wav\")")

    def 提示音(I2, 参, 标, 节点):
        import sys
        if sys.platform.startswith("win"):
            import winsound
            winsound.MessageBeep()
        else:
            I2.输出("\a")
        return None

    return 模块("声音", {
        "响铃": 内置函数("响铃", 响铃),
        "播放": 内置函数("播放", 播放),
        "提示音": 内置函数("提示音", 提示音),
    })
