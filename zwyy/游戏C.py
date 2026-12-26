# -*- coding: utf-8 -*-
"""幼雅 · `游戏` 模块的 C 后端实现（0.12.19）

定位很明确：**给游戏开发做地基，不抢引擎的活**。

设计取舍
--------
1. **软件光栅**，不依赖 SDL2 / OpenGL。原因：一台干净的 Linux 服务器、
   一台装了 MSYS2 的 Windows 笔记本，都只有 gcc 没有游戏库；
   而「能编译、能跑、能出画面」比「能开窗口」重要得多。
   画面先落到内存帧缓冲，`游戏.存帧("x.png")` 就能把它变成 PNG 看。
2. **帧循环由用户自己写**（`循环 游戏.下一帧(): …`），不负重写 DSL。
   这样 `构建工程` 的限制词、`并行`、`结构`、`池` 全都能直接用在游戏里。
3. **图集 + 渲染批次**：`读图集` 把一张大图切成格子，`批开始/批精灵/批完毕`
   把成千上万个精灵先攒成指令数组，再一次遍历贴图——少一次函数调用、
   少一次字典查找，就够把帧率顶上去。
4. 颜色一律 `0xRRGGBB` 整数，和 `图像` 模块一致。
"""

游戏C = r"""
/* ---------------- _ZY_游戏：软件光栅 + 图集 + 批次（0.12.19） ---------------- */
#include <time.h>

static uint32_t *zy_游_缓 = NULL;
static int64_t   zy_游_宽 = 0, zy_游_高 = 0;
static int64_t   zy_游_帧 = 0;          /* 已经跑完的帧数 */
static int64_t   zy_游_总帧 = 0;        /* 0 = 一直跑 */
static double    zy_游_dt = 0.0;        /* 上一帧用了多少秒 */
static int64_t   zy_游_上帧 = 0;
static int       zy_游_开 = 0;

static int64_t zy_游_时钟(void) {
#ifdef _WIN32
    return (int64_t)clock();
#else
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
#endif
}

static void zy_游_要开(const char *谁) {
    if (!zy_游_开 || !zy_游_缓)
        zy_致命(zy_拼(谁, " 之前得先 `游戏.开场(宽，高)`"));
}

/* ---------------- 取图里的东西 ---------------- */

static int64_t zy_游_数(zy_字典 *d, const char *键, int64_t 默) {
    zy_值 v = zy_字典取值(d, zy_值文(键), zy_值整(默));
    if (v.kind == ZY_整数) return v.i;
    if (v.kind == ZY_布尔) return v.i;
    if (v.kind == ZY_小数) return (int64_t)v.d;
    return 默;
}

static zy_值 zy_游_图形(zy_值 图值, zy_字典 **出, int64_t *宽, int64_t *高) {
    if (图值.kind != ZY_字典)
        zy_致命("这里要一张图（`图像.读图` / `图像.新建` / `游戏.读图集` 的返回值）");
    zy_字典 *d = 图值.m;
    zy_值 像素 = zy_字典取值(d, zy_值文("像素"), zy_值整(0));
    if (像素.kind != ZY_列表)
        zy_致命("这张图里没有「像素」（不是 `图像` 模块造出来的图？）");
    *出 = d;
    *宽 = zy_游_数(d, "宽", 0);
    *高 = zy_游_数(d, "高", 0);
    return 像素;
}

/* ---------------- 基本图元 ---------------- */

static void zy_游_开场(int64_t 宽, int64_t 高, const char *标题, int64_t 帧数) {
    (void)标题;
    if (宽 <= 0 || 高 <= 0) zy_致命("`游戏.开场` 的宽高要正整数");
    if (宽 * 高 > 16000000)
        zy_致命("画面太大了（超过 1600 万像素），先开小一点");
    free(zy_游_缓);
    zy_游_缓 = (uint32_t *)calloc((size_t)(宽 * 高), sizeof(uint32_t));
    if (!zy_游_缓) zy_致命("画面内存不够");
    zy_游_宽 = 宽;
    zy_游_高 = 高;
    zy_游_帧 = 0;
    zy_游_总帧 = 帧数;
    zy_游_dt = 0.0;
    zy_游_上帧 = zy_游_时钟();
    zy_游_开 = 1;
}

static void zy_游_清屏(int64_t 色) {
    zy_游_要开("`游戏.清屏`");
    uint32_t c = (uint32_t)(色 & 0xFFFFFF);
    int64_t n = zy_游_宽 * zy_游_高;
    for (int64_t i = 0; i < n; i++) zy_游_缓[i] = c;
}

static void zy_游_点(int64_t x, int64_t y, int64_t 色) {
    if (x < 0 || y < 0 || x >= zy_游_宽 || y >= zy_游_高) return;
    zy_游_缓[y * zy_游_宽 + x] = (uint32_t)(色 & 0xFFFFFF);
}

static void zy_游_矩形(int64_t x, int64_t y, int64_t w, int64_t h, int64_t 色) {
    zy_游_要开("`游戏.画矩形`");
    uint32_t c = (uint32_t)(色 & 0xFFFFFF);
    int64_t x0 = x < 0 ? 0 : x, y0 = y < 0 ? 0 : y;
    int64_t x1 = x + w, y1 = y + h;
    if (x1 > zy_游_宽) x1 = zy_游_宽;
    if (y1 > zy_游_高) y1 = zy_游_高;
    for (int64_t ty = y0; ty < y1; ty++) {
        uint32_t *行 = zy_游_缓 + ty * zy_游_宽;
        for (int64_t tx = x0; tx < x1; tx++) 行[tx] = c;
    }
}

static void zy_游_框(int64_t x, int64_t y, int64_t w, int64_t h, int64_t 色) {
    zy_游_矩形(x, y, w, 1, 色);
    zy_游_矩形(x, y + h - 1, w, 1, 色);
    zy_游_矩形(x, y, 1, h, 色);
    zy_游_矩形(x + w - 1, y, 1, h, 色);
}

static void zy_游_圆(int64_t cx, int64_t cy, int64_t r, int64_t 色) {
    zy_游_要开("`游戏.画圆`");
    if (r <= 0) { zy_游_点(cx, cy, 色); return; }
    uint32_t c = (uint32_t)(色 & 0xFFFFFF);
    int64_t rr = r * r;
    int64_t y0 = cy - r, y1 = cy + r;
    if (y0 < 0) y0 = 0;
    if (y1 >= zy_游_高) y1 = zy_游_高 - 1;
    for (int64_t y = y0; y <= y1; y++) {
        int64_t dy = y - cy;
        int64_t 剩 = rr - dy * dy;
        if (剩 < 0) continue;
        /* 手写整数平方根：不引 math.h，也不吃浮点 */
        int64_t 半 = 0, 位 = 1LL << 30;
        int64_t v = 剩;
        while (位 > v) 位 >>= 2;
        while (位) {
            if (v >= 半 + 位) { v -= 半 + 位; 半 = (半 >> 1) + 位; }
            else 半 >>= 1;
            位 >>= 2;
        }
        int64_t x0 = cx - 半, x1 = cx + 半;
        if (x0 < 0) x0 = 0;
        if (x1 >= zy_游_宽) x1 = zy_游_宽 - 1;
        uint32_t *行 = zy_游_缓 + y * zy_游_宽;
        for (int64_t x = x0; x <= x1; x++) 行[x] = c;
    }
}

/* ---------------- 贴图（裁剪 + 整格） ---------------- */

static void zy_游_贴(zy_值 图值, int64_t dx, int64_t dy,
                     int64_t sx, int64_t sy, int64_t sw, int64_t sh) {
    zy_游_要开("`游戏.画图`");
    zy_字典 *d;
    int64_t 图宽, 图高;
    zy_值 像素 = zy_游_图形(图值, &d, &图宽, &图高);
    if (sw <= 0 || sh <= 0) return;
    if (sx < 0) { dx -= sx; sw += sx; sx = 0; }
    if (sy < 0) { dy -= sy; sh += sy; sy = 0; }
    if (sx + sw > 图宽) sw = 图宽 - sx;
    if (sy + sh > 图高) sh = 图高 - sy;
    if (sw <= 0 || sh <= 0) return;
    const zy_值 *a = 像素.l->a;
    int64_t 源步 = 图宽;
    for (int64_t y = 0; y < sh; y++) {
        int64_t ty = dy + y;
        if (ty < 0) continue;
        if (ty >= zy_游_高) break;
        uint32_t *行 = zy_游_缓 + ty * zy_游_宽;
        const zy_值 *源 = a + (sy + y) * 源步 + sx;
        int64_t tx0 = dx < 0 ? 0 : dx;
        int64_t 起 = tx0 - dx;
        int64_t 止 = sw;
        if (dx + 止 > zy_游_宽) 止 = zy_游_宽 - dx;
        for (int64_t x = 起; x < 止; x++)
            行[dx + x] = (uint32_t)(源[x].i & 0xFFFFFF);
    }
}

static int64_t zy_游_色(int64_t 红, int64_t 绿, int64_t 蓝) {
    if (红 < 0 || 红 > 255) zy_致命("`游戏.色` 的红要 0~255");
    if (绿 < 0 || 绿 > 255) zy_致命("`游戏.色` 的绿要 0~255");
    if (蓝 < 0 || 蓝 > 255) zy_致命("`游戏.色` 的蓝要 0~255");
    return ((int64_t)(红 << 16)) | ((int64_t)(绿 << 8)) | 蓝;
}

static void zy_游_画图(zy_值 图值, int64_t x, int64_t y) {
    zy_字典 *d;
    int64_t 宽, 高;
    (void)zy_游_图形(图值, &d, &宽, &高);
    zy_游_贴(图值, x, y, 0, 0, 宽, 高);
}

/* ---------------- 图集 ---------------- */

static zy_值 zy_游_读图集(const char *路径, int64_t 格宽, int64_t 格高) {
    if (格宽 <= 0 || 格高 <= 0) zy_致命("`游戏.读图集` 的格宽格高要正整数");
    zy_值 图 = zy_读图(路径);
    zy_字典 *d;
    int64_t 宽, 高;
    (void)zy_游_图形(图, &d, &宽, &高);
    zy_字典 *集 = zy_字典新();
    zy_字典增(集, zy_值文("图"), 图);
    zy_字典增(集, zy_值文("格宽"), zy_值整(格宽));
    zy_字典增(集, zy_值文("格高"), zy_值整(格高));
    int64_t 列 = 宽 / 格宽, 行 = 高 / 格高;
    zy_字典增(集, zy_值文("列"), zy_值整(列));
    zy_字典增(集, zy_值文("行"), zy_值整(行));
    zy_字典增(集, zy_值文("格数"), zy_值整(列 * 行));
    return zy_值字典(集);
}

static void zy_游_贴格(zy_值 集值, int64_t 格号, int64_t x, int64_t y) {
    zy_游_要开("`游戏.画精灵`");
    if (集值.kind != ZY_字典) zy_致命("`画精灵` 的第一个参数要 `游戏.读图集` 的结果");
    zy_字典 *集 = 集值.m;
    int64_t 格宽 = zy_游_数(集, "格宽", 0), 格高 = zy_游_数(集, "格高", 0);
    int64_t 列 = zy_游_数(集, "列", 0), 格数 = zy_游_数(集, "格数", 0);
    if (格宽 <= 0 || 格高 <= 0 || 列 <= 0) zy_致命("图集没有格子（格宽格高超出图了？）");
    if (格号 < 0 || 格号 >= 格数)
        zy_致命(zy_拼("精灵格号越界：", zy_值显文(zy_值整(格号))));
    zy_值 图 = zy_字典取值(集, zy_值文("图"), zy_值整(0));
    zy_游_贴(图, x, y, (格号 % 列) * 格宽, (格号 / 列) * 格高, 格宽, 格高);
}

/* ---------------- 渲染批次 ---------------- */

typedef struct { zy_值 集; int64_t 格, x, y; } zy_游_一条;
static zy_游_一条 *zy_游_批 = NULL;
static int64_t zy_游_批n = 0, zy_游_批cap = 0;
static int zy_游_批开 = 0;

static void zy_游_批开始(void) {
    zy_游_要开("`游戏.批开始`");
    zy_游_批n = 0;
    zy_游_批开 = 1;
}

static void zy_游_批精灵(zy_值 集, int64_t 格, int64_t x, int64_t y) {
    if (!zy_游_批开) zy_致命("`批精灵` 要和 `批开始` / `批完毕` 配对写");
    if (zy_游_批n == zy_游_批cap) {
        zy_游_批cap = zy_游_批cap ? zy_游_批cap * 2 : 4096;
        zy_游_批 = (zy_游_一条 *)realloc(zy_游_批, (size_t)zy_游_批cap * sizeof(zy_游_一条));
        if (!zy_游_批) zy_致命("批次内存不够");
    }
    zy_游_一条 *条 = &zy_游_批[zy_游_批n++];
    条->集 = 集;
    条->格 = 格;
    条->x = x;
    条->y = y;
}

static void zy_游_批完毕(void) {
    if (!zy_游_批开) zy_致命("`批完毕` 之前没有 `批开始`");
    zy_游_批开 = 0;
    /* 一条条贴：数据已经在连续数组里，热循环里不再碰字典 */
    for (int64_t i = 0; i < zy_游_批n; i++) {
        zy_游_一条 *条 = &zy_游_批[i];
        zy_游_贴格(条->集, 条->格, 条->x, 条->y);
    }
}

/* ---------------- 帧循环 ---------------- */

static int zy_游_下一帧(void) {
    zy_游_要开("`游戏.下一帧`");
    if (zy_游_总帧 > 0 && zy_游_帧 >= zy_游_总帧) return 0;
    int64_t 今 = zy_游_时钟();
    int64_t 差 = 今 - zy_游_上帧;
    zy_游_上帧 = 今;
    zy_游_帧++;
    zy_游_dt = (double)差 / 1000.0;
    if (zy_游_dt > 0.25) zy_游_dt = 0.25;
    return 1;
}

static double zy_游_间隔(void) {
    if (zy_游_dt <= 0.0) return 1.0 / 60.0;
    return zy_游_dt;
}

static void zy_游_等帧(int64_t 毫秒) {
    if (毫秒 <= 0) return;
#ifdef _WIN32
    Sleep((DWORD)毫秒);
#else
    struct timespec ts;
    ts.tv_sec = 毫秒 / 1000;
    ts.tv_nsec = (毫秒 % 1000) * 1000000L;
    nanosleep(&ts, NULL);
#endif
}

static void zy_游_关闭(void) {
    free(zy_游_缓);
    zy_游_缓 = NULL;
    free(zy_游_批);
    zy_游_批 = NULL;
    zy_游_批n = zy_游_批cap = 0;
    zy_游_开 = 0;
    zy_游_宽 = zy_游_高 = 0;
}

/* ---------------- 帧缓冲当图用 / 存 PNG ---------------- */

static zy_值 zy_游_帧图(void) {
    zy_游_要开("`游戏.帧图`");
    int64_t n = zy_游_宽 * zy_游_高;
    zy_列表 *列 = zy_列表新();
    for (int64_t i = 0; i < n; i++)
        zy_列表增(列, zy_值整((int64_t)zy_游_缓[i]));
    zy_字典 *d = zy_字典新();
    zy_字典增(d, zy_值文("宽"), zy_值整(zy_游_宽));
    zy_字典增(d, zy_值文("高"), zy_值整(zy_游_高));
    zy_字典增(d, zy_值文("像素"), zy_值列表(列));
    return zy_值字典(d);
}

static void zy_游_存帧(const char *路径) {
    zy_值 图 = zy_游_帧图();
    zy_存图(路径, 图, 85);
}
"""
