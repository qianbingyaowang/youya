# -*- coding: utf-8 -*-
"""幼雅 · 图像模块的 C 后端实现（0.12.0）

这里放的是**原样拼进 C 源**的一段 C 代码：BMP / PNG / JPEG 全部自己来，
不依赖 Pillow，只借 zlib 做 PNG 的 DEFLATE。用法：

    from .图像C import 图像C
    出.append(图像C)          # 用到 `图像` 才拼
    参数.append("-lz")        # 同时加链接参数

和解释器（`zwyy/媒体.py`）保持同一套语义：
图 = 字典【"宽"：…，"高"：…，"像素"：整数列表】。
"""

图像C = r"""
/* ---------------- _ZY_图像：BMP / PNG / JPEG 原生实现（0.12.0） ---------------- */
#include <zlib.h>

static void zy_图错(const char *谁, zy_值 图) {
    zy_缓 b = zy_新缓();
    zy_缓写(&b, 谁);
    zy_缓写(&b, " 要一张图（`图像.新建` 或 `图像.读BMP` 的返回值），这里是：");
    zy_缓写(&b, zy_值显文(图));
    zy_致命(zy_缓取(&b));
}

static void zy_图失败(const char *做啥, const char *路径) {
    zy_缓 b = zy_新缓();
    zy_缓写(&b, 做啥);
    zy_缓写(&b, "：");
    zy_缓写(&b, 路径 ? 路径 : "");
    zy_致命(zy_缓取(&b));
}

static zy_字典 *zy_要图(zy_值 图, const char *谁) {
    if (图.kind == ZY_字典
        && zy_字典取(图.m, zy_值文("像素")).kind == ZY_列表
        && zy_字典取(图.m, zy_值文("宽")).kind == ZY_整数
        && zy_字典取(图.m, zy_值文("高")).kind == ZY_整数)
        return 图.m;
    zy_图错(谁, 图);
    return NULL;
}

static int64_t zy_图宽(zy_字典 *d) { return zy_字典取(d, zy_值文("宽")).i; }
static int64_t zy_图高(zy_字典 *d) { return zy_字典取(d, zy_值文("高")).i; }
static zy_列表 *zy_图像素(zy_字典 *d) { return zy_字典取(d, zy_值文("像素")).l; }

static zy_值 zy_图做(int64_t 宽, int64_t 高, zy_列表 *像) {
    zy_字典 *d = zy_字典新();
    zy_字典增(d, zy_值文("宽"), zy_值整(宽));
    zy_字典增(d, zy_值文("高"), zy_值整(高));
    zy_字典增(d, zy_值文("像素"), zy_值列表(像));
    return zy_值字典(d);
}

/* ---- 二进制缓冲：zy_缓 本身能装字节，只是要绕开 strlen ---- */
static void zy_加字节(zy_缓 *b, const void *p, size_t n) {
    if (b->n + n + 1 > b->cap) {
        while (b->n + n + 1 > b->cap) b->cap = b->cap ? b->cap * 2 : 128;
        b->p = (char *)realloc(b->p, b->cap);
    }
    if (n) memcpy(b->p + b->n, p, n);
    b->n += n;
    b->p[b->n] = 0;
}

static void zy_加一(zy_缓 *b, unsigned char c) { zy_加字节(b, &c, 1); }

static void zy_大端32(zy_缓 *b, uint32_t v) {
    unsigned char t[4];
    t[0] = (unsigned char)(v >> 24); t[1] = (unsigned char)(v >> 16);
    t[2] = (unsigned char)(v >> 8);  t[3] = (unsigned char)v;
    zy_加字节(b, t, 4);
}

static void zy_大端16(zy_缓 *b, unsigned int v) {
    unsigned char t[2];
    t[0] = (unsigned char)(v >> 8); t[1] = (unsigned char)v;
    zy_加字节(b, t, 2);
}

static void zy_小端32(zy_缓 *b, uint32_t v) {
    unsigned char t[4];
    t[0] = (unsigned char)v; t[1] = (unsigned char)(v >> 8);
    t[2] = (unsigned char)(v >> 16); t[3] = (unsigned char)(v >> 24);
    zy_加字节(b, t, 4);
}

static void zy_小端16(zy_缓 *b, unsigned int v) {
    unsigned char t[2];
    t[0] = (unsigned char)v; t[1] = (unsigned char)(v >> 8);
    zy_加字节(b, t, 2);
}

/* Windows 上 fopen 认 GBK，不认 UTF-8：中文路径必须走宽字符 */
static FILE *zy_图开(const char *路径, const char *模式) {
#ifdef _WIN32
    wchar_t 宽路[1024];
    wchar_t 宽模[8];
    if (MultiByteToWideChar(CP_UTF8, 0, 路径, -1, 宽路, 1024) > 0
        && MultiByteToWideChar(CP_UTF8, 0, 模式, -1, 宽模, 8) > 0)
        return _wfopen(宽路, 宽模);
#endif
    return fopen(路径, 模式);
}

static void zy_写整文件(const char *路径, const char *p, size_t n) {
    FILE *f = zy_图开(路径, "wb");
    if (!f) zy_图失败("写不出去（目录不存在或没有写权限）", 路径);
    if (n) fwrite(p, 1, n, f);
    fclose(f);
}

static unsigned char *zy_读整文件(const char *路径, size_t *长) {
    FILE *f = zy_图开(路径, "rb");
    if (!f) zy_图失败("图片打不开（路径不对或没权限）", 路径);
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    if (n < 0) n = 0;
    unsigned char *b = (unsigned char *)malloc((size_t)n + 1);
    size_t 得 = fread(b, 1, (size_t)n, f);
    fclose(f);
    b[得] = 0;
    *长 = 得;
    return b;
}

/* ---------------- 新建 / 取 / 放 / 灰度 / 反色 / 放大 ---------------- */

static zy_值 zy_图新建(int64_t 宽, int64_t 高, int64_t 底色) {
    if (宽 <= 0 || 高 <= 0) zy_致命("`图像.新建` 的宽高要正整数");
    if (宽 > 20000 || 高 > 20000 || 宽 * 高 > 40000000)
        zy_致命("图太大了（超过四千万像素），先做小一点");
    zy_列表 *像 = zy_列表新();
    zy_值 一 = zy_值整(底色 & 0xFFFFFF);
    int64_t 共 = 宽 * 高;
    zy_列表备(像, 共);
    for (int64_t i = 0; i < 共; i++) {
        zy_列表增(像, 一);
    }
    return zy_图做(宽, 高, 像);
}

static void zy_图查坐标(zy_字典 *d, int64_t x, int64_t y) {
    int64_t 宽 = zy_图宽(d), 高 = zy_图高(d);
    if (x < 0 || y < 0 || x >= 宽 || y >= 高) {
        char 消息[192];
        snprintf(消息, sizeof 消息,
                 "坐标 (%lld,%lld) 在图外面（图是 %lldx%lld）",
                 (long long)x, (long long)y, (long long)宽, (long long)高);
        zy_致命(消息);
    }
}

/* ---------------- BMP ---------------- */

static void zy_写BMP(const char *路径, zy_值 图值) {
    zy_字典 *d = zy_要图(图值, "图像.写BMP");
    int64_t 宽 = zy_图宽(d), 高 = zy_图高(d);
    zy_列表 *像 = zy_图像素(d);
    int64_t 每行 = (宽 * 3 + 3) / 4 * 4;
    uint32_t 体长 = (uint32_t)(每行 * 高);
    zy_缓 o = zy_新缓();
    zy_缓写(&o, "BM");
    zy_小端32(&o, (uint32_t)(14 + 40) + 体长);
    zy_小端16(&o, 0);
    zy_小端16(&o, 0);
    zy_小端32(&o, 14 + 40);
    zy_小端32(&o, 40);
    zy_小端32(&o, (uint32_t)宽);
    zy_小端32(&o, (uint32_t)高);
    zy_小端16(&o, 1);
    zy_小端16(&o, 24);
    zy_小端32(&o, 0);
    zy_小端32(&o, 体长);
    zy_小端32(&o, 2835);
    zy_小端32(&o, 2835);
    zy_小端32(&o, 0);
    zy_小端32(&o, 0);
    unsigned char 空 = 0;
    for (int64_t y = 高 - 1; y >= 0; y--) {
        int64_t 基 = y * 宽;
        for (int64_t x = 0; x < 宽; x++) {
            int64_t c = 像->a[基 + x].i;
            zy_加一(&o, (unsigned char)(c & 0xFF));
            zy_加一(&o, (unsigned char)((c >> 8) & 0xFF));
            zy_加一(&o, (unsigned char)((c >> 16) & 0xFF));
        }
        for (int64_t k = 宽 * 3; k < 每行; k++) zy_加一(&o, 空);
    }
    zy_写整文件(路径, o.p, o.n);
    free(o.p);
}

static zy_值 zy_读BMP(const char *路径) {
    size_t 长 = 0;
    unsigned char *b = zy_读整文件(路径, &长);
    if (长 < 54 || b[0] != 'B' || b[1] != 'M') {
        free(b);
        zy_致命("这不是 BMP 文件（开头不是 BM）");
    }
    uint32_t 偏移 = (uint32_t)b[10] | ((uint32_t)b[11] << 8)
                  | ((uint32_t)b[12] << 16) | ((uint32_t)b[13] << 24);
    int32_t 宽 = (int32_t)((uint32_t)b[18] | ((uint32_t)b[19] << 8)
                | ((uint32_t)b[20] << 16) | ((uint32_t)b[21] << 24));
    int32_t 高 = (int32_t)((uint32_t)b[22] | ((uint32_t)b[23] << 8)
                | ((uint32_t)b[24] << 16) | ((uint32_t)b[25] << 24));
    unsigned int 位深 = (unsigned int)b[28] | ((unsigned int)b[29] << 8);
    int 朝上 = 高 < 0;
    int64_t 高绝 = 高 < 0 ? -(int64_t)高 : (int64_t)高;
    if (位深 != 24 && 位深 != 32) {
        char 消息[128];
        snprintf(消息, sizeof 消息, "只认 24 / 32 位 BMP，这个是 %u 位", 位深);
        free(b);
        zy_致命(消息);
    }
    if (宽 <= 0 || 高绝 <= 0) { free(b); zy_致命("BMP 的宽高不对"); }
    int64_t 每行 = ((int64_t)宽 * (int64_t)位深 / 8 + 3) / 4 * 4;
    zy_列表 *像 = zy_列表新();
    zy_列表备(像, (int64_t)宽 * 高绝);
    int 每像 = 位深 / 8;
    for (int64_t y = 0; y < 高绝; y++) {
        int64_t 源行 = 朝上 ? y : (高绝 - 1 - y);
        size_t 基 = (size_t)偏移 + (size_t)源行 * (size_t)每行;
        for (int64_t x = 0; x < 宽; x++) {
            size_t 位 = 基 + (size_t)x * (size_t)每像;
            if (位 + 2 >= 长) { free(b); zy_致命("BMP 文件短了（像素数据不全）"); }
            int64_t c = ((int64_t)b[位 + 2] << 16) | ((int64_t)b[位 + 1] << 8)
                      | (int64_t)b[位];
            zy_列表增(像, zy_值整(c));
        }
    }
    free(b);
    return zy_图做(宽, 高绝, 像);
}

/* ---------------- PNG ---------------- */

static void zy_PNG块(zy_缓 *o, const char *型, const unsigned char *数据, size_t 长) {
    zy_大端32(o, (uint32_t)长);
    zy_缓 检 = zy_新缓();
    zy_加字节(&检, 型, 4);
    if (长) zy_加字节(&检, 数据, 长);
    uLong c = crc32(0L, Z_NULL, 0);
    c = crc32(c, (const Bytef *)检.p, (uInt)检.n);
    zy_加字节(o, 型, 4);
    if (长) zy_加字节(o, 数据, 长);
    zy_大端32(o, (uint32_t)c);
    free(检.p);
}

static void zy_写PNG(const char *路径, zy_值 图值) {
    zy_字典 *d = zy_要图(图值, "图像.写PNG");
    int64_t 宽 = zy_图宽(d), 高 = zy_图高(d);
    zy_列表 *像 = zy_图像素(d);
    if (像->n != 宽 * 高) {
        char 消息[160];
        snprintf(消息, sizeof 消息, "像素个数不对：%lldx%lld 应该有 %lld 个，这里是 %lld",
                 (long long)宽, (long long)高, (long long)(宽 * 高), (long long)像->n);
        zy_致命(消息);
    }
    size_t 行长 = (size_t)宽 * 3 + 1;
    size_t 总 = 行长 * (size_t)高;
    unsigned char *原 = (unsigned char *)malloc(总 ? 总 : 1);
    for (int64_t y = 0; y < 高; y++) {
        unsigned char *行 = 原 + (size_t)y * 行长;
        行[0] = 0;                       /* 过滤方式 0：不过滤，兼容性最好 */
        int64_t 基 = y * 宽;
        for (int64_t x = 0; x < 宽; x++) {
            int64_t c = 像->a[基 + x].i;
            行[1 + (size_t)x * 3] = (unsigned char)((c >> 16) & 0xFF);
            行[2 + (size_t)x * 3] = (unsigned char)((c >> 8) & 0xFF);
            行[3 + (size_t)x * 3] = (unsigned char)(c & 0xFF);
        }
    }
    uLongf 压长 = compressBound((uLong)总);
    unsigned char *压 = (unsigned char *)malloc((size_t)压长 ? (size_t)压长 : 1);
    if (compress2(压, &压长, 原, (uLong)总, 6) != Z_OK) {
        free(原); free(压);
        zy_致命("PNG 压缩失败（内存不够？）");
    }
    zy_缓 o = zy_新缓();
    static const unsigned char 签[8] = {0x89, 'P', 'N', 'G', '\r', '\n', 0x1A, '\n'};
    zy_加字节(&o, 签, 8);
    unsigned char ihdr[13];
    ihdr[0] = (unsigned char)((uint64_t)宽 >> 24); ihdr[1] = (unsigned char)((uint64_t)宽 >> 16);
    ihdr[2] = (unsigned char)((uint64_t)宽 >> 8);  ihdr[3] = (unsigned char)宽;
    ihdr[4] = (unsigned char)((uint64_t)高 >> 24); ihdr[5] = (unsigned char)((uint64_t)高 >> 16);
    ihdr[6] = (unsigned char)((uint64_t)高 >> 8);  ihdr[7] = (unsigned char)高;
    ihdr[8] = 8; ihdr[9] = 2; ihdr[10] = 0; ihdr[11] = 0; ihdr[12] = 0;
    zy_PNG块(&o, "IHDR", ihdr, 13);
    zy_PNG块(&o, "IDAT", 压, (size_t)压长);
    zy_PNG块(&o, "IEND", NULL, 0);
    zy_写整文件(路径, o.p, o.n);
    free(o.p); free(原); free(压);
}

static unsigned char *zy_解压(const unsigned char *源, size_t 源长, size_t 预, size_t *出长) {
    z_stream z;
    memset(&z, 0, sizeof z);
    if (inflateInit(&z) != Z_OK) return NULL;
    size_t 容 = 预 ? 预 : 65536;
    unsigned char *出 = (unsigned char *)malloc(容);
    z.next_in = (Bytef *)源;
    z.avail_in = (uInt)源长;
    size_t n = 0;
    for (;;) {
        if (n + 65536 > 容) {
            容 = (n + 65536) * 2;
            出 = (unsigned char *)realloc(出, 容);
        }
        z.next_out = 出 + n;
        z.avail_out = (uInt)(容 - n);
        int r = inflate(&z, Z_NO_FLUSH);
        n = (size_t)(z.next_out - 出);
        if (r == Z_STREAM_END) break;
        if (r != Z_OK) { inflateEnd(&z); free(出); return NULL; }
    }
    inflateEnd(&z);
    *出长 = n;
    return 出;
}

static int zy_帕斯(int a, int b, int c) {
    int p = a + b - c;
    int pa = p > a ? p - a : a - p;
    int pb = p > b ? p - b : b - p;
    int pc = p > c ? p - c : c - p;
    if (pa <= pb && pa <= pc) return a;
    return pb <= pc ? b : c;
}

static zy_值 zy_读PNG(const char *路径) {
    size_t 长 = 0;
    unsigned char *b = zy_读整文件(路径, &长);
    static const unsigned char 签[8] = {0x89, 'P', 'N', 'G', '\r', '\n', 0x1A, '\n'};
    if (长 < 8 || memcmp(b, 签, 8) != 0) {
        free(b);
        zy_致命("这不是 PNG 文件");
    }
    int64_t 宽 = 0, 高 = 0;
    int 位深 = 0, 色型 = -1, 隔行 = 0;
    unsigned char *调色板 = NULL;
    size_t 板长 = 0;
    zy_缓 压缩体 = zy_新缓();
    size_t i = 8;
    while (i + 8 <= 长) {
        uint32_t 块长 = ((uint32_t)b[i] << 24) | ((uint32_t)b[i + 1] << 16)
                     | ((uint32_t)b[i + 2] << 8) | (uint32_t)b[i + 3];
        const unsigned char *型 = b + i + 4;
        const unsigned char *体 = b + i + 8;
        if (i + 12 + 块长 > 长) break;
        if (!memcmp(型, "IHDR", 4)) {
            宽 = ((int64_t)体[0] << 24) | ((int64_t)体[1] << 16) | ((int64_t)体[2] << 8) | 体[3];
            高 = ((int64_t)体[4] << 24) | ((int64_t)体[5] << 16) | ((int64_t)体[6] << 8) | 体[7];
            位深 = 体[8];
            色型 = 体[9];
            隔行 = 体[12];
        } else if (!memcmp(型, "PLTE", 4)) {
            调色板 = (unsigned char *)体;
            板长 = 块长;
        } else if (!memcmp(型, "IDAT", 4)) {
            zy_加字节(&压缩体, 体, 块长);
        } else if (!memcmp(型, "IEND", 4)) {
            break;
        }
        i += 12 + 块长;
    }
    if (宽 <= 0 || 高 <= 0) {
        free(b); free(压缩体.p);
        zy_致命("PNG 缺 IHDR 头，读不了");
    }
    if (位深 != 8) {
        char 消息[128];
        snprintf(消息, sizeof 消息, "只认 8 位 PNG，这个是 %d 位（用看图软件另存成 8 位）", 位深);
        free(b); free(压缩体.p);
        zy_致命(消息);
    }
    if (隔行) {
        free(b); free(压缩体.p);
        zy_致命("隔行（interlaced）PNG 还不支持，另存成非隔行再试");
    }
    int 通道 = 0;
    if (色型 == 0) 通道 = 1;
    else if (色型 == 2) 通道 = 3;
    else if (色型 == 3) 通道 = 1;
    else if (色型 == 4) 通道 = 2;
    else if (色型 == 6) 通道 = 4;
    else {
        char 消息[96];
        snprintf(消息, sizeof 消息, "不认的 PNG 颜色类型 %d", 色型);
        free(b); free(压缩体.p);
        zy_致命(消息);
    }
    if (色型 == 3 && (!调色板 || 板长 < 3)) {
        free(b); free(压缩体.p);
        zy_致命("调色板 PNG 缺 PLTE");
    }
    size_t 原长 = 0;
    unsigned char *原 = zy_解压(压缩体.p, 压缩体.n,
                                 (size_t)((宽 * 通道 + 1) * 高), &原长);
    free(b); free(压缩体.p);
    if (!原) zy_致命("PNG 的解压数据坏了");
    size_t 每行 = (size_t)宽 * (size_t)通道;
    unsigned char *上行 = (unsigned char *)calloc(每行 ? 每行 : 1, 1);
    unsigned char *行 = (unsigned char *)malloc(每行 ? 每行 : 1);
    zy_列表 *像 = zy_列表新();
    zy_列表备(像, 宽 * 高);
    size_t 位 = 0;
    for (int64_t y = 0; y < 高; y++) {
        if (位 + 1 + 每行 > 原长) { free(原); free(上行); free(行); zy_致命("PNG 像素数据不全"); }
        int 滤 = 原[位];
        位++;
        memcpy(行, 原 + 位, 每行);
        位 += 每行;
        if (滤 == 1) {
            for (size_t x = (size_t)通道; x < 每行; x++) 行[x] = (unsigned char)(行[x] + 行[x - 通道]);
        } else if (滤 == 2) {
            for (size_t x = 0; x < 每行; x++) 行[x] = (unsigned char)(行[x] + 上行[x]);
        } else if (滤 == 3) {
            for (size_t x = 0; x < 每行; x++) {
                int 左 = x >= (size_t)通道 ? 行[x - 通道] : 0;
                行[x] = (unsigned char)(行[x] + ((左 + 上行[x]) >> 1));
            }
        } else if (滤 == 4) {
            for (size_t x = 0; x < 每行; x++) {
                int 左 = x >= (size_t)通道 ? 行[x - 通道] : 0;
                int 上 = 上行[x];
                int 左上 = x >= (size_t)通道 ? 上行[x - 通道] : 0;
                行[x] = (unsigned char)(行[x] + zy_帕斯(左, 上, 左上));
            }
        } else if (滤 != 0) {
            char 消息[96];
            snprintf(消息, sizeof 消息, "第 %lld 行用了不认的过滤方式 %d",
                     (long long)(y + 1), 滤);
            free(原); free(上行); free(行);
            zy_致命(消息);
        }
        memcpy(上行, 行, 每行);
        for (int64_t x = 0; x < 宽; x++) {
            int64_t c = 0;
            if (通道 == 1) {
                int v = 行[x];
                if (色型 == 3) {
                    size_t k = (size_t)v * 3;
                    if (k + 2 >= 板长) { free(原); free(上行); free(行); zy_致命("调色板索引越界"); }
                    c = ((int64_t)调色板[k] << 16) | ((int64_t)调色板[k + 1] << 8) | 调色板[k + 2];
                } else {
                    c = ((int64_t)v << 16) | ((int64_t)v << 8) | v;
                }
            } else if (通道 == 2) {
                int v = 行[x * 2];
                c = ((int64_t)v << 16) | ((int64_t)v << 8) | v;
            } else if (通道 == 3) {
                size_t k = (size_t)x * 3;
                c = ((int64_t)行[k] << 16) | ((int64_t)行[k + 1] << 8) | 行[k + 2];
            } else {
                size_t k = (size_t)x * 4;
                c = ((int64_t)行[k] << 16) | ((int64_t)行[k + 1] << 8) | 行[k + 2];
            }
            zy_列表增(像, zy_值整(c));
        }
    }
    free(原); free(上行); free(行);
    return zy_图做(宽, 高, 像);
}

/* ---------------- JPEG 写（基线 4:4:4，标准量化 + 标准 Huffman） ---------------- */

static const int zy_锯齿[64] = {
    0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5,
    12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28,
    35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51,
    58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63
};

static const int zy_亮量[64] = {
    16, 11, 10, 16, 24, 40, 51, 61,
    12, 12, 14, 19, 26, 58, 60, 55,
    14, 13, 16, 24, 40, 57, 69, 56,
    14, 17, 22, 29, 51, 87, 80, 62,
    18, 22, 37, 56, 68, 109, 103, 77,
    24, 35, 55, 64, 81, 104, 113, 92,
    49, 64, 78, 87, 103, 121, 120, 101,
    72, 92, 95, 98, 112, 100, 103, 99
};

static const int zy_色量[64] = {
    17, 18, 24, 47, 99, 99, 99, 99,
    18, 21, 26, 66, 99, 99, 99, 99,
    24, 26, 56, 99, 99, 99, 99, 99,
    47, 66, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99
};

static const unsigned char zy_DC亮位[16] = {0, 1, 5, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0};
static const unsigned char zy_DC亮值[12] = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11};

static const unsigned char zy_DC色位[16] = {0, 3, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0};
static const unsigned char zy_DC色值[12] = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11};

static const unsigned char zy_AC亮位[16] = {0x00, 0x02, 0x01, 0x03, 0x03, 0x02, 0x04, 0x03,
                                            0x05, 0x05, 0x04, 0x04, 0x00, 0x00, 0x01, 0x7D};
static const unsigned char zy_AC亮值[162] = {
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
    0xF9, 0xFA
};

static const unsigned char zy_AC色位[16] = {0x00, 0x02, 0x01, 0x02, 0x04, 0x04, 0x03, 0x04,
                                            0x07, 0x05, 0x04, 0x04, 0x00, 0x01, 0x02, 0x77};
static const unsigned char zy_AC色值[162] = {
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
    0xF9, 0xFA
};

typedef struct { unsigned short 码[256]; unsigned char 长[256]; } zy_码表;

static zy_码表 zy_表DC亮, zy_表AC亮, zy_表DC色, zy_表AC色;
static double zy_DCT表[8][8];
static int zy_JPEG就绪 = 0;

static void zy_建表(zy_码表 *t, const unsigned char *位们,
                    const unsigned char *值们, int 值数) {
    memset(t, 0, sizeof *t);
    unsigned int 当前 = 0;
    int k = 0;
    for (int 长 = 1; 长 <= 16; 长++) {
        for (int j = 0; j < (int)位们[长 - 1] && k < 值数; j++) {
            t->码[值们[k]] = (unsigned short)当前;
            t->长[值们[k]] = (unsigned char)长;
            当前++;
            k++;
        }
        当前 <<= 1;
    }
}

static void zy_JPEG初始化(void) {
    if (zy_JPEG就绪) return;
    for (int u = 0; u < 8; u++) {
        double cu = (u == 0) ? sqrt(1.0 / 8.0) : sqrt(2.0 / 8.0);
        for (int x = 0; x < 8; x++)
            zy_DCT表[u][x] = cu * cos((2 * x + 1) * u * 3.14159265358979323846 / 16.0);
    }
    zy_建表(&zy_表DC亮, zy_DC亮位, zy_DC亮值, 12);
    zy_建表(&zy_表DC色, zy_DC色位, zy_DC色值, 12);
    zy_建表(&zy_表AC亮, zy_AC亮位, zy_AC亮值, 162);
    zy_建表(&zy_表AC色, zy_AC色位, zy_AC色值, 162);
    zy_JPEG就绪 = 1;
}

typedef struct { zy_缓 *b; unsigned int 位; int 数; } zy_位写;

static void zy_位放(zy_位写 *w, unsigned int 值, int 长) {
    for (int k = 长 - 1; k >= 0; k--) {
        w->位 = (w->位 << 1) | ((值 >> k) & 1u);
        w->数++;
        if (w->数 == 8) {
            unsigned char c = (unsigned char)(w->位 & 0xFF);
            zy_加一(w->b, c);
            if (c == 0xFF) zy_加一(w->b, 0x00);
            w->位 = 0;
            w->数 = 0;
        }
    }
}

static void zy_位收尾(zy_位写 *w) {
    if (w->数) {
        int 补 = 8 - w->数;
        zy_位放(w, (1u << 补) - 1u, 补);
    }
}

static int zy_位长(int v) {
    if (v < 0) v = -v;
    int n = 0;
    while (v) { n++; v >>= 1; }
    return n;
}

static void zy_写数(zy_位写 *w, int 值, int 类) {
    if (类 == 0) return;
    if (值 < 0) 值 = 值 + (1 << 类) - 1;
    zy_位放(w, (unsigned int)(值 & ((1 << 类) - 1)), 类);
}

static void zy_写符(zy_位写 *w, const zy_码表 *t, int 符) {
    if (!t->长[符]) return;
    zy_位放(w, t->码[符], t->长[符]);
}

static int zy_块编(zy_位写 *w, double 块[8][8], const int 量化[64],
                    int 上次DC, const zy_码表 *DC, const zy_码表 *AC) {
    double 行[8][8], 系[8][8];
    for (int y = 0; y < 8; y++) {
        for (int u = 0; u < 8; u++) {
            double s = 0.0;
            for (int x = 0; x < 8; x++) s += 块[y][x] * zy_DCT表[u][x];
            行[y][u] = s;
        }
    }
    for (int v = 0; v < 8; v++) {
        for (int u = 0; u < 8; u++) {
            double s = 0.0;
            for (int y = 0; y < 8; y++) s += 行[y][u] * zy_DCT表[v][y];
            系[v][u] = s;
        }
    }
    int 平[64], 序[64];
    for (int v = 0; v < 8; v++) {
        for (int u = 0; u < 8; u++) {
            double q = 系[v][u] / (double)量化[v * 8 + u];
            平[v * 8 + u] = (int)(q >= 0 ? q + 0.5 : q - 0.5);
        }
    }
    for (int k = 0; k < 64; k++) 序[k] = 平[zy_锯齿[k]];

    int 差 = 序[0] - 上次DC;
    int 类 = zy_位长(差);
    zy_写符(w, DC, 类);
    zy_写数(w, 差, 类);

    int 零 = 0;
    for (int k = 1; k < 64; k++) {
        int v = 序[k];
        if (v == 0) { 零++; continue; }
        while (零 > 15) {
            zy_写符(w, AC, 0xF0);
            零 -= 16;
        }
        类 = zy_位长(v);
        zy_写符(w, AC, (零 << 4) | 类);
        zy_写数(w, v, 类);
        零 = 0;
    }
    if (零 > 0) zy_写符(w, AC, 0x00);
    return 序[0];
}

static void zy_量化表(int 出[64], const int 标准[64], int 质量) {
    if (质量 < 1) 质量 = 1;
    if (质量 > 100) 质量 = 100;
    int 倍 = 质量 < 50 ? 5000 / 质量 : 200 - 质量 * 2;
    for (int i = 0; i < 64; i++) {
        int q = (标准[i] * 倍 + 50) / 100;
        if (q < 1) q = 1;
        if (q > 255) q = 255;
        出[i] = q;
    }
}

static void zy_写JPEG(const char *路径, zy_值 图值, int64_t 质量) {
    zy_JPEG初始化();
    zy_字典 *d = zy_要图(图值, "图像.写JPEG");
    int64_t 宽 = zy_图宽(d), 高 = zy_图高(d);
    zy_列表 *像 = zy_图像素(d);
    if (像->n != 宽 * 高) zy_致命("像素个数不对，写不了 JPEG");
    int 亮表[64], 色表[64];
    zy_量化表(亮表, zy_亮量, (int)质量);
    zy_量化表(色表, zy_色量, (int)质量);

    zy_缓 o = zy_新缓();
    zy_加一(&o, 0xFF); zy_加一(&o, 0xD8);      /* SOI */

    /* DQT */
    zy_缓 dqt = zy_新缓();
    zy_加一(&dqt, 0);
    for (int k = 0; k < 64; k++) zy_加一(&dqt, (unsigned char)亮表[zy_锯齿[k]]);
    zy_加一(&dqt, 1);
    for (int k = 0; k < 64; k++) zy_加一(&dqt, (unsigned char)色表[zy_锯齿[k]]);
    zy_加一(&o, 0xFF); zy_加一(&o, 0xDB);
    zy_大端16(&o, (unsigned int)(dqt.n + 2));
    zy_加字节(&o, dqt.p, dqt.n);
    free(dqt.p);

    /* SOF0 */
    zy_加一(&o, 0xFF); zy_加一(&o, 0xC0);
    zy_大端16(&o, 17);
    zy_加一(&o, 8);
    zy_大端16(&o, (unsigned int)高);
    zy_大端16(&o, (unsigned int)宽);
    zy_加一(&o, 3);
    zy_加一(&o, 1); zy_加一(&o, 0x11); zy_加一(&o, 0);
    zy_加一(&o, 2); zy_加一(&o, 0x11); zy_加一(&o, 1);
    zy_加一(&o, 3); zy_加一(&o, 0x11); zy_加一(&o, 1);

    /* DHT */
    zy_缓 dht = zy_新缓();
    zy_加一(&dht, 0x00);
    zy_加字节(&dht, zy_DC亮位, 16);
    zy_加字节(&dht, zy_DC亮值, 12);
    zy_加一(&dht, 0x10);
    zy_加字节(&dht, zy_AC亮位, 16);
    zy_加字节(&dht, zy_AC亮值, 162);
    zy_加一(&dht, 0x01);
    zy_加字节(&dht, zy_DC色位, 16);
    zy_加字节(&dht, zy_DC色值, 12);
    zy_加一(&dht, 0x11);
    zy_加字节(&dht, zy_AC色位, 16);
    zy_加字节(&dht, zy_AC色值, 162);
    zy_加一(&o, 0xFF); zy_加一(&o, 0xC4);
    zy_大端16(&o, (unsigned int)(dht.n + 2));
    zy_加字节(&o, dht.p, dht.n);
    free(dht.p);

    /* SOS */
    zy_加一(&o, 0xFF); zy_加一(&o, 0xDA);
    zy_大端16(&o, 12);
    zy_加一(&o, 3);
    zy_加一(&o, 1); zy_加一(&o, 0x00);
    zy_加一(&o, 2); zy_加一(&o, 0x11);
    zy_加一(&o, 3); zy_加一(&o, 0x11);
    zy_加一(&o, 0); zy_加一(&o, 63); zy_加一(&o, 0);

    zy_缓 位箱 = zy_新缓();
    zy_位写 w;
    w.b = &位箱; w.位 = 0; w.数 = 0;
    int 上次[3] = {0, 0, 0};
    double 块Y[8][8], 块Cb[8][8], 块Cr[8][8];
    for (int64_t 起y = 0; 起y < 高; 起y += 8) {
        for (int64_t 起x = 0; 起x < 宽; 起x += 8) {
            for (int y = 0; y < 8; y++) {
                int64_t sy = 起y + y;
                if (sy >= 高) sy = 高 - 1;
                int64_t 基 = sy * 宽;
                for (int x = 0; x < 8; x++) {
                    int64_t sx = 起x + x;
                    if (sx >= 宽) sx = 宽 - 1;
                    int64_t c = 像->a[基 + sx].i;
                    double r = (double)((c >> 16) & 0xFF);
                    double g = (double)((c >> 8) & 0xFF);
                    double b = (double)(c & 0xFF);
                    块Y[y][x] = 0.299 * r + 0.587 * g + 0.114 * b - 128.0;
                    块Cb[y][x] = -0.168736 * r - 0.331264 * g + 0.5 * b;
                    块Cr[y][x] = 0.5 * r - 0.418688 * g - 0.081312 * b;
                }
            }
            上次[0] = zy_块编(&w, 块Y, 亮表, 上次[0], &zy_表DC亮, &zy_表AC亮);
            上次[1] = zy_块编(&w, 块Cb, 色表, 上次[1], &zy_表DC色, &zy_表AC色);
            上次[2] = zy_块编(&w, 块Cr, 色表, 上次[2], &zy_表DC色, &zy_表AC色);
        }
    }
    zy_位收尾(&w);
    zy_加字节(&o, 位箱.p, 位箱.n);
    free(位箱.p);
    zy_加一(&o, 0xFF); zy_加一(&o, 0xD9);      /* EOI */
    zy_写整文件(路径, o.p, o.n);
    free(o.p);
}

/* ---------------- 尺寸 / 读图 / 存图 / 像素操作 ---------------- */

static zy_值 zy_图尺寸(const char *路径) {
    size_t 长 = 0;
    unsigned char *b = zy_读整文件(路径, &长);
    int64_t 宽 = 0, 高 = 0;
    int 认出 = 0;
    if (长 >= 24 && b[0] == 0x89 && b[1] == 'P' && b[2] == 'N' && b[3] == 'G') {
        宽 = ((int64_t)b[16] << 24) | ((int64_t)b[17] << 16) | ((int64_t)b[18] << 8) | b[19];
        高 = ((int64_t)b[20] << 24) | ((int64_t)b[21] << 16) | ((int64_t)b[22] << 8) | b[23];
        认出 = 1;
    } else if (长 >= 10 && b[0] == 'G' && b[1] == 'I' && b[2] == 'F') {
        宽 = (int64_t)b[6] | ((int64_t)b[7] << 8);
        高 = (int64_t)b[8] | ((int64_t)b[9] << 8);
        认出 = 1;
    } else if (长 >= 26 && b[0] == 'B' && b[1] == 'M') {
        宽 = (int64_t)((uint32_t)b[18] | ((uint32_t)b[19] << 8)
                    | ((uint32_t)b[20] << 16) | ((uint32_t)b[21] << 24));
        高 = (int64_t)((uint32_t)b[22] | ((uint32_t)b[23] << 8)
                    | ((uint32_t)b[24] << 16) | ((uint32_t)b[25] << 24));
        if (宽 < 0) 宽 = -宽;
        if (高 < 0) 高 = -高;
        认出 = 1;
    } else if (长 >= 4 && b[0] == 0xFF && b[1] == 0xD8) {
        size_t i = 2;
        while (i + 9 < 长) {
            if (b[i] != 0xFF) { i++; continue; }
            int 标 = b[i + 1];
            if (标 == 0xD8 || 标 == 0xD9 || (标 >= 0xD0 && 标 <= 0xD7)) { i += 2; continue; }
            unsigned int 段长 = ((unsigned int)b[i + 2] << 8) | b[i + 3];
            if (标 >= 0xC0 && 标 <= 0xCF && 标 != 0xC4 && 标 != 0xC8 && 标 != 0xCC) {
                高 = ((int64_t)b[i + 5] << 8) | b[i + 6];
                宽 = ((int64_t)b[i + 7] << 8) | b[i + 8];
                认出 = 1;
                break;
            }
            i += 2 + 段长;
        }
    }
    free(b);
    if (!认出) zy_图失败("认不出这个图片格式（认 PNG / GIF / BMP / JPEG）", 路径);
    zy_列表 *出 = zy_列表新();
    zy_列表增(出, zy_值整(宽));
    zy_列表增(出, zy_值整(高));
    return zy_值列表(出);
}

static int zy_以后缀(const char *路径, const char *后缀) {
    size_t a = strlen(路径), b2 = strlen(后缀);
    if (a < b2) return 0;
    for (size_t i = 0; i < b2; i++) {
        char c = 路径[a - b2 + i];
        if (c >= 'A' && c <= 'Z') c = (char)(c - 'A' + 'a');
        if (c != 后缀[i]) return 0;
    }
    return 1;
}

static zy_值 zy_读图(const char *路径) {
    if (zy_以后缀(路径, ".bmp")) return zy_读BMP(路径);
    if (zy_以后缀(路径, ".png")) return zy_读PNG(路径);
    zy_图失败("`读图` 现在能读 BMP 和 PNG，读不了这个后缀", 路径);
    return zy_值整(0);
}

static void zy_存图(const char *路径, zy_值 图值, int64_t 质量) {
    if (zy_以后缀(路径, ".bmp")) { zy_写BMP(路径, 图值); return; }
    if (zy_以后缀(路径, ".png")) { zy_写PNG(路径, 图值); return; }
    if (zy_以后缀(路径, ".jpg") || zy_以后缀(路径, ".jpeg")) {
        zy_写JPEG(路径, 图值, 质量);
        return;
    }
    zy_图失败("`存图` 只认 .bmp / .png / .jpg", 路径);
}

static int64_t zy_图取(zy_值 图值, int64_t x, int64_t y) {
    zy_字典 *d = zy_要图(图值, "图像.取");
    zy_图查坐标(d, x, y);
    return zy_图像素(d)->a[y * zy_图宽(d) + x].i;
}

static void zy_图放(zy_值 图值, int64_t x, int64_t y, int64_t 色) {
    zy_字典 *d = zy_要图(图值, "图像.放");
    zy_图查坐标(d, x, y);
    zy_图像素(d)->a[y * zy_图宽(d) + x] = zy_值整(色 & 0xFFFFFF);
}

static zy_值 zy_图灰度(zy_值 图值) {
    zy_字典 *d = zy_要图(图值, "图像.灰度");
    zy_列表 *源 = zy_图像素(d);
    zy_列表 *新 = zy_列表新();
    zy_列表备(新, 源->n);
    for (int64_t i = 0; i < 源->n; i++) {
        int64_t c = 源->a[i].i;
        int64_t r = (c >> 16) & 0xFF, g = (c >> 8) & 0xFF, b = c & 0xFF;
        int64_t v = (r * 299 + g * 587 + b * 114) / 1000;
        zy_列表增(新, zy_值整((v << 16) | (v << 8) | v));
    }
    return zy_图做(zy_图宽(d), zy_图高(d), 新);
}

static zy_值 zy_图反色(zy_值 图值) {
    zy_字典 *d = zy_要图(图值, "图像.反色");
    zy_列表 *源 = zy_图像素(d);
    zy_列表 *新 = zy_列表新();
    zy_列表备(新, 源->n);
    for (int64_t i = 0; i < 源->n; i++)
        zy_列表增(新, zy_值整(0xFFFFFF ^ (源->a[i].i & 0xFFFFFF)));
    return zy_图做(zy_图宽(d), zy_图高(d), 新);
}

static zy_值 zy_图放大(zy_值 图值, int64_t 倍) {
    zy_字典 *d = zy_要图(图值, "图像.放大");
    if (倍 <= 0) zy_致命("`图像.放大` 的倍数要正整数（最近邻放大）");
    int64_t 宽 = zy_图宽(d), 高 = zy_图高(d);
    int64_t 新宽 = 宽 * 倍, 新高 = 高 * 倍;
    if (新宽 * 新高 > 40000000) zy_致命("放大后太大了（超过四千万像素）");
    zy_列表 *源 = zy_图像素(d);
    zy_列表 *新 = zy_列表新();
    zy_列表备(新, 新宽 * 新高);
    for (int64_t y = 0; y < 新高; y++) {
        int64_t 源基 = (y / 倍) * 宽;
        for (int64_t x = 0; x < 新宽; x++)
            zy_列表增(新, 源->a[源基 + x / 倍]);
    }
    return zy_图做(新宽, 新高, 新);
}
"""
