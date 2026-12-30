# 从生成产物里捞回来的运行库 C 源码（后端 C 的“运行时头”整段）。
# 只保留 C 代码本身，生成器负责在它后面拼类 / 函数 / main。

运行时C = r"""\
/* 幼雅 → C，由 `zwyy 构建` 生成 */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <errno.h>
#include <setjmp.h>
#include <math.h>
#ifndef _WIN32
#include <pthread.h>
#endif

#ifdef _WIN32
#include <windows.h>
#endif

/* ---------------- 内存回收：登记分配 + 保守标记清扫 ----------------
   所有堆块登记在表里；回收时把栈、全局根、寄存器里的字节当指针扫一遍，
   摸得到的活，摸不到的整块 free。zy_值 按值拷贝的语义完全不用改。 */

#if defined(__GNUC__)
#define ZY_不内联 __attribute__((noinline))
#define ZY_线程局部 __thread
#elif defined(_MSC_VER)
#define ZY_不内联
#define ZY_线程局部 __declspec(thread)
#else
#define ZY_不内联
#define ZY_线程局部 _Thread_local
#endif

static void *(*zy_原malloc)(size_t) = malloc;
static void *(*zy_原realloc)(void *, size_t) = realloc;
static void (*zy_原free)(void *) = free;

typedef struct { void *p; size_t 大; } zy_块;
typedef struct { void *p; size_t 大; } zy_根项;

static zy_块 *zy_表 = NULL;
static size_t zy_表容 = 0;      /* 2 的幂 */
static size_t zy_表数 = 0;      /* 活块 + 墓碑 */
static size_t zy_活数 = 0;
static size_t zy_总字节 = 0;
static size_t zy_阈值 = (size_t)8 << 20;
static int zy_在收 = 0;
static int zy_日志 = -1;   /* -1 还没看过环境变量 ZY_GC_日志 */
static char *zy_栈底 = NULL;

/* ---------------- 堆锁与并行屏障（0.12.41）----------------
   问题：并行 遍历 会开最多 64 条线程，线程里同样会 malloc（拼接、列表增长…）。
   0.12.40 及以前有两条真实隐患：
     1) 登记表 zy_表 没有锁，多线程同时插入会互相踩；
     2) 线程里的分配一旦越过阈值就在**那条线程**里触发回收，扫描区间是
        [该线程的局部变量, 主线程栈底]，两点分属不同的栈，中间很可能是未映射页
        ——段错误；而且别的线程栈上还活着的指针不会被扫到，会被误当垃圾释放。

   现在：所有对 zy_表 的读写都在 zy_堆锁 里；zy_并行中 > 0 时线程只把回收请求
   记在 zy_该收 上，真正的回收一律等所有分片线程 join 完、由主线程补做
   （fork-join 屏障：那一刻只剩主线程一条栈，保守扫描的区间重新变得连续可用）。 */
#ifdef _WIN32
static SRWLOCK zy_堆锁 = SRWLOCK_INIT;
#define zy_堆加() AcquireSRWLockExclusive(&zy_堆锁)
#define zy_堆解() ReleaseSRWLockExclusive(&zy_堆锁)
#else
static pthread_mutex_t zy_堆锁 = PTHREAD_MUTEX_INITIALIZER;
#define zy_堆加() pthread_mutex_lock(&zy_堆锁)
#define zy_堆解() pthread_mutex_unlock(&zy_堆锁)
#endif
static int zy_并行中 = 0;   /* 正在跑的分片线程数（含主线程替跑的分片） */
static int zy_该收 = 0;     /* 并行期间攒下的回收请求 */

static zy_根项 *zy_根表 = NULL;
static size_t zy_根数 = 0, zy_根容 = 0;

static void zy_回收(void);
static void zy_运行根(void);   /* 运行库自带静态指针，也算根 */

static size_t zy_哈(void *p) {
    uint64_t x = (uint64_t)(uintptr_t)p;
    x ^= x >> 33;
    x *= 0xff51afd7ed558ccdULL;
    x ^= x >> 33;
    return (size_t)x;
}

static void zy_插(void *p, size_t 大) {
    if (!zy_表容 || (zy_表数 + 1) * 10 >= zy_表容 * 7) {
        size_t 新容 = zy_表容 ? zy_表容 * 2 : 1024;
        zy_块 *旧 = zy_表;
        size_t 旧容 = zy_表容;
        zy_表 = (zy_块 *)zy_原malloc(新容 * sizeof(zy_块));
        for (size_t i = 0; i < 新容; i++) { zy_表[i].p = NULL; zy_表[i].大 = (size_t)-1; }
        zy_表容 = 新容;
        zy_表数 = 0;
        zy_活数 = 0;
        for (size_t i = 0; i < 旧容; i++)
            if (旧[i].p) zy_插(旧[i].p, 旧[i].大);
        if (旧) zy_原free(旧);
    }
    size_t h = zy_哈(p) & (zy_表容 - 1);
    while (zy_表[h].p && zy_表[h].大 != (size_t)-1) h = (h + 1) & (zy_表容 - 1);
    zy_表[h].p = p;
    zy_表[h].大 = 大;
    zy_表数++;
    zy_活数++;
}

static int zy_找(void *p, size_t *大出) {
    if (!zy_表容 || !p) return 0;
    size_t h = zy_哈(p) & (zy_表容 - 1);
    while (zy_表[h].大 != (size_t)-1 || zy_表[h].p) {
        if (zy_表[h].p == p) {
            if (大出) *大出 = zy_表[h].大;
            return 1;
        }
        h = (h + 1) & (zy_表容 - 1);
    }
    return 0;
}

static void zy_删(void *p) {
    size_t 大 = 0;
    if (!zy_找(p, &大)) return;
    size_t h = zy_哈(p) & (zy_表容 - 1);
    while (zy_表[h].p != p) h = (h + 1) & (zy_表容 - 1);
    zy_表[h].p = NULL;           /* 墓碑：链没断，插入能复用 */
    zy_活数--;
    zy_总字节 -= 大;
}

static void *zy_分配(size_t 大) {
    if (大 == 0) 大 = 1;
    void *p = zy_原malloc(大);
    if (!p) { fputs("内存不够\n", stderr); exit(1); }
    int 该收 = 0;
    zy_堆加();
    zy_插(p, 大);
    zy_总字节 += 大;
    if (zy_栈底 && !zy_在收 && zy_总字节 > zy_阈值) {
        if (zy_并行中 > 0) zy_该收 = 1;   /* 线程里只记账，绝不在这里回收 */
        else 该收 = 1;
    }
    zy_堆解();
    if (该收) zy_回收();
    return p;
}

static void *zy_再分配(void *p, size_t 大) {
    if (!p) return zy_分配(大);
    if (大 == 0) 大 = 1;
    size_t 旧大 = 0;
    int 该收 = 0;
    zy_堆加();
    int 有 = zy_找(p, &旧大);
    void *q = zy_原realloc(p, 大);
    if (!q) { zy_堆解(); fputs("内存不够\n", stderr); exit(1); }
    if (有) zy_删(p);
    zy_插(q, 大);
    zy_总字节 += 大;
    if (zy_栈底 && !zy_在收 && zy_总字节 > zy_阈值) {
        if (zy_并行中 > 0) zy_该收 = 1;
        else 该收 = 1;
    }
    zy_堆解();
    if (该收) zy_回收();
    return q;
}

static void zy_释(void *p) {
    if (!p) return;
    zy_堆加();
    if (!zy_找(p, NULL)) { zy_堆解(); return; }  /* 表里没有：已被回收或非登记块，绝不二次 free */
    zy_删(p);
    zy_堆解();
    zy_原free(p);
}

void zy_根(void *p, size_t 大) {
    if (!p || !大) return;
    zy_堆加();
    if (zy_根数 == zy_根容) {
        zy_根容 = zy_根容 ? zy_根容 * 2 : 32;
        zy_根表 = (zy_根项 *)zy_原realloc(zy_根表, zy_根容 * sizeof(zy_根项));
    }
    zy_根表[zy_根数].p = p;
    zy_根表[zy_根数].大 = 大;
    zy_根数++;
    zy_堆解();
}

void zy_初始化(char *栈) {
    zy_栈底 = 栈;
    zy_运行根();
}

static int zy_比块(const void *x, const void *y) {
    const zy_块 *a = (const zy_块 *)x;
    const zy_块 *b = (const zy_块 *)y;
    return (a->p > b->p) - (a->p < b->p);
}

static long zy_查块(zy_块 *块们, size_t n, void *q) {
    size_t 低 = 0, 高 = n;
    while (低 < 高) {
        size_t 中 = (低 + 高) / 2;
        if ((char *)块们[中].p <= (char *)q) 低 = 中 + 1;
        else 高 = 中;
    }
    if (低 == 0) return -1;
    size_t i = 低 - 1;
    char *起 = (char *)块们[i].p;
    if ((char *)q >= 起 && (char *)q < 起 + 块们[i].大) return (long)i;
    return -1;
}

static void zy_标一(zy_块 *块们, size_t n, unsigned char *标,
                    size_t **队, size_t *队数, size_t *队容, void *q) {
    long i = zy_查块(块们, n, q);
    if (i < 0 || 标[i]) return;
    标[i] = 1;
    if (*队数 == *队容) {
        *队容 = *队容 ? *队容 * 2 : 1024;
        *队 = (size_t *)zy_原realloc(*队, *队容 * sizeof(size_t));
    }
    (*队)[(*队数)++] = (size_t)i;
}

static void zy_扫区(zy_块 *块们, size_t n, unsigned char *标,
                   size_t **队, size_t *队数, size_t *队容, char *起, char *止) {
    if (起 > 止) { char *t = 起; 起 = 止; 止 = t; }
    起 = (char *)(((uintptr_t)起 + sizeof(void *) - 1) & ~(uintptr_t)(sizeof(void *) - 1));
    for (char *p = 起; (uintptr_t)p + sizeof(void *) <= (uintptr_t)止; p += sizeof(void *)) {
        void *q = *(void **)(void *)p;
        if (q) zy_标一(块们, n, 标, 队, 队数, 队容, q);
    }
}

/* 清扫完把表重建一遍：只装存活块，墓碑和多余的桶全部丢掉，表不会越收越大 */
static void zy_重建表(zy_块 *块们, size_t n, unsigned char *标, size_t 活块数) {
    size_t 新容 = 1024;
    while (新容 < 活块数 * 2 + 16) 新容 <<= 1;
    zy_块 *新表 = (zy_块 *)zy_原malloc(新容 * sizeof(zy_块));
    for (size_t i = 0; i < 新容; i++) { 新表[i].p = NULL; 新表[i].大 = (size_t)-1; }
    for (size_t i = 0; i < n; i++) {
        if (!标[i]) continue;
        size_t h = zy_哈(块们[i].p) & (新容 - 1);
        while (新表[h].p) h = (h + 1) & (新容 - 1);
        新表[h] = 块们[i];
    }
    if (zy_表) zy_原free(zy_表);
    zy_表 = 新表;
    zy_表容 = 新容;
    zy_表数 = 活块数;
    zy_活数 = 活块数;
}

ZY_不内联 static void zy_回收(void) {
    zy_堆加();
    if (zy_在收 || !zy_栈底 || zy_并行中 > 0) {
        /* 并行块里（或已在收）：这一趟不扫栈，记下请求，等 join 完由主线程补 */
        if (zy_栈底 && zy_并行中 > 0) zy_该收 = 1;
        zy_堆解();
        return;
    }
    zy_在收 = 1;

    size_t n = 0;
    for (size_t i = 0; i < zy_表容; i++)
        if (zy_表[i].p) n++;
    if (n == 0) { zy_在收 = 0; zy_该收 = 0; zy_堆解(); return; }

    zy_块 *块们 = (zy_块 *)zy_原malloc(n * sizeof(zy_块));
    size_t k = 0;
    for (size_t i = 0; i < zy_表容; i++)
        if (zy_表[i].p) 块们[k++] = zy_表[i];
    n = k;
    qsort(块们, n, sizeof(zy_块), zy_比块);

    unsigned char *标 = (unsigned char *)zy_原malloc(n);
    memset(标, 0, n);
    size_t 队数 = 0, 队容 = 1024;
    size_t *队 = (size_t *)zy_原malloc(队容 * sizeof(size_t));

    /* 1) 栈 */
    char 我 = 0;
    zy_扫区(块们, n, 标, &队, &队数, &队容, &我, zy_栈底);

    /* 2) 全局根 */
    for (size_t i = 0; i < zy_根数; i++)
        zy_扫区(块们, n, 标, &队, &队数, &队容,
                (char *)zy_根表[i].p, (char *)zy_根表[i].p + zy_根表[i].大);

    /* 3) 寄存器：setjmp 把 callee-saved 寄存器倒进缓冲，再当字节扫 */
    {
        jmp_buf 寄;
        if (setjmp(寄) == 0)
            zy_扫区(块们, n, 标, &队, &队数, &队容,
                    (char *)&寄, (char *)&寄 + sizeof 寄);
    }

    /* 4) 顺着摸得到的东西继续摸 */
    while (队数) {
        size_t i = 队[--队数];
        zy_扫区(块们, n, 标, &队, &队数, &队容,
                (char *)块们[i].p, (char *)块们[i].p + 块们[i].大);
    }

    /* 5) 清扫 */
    size_t 存活 = 0, 存活块 = 0;
    for (size_t i = 0; i < n; i++) {
        if (标[i]) { 存活 += 块们[i].大; 存活块++; continue; }
        zy_删(块们[i].p);
        zy_原free(块们[i].p);
    }
    zy_重建表(块们, n, 标, 存活块);
    zy_阈值 = 存活 * 2 + ((size_t)4 << 20);
    if (zy_日志 < 0) zy_日志 = getenv("ZY_GC_LOG") ? 1 : 0;
    if (zy_日志)
        fprintf(stderr, "[幼雅GC] 扫过 %zu 块，留下 %zu 块 / %zu 字节，阈值调到 %zu 字节\n",
                n, 存活块, 存活, zy_阈值);
    zy_原free(队);
    zy_原free(标);
    zy_原free(块们);
    zy_在收 = 0;
    zy_该收 = 0;
    zy_堆解();
}

#define malloc zy_分配
#define realloc zy_再分配
#define free zy_释

static char *zy_拼(const char *a, const char *b) {
    size_t la = strlen(a), lb = strlen(b);
    char *r = (char *)malloc(la + lb + 1);
    memcpy(r, a, la);
    memcpy(r + la, b, lb);
    r[la + lb] = 0;
    return r;
}

/* ---------------- 错误运行库：setjmp/longjmp，错误可以被 `试错` 抓住 ---------------- */
typedef struct zy_错 {
    char 描述[256];      /* 自带缓冲区：抛错时拷进来，不会指向别人的栈 */
    char 类型名[64];
    char 码[16];         /* ZYxxxx：由 错误.py 的 码条目 生成，和解释器同一张表 */
    char 提示[256];      /* 归类和输出都要用：有些码只靠提示里的关键词才认得出来 */
    char 位置[96];
    struct zy_错 *原因;
} zy_错;

/* 错误对象转文本：和解释器 `显示 错误` 的写法对齐（<错误 类型：描述>） */
static void zy_致命(const char *消息);

/* 拷一份文本：错误对象的描述住在 `试错` 的局部栈里，
   直接 `zy_值文(e->描述)` 塞进字典，函数一返回就变成悬空指针。 */
static const char *zy_文持(const char *s) {
    if (!s) return "";
    size_t n = strlen(s);
    char *b = (char *)malloc(n + 1);
    if (!b) zy_致命("内存不够");
    memcpy(b, s, n + 1);
    return b;
}

static const char *zy_错文(zy_错 *e) {
    static ZY_线程局部 char 轮[4][420];   /* 并行块里几条线程同时转文本，池子必须各是各的 */
    static ZY_线程局部 int 序 = 0;
    char *s = 轮[序++ & 3];
    if (!e) return "<错误>";
    snprintf(s, sizeof 轮[0], "<错误 %s：%s>",
             e->类型名[0] ? e->类型名 : "错误", e->描述);
    return s;
}

typedef struct zy_框 {
#if defined(__GNUC__)
    void *缓冲[5];   /* __builtin_setjmp 的缓冲：不走 SEH 解栈，跳得干净 */
#else
    jmp_buf 缓冲;
#endif
    struct zy_框 *上;
} zy_框;

#if defined(__GNUC__)
#define ZY_存(框)  __builtin_setjmp((void **)(框)->缓冲)
#define ZY_跳(框)  __builtin_longjmp((void **)(框)->缓冲, 1)
#else
#define ZY_存(框)  setjmp((框)->缓冲)
#define ZY_跳(框)  longjmp((框)->缓冲, 1)
#endif
static zy_框 *zy_框栈 = NULL;
static zy_错 zy_错误;

/* 框放堆上：gcc -O2 会把栈上 jmp_buf 放进红区，longjmp 时被解栈机制自己踩掉 */
static zy_框 *zy_框压(void) {
    zy_框 *f = (zy_框 *)malloc(sizeof(zy_框));
    f->上 = zy_框栈;
    zy_框栈 = f;
    return f;
}
static void zy_框弹(zy_框 *f) {
    if (!f) return;
    if (zy_框栈 == f) zy_框栈 = f->上;
    free(f);
}

/* -g 构建时记录「现在执行到幼雅的第几行」，报错能直接指向源码 */
static int zy_行 = 0;
static const char *zy_文件 = "";

static void zy_致命(const char *消息);   /* 下面的除法、取模、断言都要用 */
static void zy_致命提示(const char *消息, const char *提示);

/* 归类表的实现在生成代码里（由 zwyy/错误.py 的 码条目 直接生成，
   这里只留原型：C 后端不手抄第二份关键词）。 */
static const char *zy_归类码(const char *类型名, const char *描述);

static zy_错 zy_新错(const char *描述, const char *类型名, const char *位置) {
    zy_错 e;
    memset(&e, 0, sizeof e);
    snprintf(e.描述, sizeof e.描述, "%s", 描述 ? 描述 : "");
    snprintf(e.类型名, sizeof e.类型名, "%s", 类型名 ? 类型名 : "错误");
    snprintf(e.码, sizeof e.码, "%s", zy_归类码(e.类型名, e.描述));
    snprintf(e.位置, sizeof e.位置, "%s", 位置 ? 位置 : "");
    e.原因 = NULL;
    return e;
}

/* 带提示的构造：归类时「消息 + 提示」一起看，和解释器 `归类码(类别, 消息, 提示)` 一致 */
static zy_错 zy_新错提示(const char *描述, const char *类型名, const char *位置,
                        const char *提示) {
    zy_错 e;
    char 全文[600];
    snprintf(全文, sizeof 全文, "%s %s", 描述 ? 描述 : "", 提示 ? 提示 : "");
    e = zy_新错(描述, 类型名, 位置);
    snprintf(e.码, sizeof e.码, "%s", zy_归类码(类型名, 全文));
    snprintf(e.提示, sizeof e.提示, "%s", 提示 ? 提示 : "");
    return e;
}

/* 调用栈：进函数压、出函数弹，报错时把「谁调的谁」打出来 */
#define ZY_栈深 256
static const char *zy_栈名[ZY_栈深];
static int zy_栈顶 = 0;
static void zy_入栈(const char *名) {
    if (zy_栈顶 < ZY_栈深) zy_栈名[zy_栈顶++] = 名;
}
static void zy_出栈(void) {
    if (zy_栈顶 > 0) zy_栈顶--;
}

__attribute__((noreturn)) static void zy_抛(zy_错 *错) {
    zy_错误 = *错;
    if (!zy_框栈) {
        fprintf(stderr, "幼雅 未捕获的错误 [%s]〔%s〕 %s%s%s\n",
                错->类型名, 错->码, 错->描述,
                错->位置[0] ? "  @" : "", 错->位置);
        if (错->提示[0]) fprintf(stderr, "  提示：%s\n", 错->提示);
        for (int i = zy_栈顶 - 1; i >= 0; i--) {
            fprintf(stderr, "  在 %s 里\n", zy_栈名[i]);
        }
        exit(1);
    }
    zy_框 *框 = zy_框栈;
    zy_框栈 = 框->上;
    ZY_跳(框);
}

/* `错误返回` 的类型匹配：错误 / 任意错误 / 异常 全抓；否则同名或后缀相同 */
static int zy_错误是(const char *名) {
    size_t a, b;
    if (!名 || !名[0]) return 1;
    if (!strcmp(名, "错误") || !strcmp(名, "任意错误") || !strcmp(名, "异常"))
        return 1;
    if (!strcmp(zy_错误.类型名, 名)) return 1;
    a = strlen(zy_错误.类型名); b = strlen(名);
    return (b <= a && !strcmp(zy_错误.类型名 + (a - b), 名)) ? 1 : 0;
}

/* 轮转缓冲池：同一个表达式里可能连着调好几次（gcc 会从右往左求值），
 * 只用一个 static 缓冲会互相覆盖，所以给 N 个槽轮着用。 */
#define ZY_文本槽 32
static const char *zy_整文本(int64_t v) {
    static ZY_线程局部 char 池[ZY_文本槽][32];
    static ZY_线程局部 int 位 = 0;
    char *b = 池[位];
    位 = (位 + 1) % ZY_文本槽;
    snprintf(b, 32, "%lld", (long long)v);
    return b;
}

/* 小数转文本：口径必须和解释器（Python 的 repr）逐字一致。
 * 0.12.42 之前这里用 %.15g，于是 `显示 0.1 + 0.2` 解释器打 0.30000000000000004、
 * 原生打 0.3 —— 同一份程序两边输出不一样，比数字丑一点严重得多。
 * 现在走「最短往返」：从 1 位有效数字往上试，第一个能原样读回来的就是它，
 * 和 Python 挑有效位数的规则一样；再按 Python 的排版规则决定定点还是指数
 * （指数 < -4 或 >= 16 用 e 写法，其余定点，整数值补 .0）。 */
static const char *zy_小数文本(double v) {
    static ZY_线程局部 char 池[ZY_文本槽][64];
    static ZY_线程局部 int 位 = 0;
    char *b = 池[位];
    位 = (位 + 1) % ZY_文本槽;
    /* 非有限值先说人话：解释器那边 `显示` 打「非数」「无穷大」「负无穷大」，
     * 这里必须一样。0.12.51 之前解释器在 inf/nan 上直接抛 Python 异常、
     * 原生这边打 inf/nan，两边都算不上「中文报错」。 */
    if (v != v) { snprintf(b, 64, "非数"); return b; }
    if (v > 1.7976931348623157e308 || v < -1.7976931348623157e308) {
        snprintf(b, 64, v > 0 ? "无穷大" : "负无穷大");
        return b;
    }
    char 试[48];
    int p = 17, 命中 = 0, i;
    for (i = 1; i <= 17; i++) {
        snprintf(试, sizeof 试, "%.*e", i - 1, v);
        if (strtod(试, NULL) == v) { p = i; 命中 = 1; break; }
    }
    if (!命中) p = 17;
    snprintf(试, sizeof 试, "%.*e", p - 1, v);
    const char *指 = strchr(试, 'e');
    if (!指) 指 = strchr(试, 'E');
    int e10 = 指 ? atoi(指 + 1) : 0;
    if (e10 < -4 || e10 >= 16) {
        snprintf(b, 64, "%.*e", p - 1, v);        /* 1e-06 / 1.5e+20 */
    } else {
        int 位小数 = (p - 1) - e10;
        if (位小数 < 0) 位小数 = 0;
        snprintf(b, 64, "%.*f", 位小数, v);       /* 0.1 / 120.0 */
        if (!strchr(b, '.')) {
            size_t L = strlen(b);
            if (L + 3 < 64) { b[L] = '.'; b[L + 1] = '0'; b[L + 2] = 0; }
        }
    }
    return b;
}

static const char *zy_布尔文本(int v) { return v ? "真" : "假"; }

/* 整除 / 取模：纯整数实现。
   以前整除走 floor((double)a/(double)b)，每次都要撞一次浮点转换与 libm 调用，
   循环里做下标/分块时非常贵；这里用「商 + 余数修正」拿同一份 Python 语义。 */
static inline int64_t zy_整除(int64_t a, int64_t b) {
    if (b == 0) zy_致命("除数为 0");
    int64_t q = a / b, r = a % b;
    if (r != 0 && ((r < 0) != (b < 0))) q--;
    return q;
}

/* 信任版：除数已经声明 `非零`，省掉零检查 */
/* 值域守卫：只有在 `--严格限制` 时才真的插检查（宏打开），
   平时是空函数体，内联后一个字节都不留。标了 `不越界` 的变量不出这行。 */
static inline void zy_界(int64_t v, int64_t 下, int64_t 上, const char *名) {
#ifdef ZY_严格限制
    if (v < 下 || v > 上) {
        static ZY_线程局部 char zy_界缓[256];
        snprintf(zy_界缓, sizeof zy_界缓,
                 "值域越界：%s = %lld，允许 [%lld, %lld]",
                 名, (long long)v, (long long)下, (long long)上);
        zy_致命(zy_界缓);
    }
#else
    (void)v; (void)下; (void)上; (void)名;
#endif
}

static inline int64_t zy_整qu(int64_t a, int64_t b) {
    int64_t q = a / b, r = a % b;
    if (r != 0 && ((r < 0) != (b < 0))) q--;
    return q;
}

static inline int64_t zy_模qu(int64_t a, int64_t b) {
    int64_t r = a % b;
    if (r != 0 && ((r < 0) != (b < 0))) r += b;
    return r;
}

static inline int64_t zy_取模(int64_t a, int64_t b) {
    if (b == 0) zy_致命("取模的除数为 0");
    int64_t r = a % b;
    if (r != 0 && ((r < 0) != (b < 0))) r += b;   /* Python 语义：结果跟随除数符号 */
    return r;
}

static double zy_除(double a, double b) {
    if (b == 0.0) zy_致命("除数为 0");
    return a / b;
}

static void zy_断言(int 条件, const char *消息) {
    if (!条件) {
        zy_错 e = zy_新错(消息 ? 消息 : "断言失败", "断言失败", "");
        if (zy_行 > 0) snprintf(e.位置, sizeof e.位置, "%s:%d", zy_文件, zy_行);
        zy_抛(&e);
    }
}

static void zy_致命提示(const char *消息, const char *提示) {
    zy_错 e = zy_新错提示(消息, "运行错误", "", 提示);
    if (zy_行 > 0) snprintf(e.位置, sizeof e.位置, "%s:%d", zy_文件, zy_行);
    zy_抛(&e);
}

static void zy_致命(const char *消息) {
    zy_错 e = zy_新错(消息, "运行错误", "");
    if (zy_行 > 0) snprintf(e.位置, sizeof e.位置, "%s:%d", zy_文件, zy_行);
    zy_抛(&e);
}

/* 整数溢出：幼雅语义是「64 位，越界就报错」；`--允许溢出` 时按 C 那样绕回。
   由编译期的 -DZY_溢出允许 决定，是常量——这样 `if (… && !zy_溢出允许)`
   在允许溢出时会被编译器整个删掉，热循环里不再有分支。 */
#ifndef ZY_溢出允许
#define ZY_溢出允许 0
#endif
static const int zy_溢出允许 = ZY_溢出允许;


static inline int64_t zy_整加(int64_t a, int64_t b) {
    int64_t r;
    if (__builtin_add_overflow(a, b, &r) && !zy_溢出允许)
        zy_致命("整数溢出：超出 64 位整数的范围");
    return r;
}

static inline int64_t zy_整减(int64_t a, int64_t b) {
    int64_t r;
    if (__builtin_sub_overflow(a, b, &r) && !zy_溢出允许)
        zy_致命("整数溢出：超出 64 位整数的范围");
    return r;
}

static inline int64_t zy_整乘(int64_t a, int64_t b) {
    int64_t r;
    if (__builtin_mul_overflow(a, b, &r) && !zy_溢出允许)
        zy_致命("整数溢出：超出 64 位整数的范围");
    return r;
}

/* 移位：C 的 `<<` 移进符号位是未定义行为，实测 gcc 给 0——`1 << 63` 会安静地变成 0，
   而解释器那边报「移位数要在 0~62 之间」。两边都不对：一个给错值、一个不给算。
   现在统一按解释器的口径：次数必须在 0~62；结果超出 64 位整数范围就报溢出。
   `--允许溢出` 时不检查，直接按 C 的绕回走（和加减乘的约定一致）。 */
static inline int64_t zy_左移(int64_t a, int64_t b) {
    if (b < 0 || b > 62) {
        char 消息[96];
        snprintf(消息, sizeof 消息, "移位数要在 0~62 之间，这里是 %lld", (long long)b);
        zy_致命(消息);
    }
    if (!a || !b) return a;
#if defined(__SIZEOF_INT128__)
    {
        __int128 r = ((__int128)a) << b;
        if ((r > (__int128)INT64_MAX || r < (__int128)INT64_MIN) && !zy_溢出允许)
            zy_致命("整数溢出：超出 64 位整数的范围");
        return (int64_t)r;
    }
#else
    return (int64_t)((uint64_t)a << b);   /* 没有 __int128 时不检查，按绕回走 */
#endif
}

static inline int64_t zy_右移(int64_t a, int64_t b) {
    if (b < 0 || b > 62) {
        char 消息[96];
        snprintf(消息, sizeof 消息, "移位数要在 0~62 之间，这里是 %lld", (long long)b);
        zy_致命(消息);
    }
    return a >> b;
}

/* 字面量太大：解释器是运行期报「整数溢出」，这里也得是运行期——
   构建期拒绝会让同一份源码「解释器能跑、原生版编译都过不去」。 */
__attribute__((noreturn)) static int64_t zy_整超(const char *文本) {
    (void)文本;
    zy_致命("整数溢出：超出 64 位整数的范围");
}

static int64_t zy_整反(int64_t a) {
    int64_t r;
    if (__builtin_sub_overflow((int64_t)0, a, &r) && !zy_溢出允许)
        zy_致命("整数溢出：超出 64 位整数的范围");
    return r;
}


/* ---------------- 类运行库：每个对象头一个「类型」，类型里一张「方法槽表」 ---------------- */
typedef struct zy_类 zy_类;
struct zy_类 {
    const char *名;
    void **方法;      /* 按全局槽位放函数指针，NULL = 这个类没有 */
    int64_t 槽数;
    const char *(*文)(void *);   /* 这个类的显示文字（协议值靠它拿真身） */
};

typedef struct { const zy_类 *类型; } zy_头;   /* 任何对象的前 8 字节都是它 */


/* ---------------- 列表运行库：带类型的值 + 动态数组 ---------------- */
enum { ZY_空 = 0, ZY_整数 = 1, ZY_小数 = 2, ZY_布尔 = 3, ZY_文本 = 4, ZY_列表 = 5, ZY_字典 = 6, ZY_元组 = 7, ZY_集合 = 8, ZY_实例 = 9 };

typedef struct zy_值 {
    int64_t kind;
    union {                     /* 一个值只会是其中一种，共用一块内存 */
        int64_t i;              /* 整数 / 布尔 */
        double  d;              /* 小数 */
        struct zy_列表 *l;
        struct zy_字典 *m;
        struct zy_元组 *u;
    };
    const char *s;              /* 文本内容 / 实例的类名 */
} zy_值;

typedef struct zy_元组 {
    int64_t n;
    zy_值 *a;
} zy_元组;

typedef struct zy_列表 {
    int64_t n, cap;
    zy_值 *a;
} zy_列表;

static void zy_致命(const char *消息);   /* 先声明：下面的除法要用它 */

static zy_值 zy_值整(int64_t v) { zy_值 x; memset(&x, 0, sizeof x); x.kind = ZY_整数; x.i = v; return x; }
static zy_值 zy_值小(double v) { zy_值 x; memset(&x, 0, sizeof x); x.kind = ZY_小数; x.d = v; return x; }
static zy_值 zy_值布(int v) { zy_值 x; memset(&x, 0, sizeof x); x.kind = ZY_布尔; x.i = v ? 1 : 0; return x; }
static zy_值 zy_值文(const char *v) { zy_值 x; memset(&x, 0, sizeof x); x.kind = ZY_文本; x.s = v; return x; }
static zy_值 zy_值列表(zy_列表 *v) { zy_值 x; memset(&x, 0, sizeof x); x.kind = ZY_列表; x.l = v; return x; }
static zy_值 zy_值字典(struct zy_字典 *v) { zy_值 x; memset(&x, 0, sizeof x); x.kind = ZY_字典; x.m = v; return x; }
static zy_值 zy_值元组(zy_元组 *v) { zy_值 x; memset(&x, 0, sizeof x); x.kind = ZY_元组; x.u = v; return x; }

static zy_元组 *zy_元组造(int64_t 个数, zy_值 *项) {
    zy_元组 *t = (zy_元组 *)malloc(sizeof(zy_元组));
    t->n = 个数;
    t->a = (zy_值 *)malloc((size_t)(个数 ? 个数 : 1) * sizeof(zy_值));
    for (int64_t k = 0; k < 个数; k++) t->a[k] = 项[k];
    return t;
}

static zy_值 zy_元组取(zy_元组 *t, int64_t i) {
    int64_t n = t->n;
    if (i < 0) i += n;
    if (i < 0 || i >= n) zy_致命("元组下标越界");
    return t->a[i];
}

static zy_列表 *zy_列表新(void) {
    zy_列表 *l = (zy_列表 *)malloc(sizeof(zy_列表));
    l->n = 0; l->cap = 4;
    l->a = (zy_值 *)malloc((size_t)l->cap * sizeof(zy_值));
    return l;
}

static void zy_列表备(zy_列表 *l, int64_t 需) {
    if (需 <= l->cap) return;
    while (l->cap < 需) l->cap *= 2;
    l->a = (zy_值 *)realloc(l->a, (size_t)l->cap * sizeof(zy_值));
}

static int64_t zy_下界(zy_列表 *l, int64_t i, int 允许末尾) {
    int64_t 上 = 允许末尾 ? l->n : l->n - 1;
    if (i < 0) i += l->n;
    if (i < 0 || i > 上) {
        char b[128];
        snprintf(b, sizeof b, "索引 %lld 超出范围（长度 %lld）",
                 (long long)i, (long long)l->n);
        zy_致命提示(b, "幼雅会让越界报错，而不是静默返回空；切片才会自动夹取");
    }
    return i;
}

static void zy_列表增(zy_列表 *l, zy_值 v) {
    zy_列表备(l, l->n + 1);
    l->a[l->n++] = v;
}

static zy_值 zy_列表取(zy_列表 *l, int64_t i) {
    return l->a[zy_下界(l, i, 0)];
}

static void zy_列表设(zy_列表 *l, int64_t i, zy_值 v) {
    l->a[zy_下界(l, i, 0)] = v;
}

/* ---------------- 整数列：`列表<整数>` 的连续存储 ----------------
   普通列表每个元素是一个 24 字节的 zy_值，整数列表 30 万次追加/求和
   会一路踩缓存；这里换成连续的 int64，一个元素 8 字节，和手写 C 同构。*/
typedef struct { int64_t *a; size_t n, cap; } zy_整列;

static zy_整列 *zy_整列新(void) {
    zy_整列 *z = (zy_整列 *)malloc(sizeof(zy_整列));
    z->n = 0; z->cap = 32;   /* 整列起步就给 32：构建工程里全是「一上来猛追加」的热循环，
                                从 4 起翻倍要多走 3 次 realloc 和几轮小拷贝 */
    z->a = (int64_t *)malloc((size_t)z->cap * sizeof(int64_t));
    return z;
}

static void zy_整列备(zy_整列 *z, size_t 需) {
    if (需 <= z->cap) return;
    while (z->cap < 需) z->cap *= 2;
    z->a = (int64_t *)realloc(z->a, z->cap * sizeof(int64_t));
}

static void zy_整列加(zy_整列 *z, int64_t v) {
    zy_整列备(z, z->n + 1);
    z->a[z->n++] = v;
}

static int64_t zy_整列界(zy_整列 *z, int64_t i) {
    int64_t 上 = (int64_t)z->n - 1;
    if (i < 0) i += (int64_t)z->n;
    if (i < 0 || i > 上) {
        char b[128];
        snprintf(b, sizeof b, "索引 %lld 超出范围（长度 %lld）",
                 (long long)i, (long long)z->n);
        zy_致命提示(b, "幼雅会让越界报错，而不是静默返回空；切片才会自动夹取");
    }
    return i;
}

static int64_t zy_整列取(zy_整列 *z, int64_t i) {
    return z->a[zy_整列界(z, i)];
}

static void zy_整列设(zy_整列 *z, int64_t i, int64_t v) {
    z->a[zy_整列界(z, i)] = v;
}

static zy_列表 *zy_整列出值(zy_整列 *z) {
    zy_列表 *l = zy_列表新();
    for (size_t i = 0; i < z->n; i++) zy_列表增(l, zy_值整(z->a[i]));
    return l;
}

static int64_t zy_整列和(zy_整列 *z) {
    int64_t 总 = 0;
    for (size_t i = 0; i < z->n; i++) 总 += z->a[i];
    return 总;
}

/* ---- 整列（列表<整数> 的连续 int64 存储）上的列表方法 ----
   语义要和普通列表一模一样，不然「加了标注就少一堆方法」等于挖坑。*/
static void zy_整列插(zy_整列 *z, int64_t i, int64_t v) {
    int64_t 长 = (int64_t)z->n;
    if (i < 0) i += 长;
    if (i < 0) i = 0;
    if (i > 长) i = 长;
    zy_整列备(z, z->n + 1);
    memmove(&z->a[i + 1], &z->a[i], (size_t)(长 - i) * sizeof(int64_t));
    z->a[i] = v;
    z->n++;
}

static int64_t zy_整列查(zy_整列 *z, int64_t v) {
    for (size_t i = 0; i < z->n; i++) if (z->a[i] == v) return (int64_t)i;
    return -1;
}

static int64_t zy_整列计(zy_整列 *z, int64_t v) {
    int64_t 个 = 0;
    for (size_t i = 0; i < z->n; i++) if (z->a[i] == v) 个++;
    return 个;
}

static int zy_整列含(zy_整列 *z, int64_t v) {
    return zy_整列查(z, v) >= 0;
}

static void zy_整列删(zy_整列 *z, int64_t v) {
    int64_t 位 = zy_整列查(z, v);
    if (位 < 0) zy_致命("列表里没有这个整数");
    memmove(&z->a[位], &z->a[位 + 1],
            (size_t)((int64_t)z->n - 位 - 1) * sizeof(int64_t));
    z->n--;
}

static void zy_整列清(zy_整列 *z) { z->n = 0; }

static void zy_整列倒(zy_整列 *z) {
    for (size_t i = 0, j = z->n ? z->n - 1 : 0; i < j; i++, j--) {
        int64_t t = z->a[i]; z->a[i] = z->a[j]; z->a[j] = t;
    }
}

static int zy_整列比(const void *x, const void *y) {
    int64_t a = *(const int64_t *)x, b = *(const int64_t *)y;
    return (a > b) - (a < b);
}

static void zy_整列排(zy_整列 *z, int 倒序) {
    qsort(z->a, z->n, sizeof(int64_t), zy_整列比);
    if (倒序) zy_整列倒(z);
}

static zy_整列 *zy_整列复(zy_整列 *z) {
    zy_整列 *新 = zy_整列新();
    zy_整列备(新, z->n);
    if (z->n) memcpy(新->a, z->a, z->n * sizeof(int64_t));
    新->n = z->n;
    return 新;
}

static zy_整列 *zy_整列后加(zy_整列 *z, int64_t v) {
    zy_整列 *新 = zy_整列复(z);
    zy_整列加(新, v);
    return 新;
}

static zy_整列 *zy_整列后倒(zy_整列 *z) {
    zy_整列 *新 = zy_整列复(z);
    zy_整列倒(新);
    return 新;
}

static zy_整列 *zy_整列后排(zy_整列 *z, int 倒序) {
    zy_整列 *新 = zy_整列复(z);
    zy_整列排(新, 倒序);
    return 新;
}

static int64_t zy_整列弹(zy_整列 *z, int 有下标, int64_t i) {
    if (!z->n) zy_致命("空列表不能弹出");
    int64_t 位 = 有下标 ? zy_整列界(z, i) : (int64_t)z->n - 1;
    int64_t v = z->a[位];
    memmove(&z->a[位], &z->a[位 + 1],
            (size_t)((int64_t)z->n - 位 - 1) * sizeof(int64_t));
    z->n--;
    return v;
}

static void zy_列表插(zy_列表 *l, int64_t i, zy_值 v) {
    i = zy_下界(l, i, 1);
    zy_列表备(l, l->n + 1);
    memmove(&l->a[i + 1], &l->a[i], (size_t)(l->n - i) * sizeof(zy_值));
    l->a[i] = v;
    l->n++;
}

static zy_值 zy_列表弹(zy_列表 *l, int 带索引, int64_t i) {
    if (l->n == 0) zy_致命("空列表不能 `弹出`");
    if (带索引) {
        i = zy_下界(l, i, 0);
    } else {
        i = l->n - 1;
    }
    zy_值 v = l->a[i];
    memmove(&l->a[i], &l->a[i + 1], (size_t)(l->n - i - 1) * sizeof(zy_值));
    l->n--;
    return v;
}

static int zy_字典等(struct zy_字典 *a, struct zy_字典 *b);   /* 后面定义 */

static int zy_值等(zy_值 a, zy_值 b) {
    if (a.kind != b.kind) {
        if ((a.kind == ZY_整数 || a.kind == ZY_小数) &&
            (b.kind == ZY_整数 || b.kind == ZY_小数)) {
            double x = a.kind == ZY_整数 ? (double)a.i : a.d;
            double y = b.kind == ZY_整数 ? (double)b.i : b.d;
            return x == y;
        }
        return 0;
    }
    switch (a.kind) {
    case ZY_整数: return a.i == b.i;
    case ZY_小数: return a.d == b.d;
    case ZY_布尔: return a.i == b.i;
    case ZY_文本: return strcmp(a.s, b.s) == 0;
    case ZY_字典: return zy_字典等(a.m, b.m);
    case ZY_元组: {
        if (a.u == b.u) return 1;
        if (!a.u || !b.u || a.u->n != b.u->n) return 0;
        for (int64_t k = 0; k < a.u->n; k++)
            if (!zy_值等(a.u->a[k], b.u->a[k])) return 0;
        return 1;
    }
    case ZY_实例: return a.u == b.u;
    case ZY_列表: {
        if (a.l == b.l) return 1;
        if (!a.l || !b.l || a.l->n != b.l->n) return 0;
        for (int64_t k = 0; k < a.l->n; k++)
            if (!zy_值等(a.l->a[k], b.l->a[k])) return 0;
        return 1;
    }
    }
    return 0;
}

static int64_t zy_列表找(zy_列表 *l, zy_值 v) {
    for (int64_t k = 0; k < l->n; k++) if (zy_值等(l->a[k], v)) return k;
    return -1;
}

static int zy_列表含(zy_列表 *l, zy_值 v) { return zy_列表找(l, v) >= 0; }

static int64_t zy_列表数(zy_列表 *l, zy_值 v) {
    int64_t s = 0;
    for (int64_t k = 0; k < l->n; k++) if (zy_值等(l->a[k], v)) s++;
    return s;
}

static void zy_列表移(zy_列表 *l, zy_值 v) {
    int64_t k = zy_列表找(l, v);
    if (k < 0) zy_致命("`移除` 的值不在列表里");
    memmove(&l->a[k], &l->a[k + 1], (size_t)(l->n - k - 1) * sizeof(zy_值));
    l->n--;
}

static void zy_列表清(zy_列表 *l) { l->n = 0; }

static void zy_列表反(zy_列表 *l) {
    for (int64_t k = 0, j = l->n - 1; k < j; k++, j--) {
        zy_值 t = l->a[k]; l->a[k] = l->a[j]; l->a[j] = t;
    }
}

static zy_列表 *zy_列表复(zy_列表 *l) {
    zy_列表 *r = zy_列表新();
    for (int64_t k = 0; k < l->n; k++) zy_列表增(r, l->a[k]);
    return r;
}

static void zy_列表扩(zy_列表 *l, zy_列表 *别) {
    for (int64_t k = 0; k < 别->n; k++) zy_列表增(l, 别->a[k]);
}

static zy_列表 *zy_列表连(zy_列表 *a, zy_列表 *b) {
    zy_列表 *r = zy_列表复(a);
    zy_列表扩(r, b);
    return r;
}

static zy_列表 *zy_列表切(zy_列表 *l, int64_t 有起, int64_t 起,
                          int64_t 有止, int64_t 止, int64_t 步) {
    int64_t n = l->n;
    if (步 == 0) zy_致命("切片步长不能是 0");
    if (步 > 0) {
        if (!有起) 起 = 0;
        else { if (起 < 0) 起 += n; if (起 < 0) 起 = 0; if (起 > n) 起 = n; }
        if (!有止) 止 = n;
        else { if (止 < 0) 止 += n; if (止 < 0) 止 = 0; if (止 > n) 止 = n; }
    } else {
        if (!有起) 起 = n - 1;
        else { if (起 < 0) 起 += n; if (起 > n - 1) 起 = n - 1; if (起 < -1) 起 = -1; }
        if (!有止) 止 = -1;
        else { if (止 < 0) 止 += n; if (止 > n - 1) 止 = n - 1; if (止 < -1) 止 = -1; }
    }
    zy_列表 *r = zy_列表新();
    for (int64_t i = 起; 步 > 0 ? i < 止 : i > 止; i += 步)
        zy_列表增(r, l->a[i]);
    return r;
}

static zy_列表 *zy_列表造(int64_t 个数, zy_值 *项) {
    zy_列表 *l = zy_列表新();
    for (int64_t k = 0; k < 个数; k++) zy_列表增(l, 项[k]);
    return l;
}

static zy_列表 *zy_区间(int64_t 起, int64_t 止) {
    zy_列表 *l = zy_列表新();
    for (int64_t k = 起; k < 止; k++) zy_列表增(l, zy_值整(k));
    return l;
}

/* 区间带步长：和解释器一样按 Python range 的口径，步长可负 */
static zy_列表 *zy_区间步(int64_t 起, int64_t 止, int64_t 步) {
    zy_列表 *l = zy_列表新();
    if (步 == 0) zy_致命("区间步长不能是 0");
    if (步 > 0) {
        for (int64_t k = 起; k < 止; k += 步) zy_列表增(l, zy_值整(k));
    } else {
        for (int64_t k = 起; k > 止; k += 步) zy_列表增(l, zy_值整(k));
    }
    return l;
}

static int zy_值比(zy_值 a, zy_值 b) {
    if (a.kind == ZY_整数 && b.kind == ZY_整数) return (a.i > b.i) - (a.i < b.i);
    if ((a.kind == ZY_整数 || a.kind == ZY_小数) &&
        (b.kind == ZY_整数 || b.kind == ZY_小数)) {
        double x = a.kind == ZY_整数 ? (double)a.i : a.d;
        double y = b.kind == ZY_整数 ? (double)b.i : b.d;
        return (x > y) - (x < y);
    }
    if (a.kind == ZY_文本 && b.kind == ZY_文本) {
        int r = strcmp(a.s, b.s);
        return (r > 0) - (r < 0);
    }
    return (a.kind > b.kind) - (a.kind < b.kind);
}

static int zy_比升(const void *x, const void *y) {
    return zy_值比(*(const zy_值 *)x, *(const zy_值 *)y);
}
static int zy_比降(const void *x, const void *y) {
    return zy_值比(*(const zy_值 *)y, *(const zy_值 *)x);
}

static void zy_列表排(zy_列表 *l, int 倒序) {
    qsort(l->a, (size_t)l->n, sizeof(zy_值), 倒序 ? zy_比降 : zy_比升);
}

/* 带键函数排序：键已经算好放在 键[] 里，元素和键一起搬（插入排序，稳定） */
static void zy_按键排(zy_列表 *l, zy_值 *键, int64_t n, int 倒序) {
    for (int64_t i = 1; i < n; i++) {
        zy_值 k = 键[i], v = l->a[i];
        int64_t j = i - 1;
        while (j >= 0) {
            int c = zy_值比(键[j], k);
            if (倒序 ? (c < 0) : (c > 0)) { 键[j + 1] = 键[j]; l->a[j + 1] = l->a[j]; j--; }
            else break;
        }
        键[j + 1] = k; l->a[j + 1] = v;
    }
}

/* ---------------- 字典运行库：插入顺序 + 开放寻址索引 ---------------- */

static const char *zy_值文本(zy_值 v);   /* 后面定义 */

typedef struct { zy_值 k, v; int 删; } zy_项;

typedef struct zy_字典 {
    int64_t n;          /* 活着的条目数 */
    int64_t 槽;          /* 用掉的槽数（含墓碑） */
    int64_t 墓碑;        /* 已删掉的槽数 */
    int64_t cap;
    zy_项 *项;
    int64_t *索引;      /* 存「项下标 + 1」，0 表示空槽 */
    int64_t 索引容;
} zy_字典;

static uint64_t zy_哈希(zy_值 v) {
    uint64_t h = 1469598103934665603ULL;
    switch (v.kind) {
    case ZY_整数: h ^= (uint64_t)v.i; h *= 1099511628211ULL; break;
    case ZY_布尔: h ^= (uint64_t)v.i + 7u; h *= 1099511628211ULL; break;
    case ZY_小数: { uint64_t b; memcpy(&b, &v.d, sizeof b); h ^= b; h *= 1099511628211ULL; break; }
    case ZY_文本: { const char *p = v.s; while (*p) { h ^= (unsigned char)*p++; h *= 1099511628211ULL; } break; }
    case ZY_列表: h ^= (uint64_t)(uintptr_t)v.l; h *= 1099511628211ULL; break;
    case ZY_字典: h ^= (uint64_t)(uintptr_t)v.m; h *= 1099511628211ULL; break;
    default: h ^= (uint64_t)v.kind;
    }
    return h;
}

static void zy_字典排(zy_字典 *d) {
    d->索引容 = d->cap * 2;
    free(d->索引);
    d->索引 = (int64_t *)malloc((size_t)d->索引容 * sizeof(int64_t));
    memset(d->索引, 0, (size_t)d->索引容 * sizeof(int64_t));
    for (int64_t i = 0; i < d->槽; i++) {
        if (d->项[i].删) continue;
        uint64_t j = zy_哈希(d->项[i].k) & (uint64_t)(d->索引容 - 1);
        while (d->索引[j]) j = (j + 1) & (uint64_t)(d->索引容 - 1);
        d->索引[j] = i + 1;
    }
}

static zy_字典 *zy_字典新(void) {
    zy_字典 *d = (zy_字典 *)malloc(sizeof(zy_字典));
    d->n = 0; d->槽 = 0; d->墓碑 = 0; d->cap = 4;
    d->项 = (zy_项 *)malloc((size_t)d->cap * sizeof(zy_项));
    d->索引 = NULL;
    d->索引容 = 0;
    zy_字典排(d);
    return d;
}

static int64_t zy_字典找(zy_字典 *d, zy_值 k) {
    if (!d->索引容) return -1;
    uint64_t j = zy_哈希(k) & (uint64_t)(d->索引容 - 1);
    while (d->索引[j]) {
        int64_t i = d->索引[j] - 1;
        if (zy_值等(d->项[i].k, k)) return i;
        j = (j + 1) & (uint64_t)(d->索引容 - 1);
    }
    return -1;
}

static void zy_字典增(zy_字典 *d, zy_值 k, zy_值 v) {
    int64_t i = zy_字典找(d, k);
    if (i >= 0) { d->项[i].v = v; return; }
    if (d->槽 + 1 > d->cap) {
        d->cap *= 2;
        d->项 = (zy_项 *)realloc(d->项, (size_t)d->cap * sizeof(zy_项));
    }
    d->项[d->槽].k = k;
    d->项[d->槽].v = v;
    d->项[d->槽].删 = 0;
    d->槽++;
    d->n++;
    if (d->槽 * 2 >= d->索引容) {
        zy_字典排(d);
    } else {
        uint64_t j = zy_哈希(k) & (uint64_t)(d->索引容 - 1);
        while (d->索引[j]) j = (j + 1) & (uint64_t)(d->索引容 - 1);
        d->索引[j] = d->槽;
    }
}

static zy_值 zy_字典取(zy_字典 *d, zy_值 k) {
    int64_t i = zy_字典找(d, k);
    if (i < 0) {
        char b[256];
        snprintf(b, sizeof b, "字典里没有键 %s", zy_值文本(k));
        zy_致命(b);
    }
    return d->项[i].v;
}

static zy_值 zy_字典取值(zy_字典 *d, zy_值 k, zy_值 默认) {
    int64_t i = zy_字典找(d, k);
    return i < 0 ? 默认 : d->项[i].v;
}

static int zy_字典含(zy_字典 *d, zy_值 k) { return zy_字典找(d, k) >= 0; }

/* 压实：把墓碑真正抹掉（只在墓碑占比高时才做，均摊 O(1)） */
static void zy_字典压实(zy_字典 *d) {
    int64_t 写 = 0;
    for (int64_t 读 = 0; 读 < d->槽; 读++) {
        if (d->项[读].删) continue;
        if (写 != 读) d->项[写] = d->项[读];
        写++;
    }
    d->槽 = 写;
    d->墓碑 = 0;
    zy_字典排(d);
}

static void zy_字典删(zy_字典 *d, zy_值 k) {
    uint64_t 掩 = 0, j = 0;
    int64_t 位 = -1, 项 = -1;
    if (d->索引容) {
        掩 = (uint64_t)(d->索引容 - 1);
        j = zy_哈希(k) & 掩;
        while (d->索引[j]) {
            int64_t i = d->索引[j] - 1;
            if (zy_值等(d->项[i].k, k)) { 位 = (int64_t)j; 项 = i; break; }
            j = (j + 1) & 掩;
        }
    }
    if (项 < 0) {
        char b[256];
        snprintf(b, sizeof b, "字典里没有键 %s", zy_值文本(k));
        zy_致命(b);
    }
    d->项[项].删 = 1;
    d->墓碑++;
    d->n--;
    /* 线性探测表里删槽要反向移位，否则后面同哈希的键就找不到了 */
    {
        uint64_t 空 = j;
        uint64_t q = (j + 1) & 掩;
        while (d->索引[q]) {
            uint64_t 家 = zy_哈希(d->项[d->索引[q] - 1].k) & 掩;
            int 该挪 = (空 <= q) ? (家 <= 空 || 家 > q) : (家 <= 空 && 家 > q);
            if (该挪) { d->索引[空] = d->索引[q]; 空 = q; }
            q = (q + 1) & 掩;
        }
        d->索引[空] = 0;
    }
    if (d->墓碑 > 8 && d->墓碑 * 2 > d->n) zy_字典压实(d);
}

static void zy_字典清(zy_字典 *d) { d->n = 0; d->槽 = 0; d->墓碑 = 0; zy_字典排(d); }

static zy_字典 *zy_字典复(zy_字典 *d) {
    zy_字典 *r = zy_字典新();
    for (int64_t i = 0; i < d->槽; i++) {
        if (d->项[i].删) continue;
        zy_字典增(r, d->项[i].k, d->项[i].v);
    }
    return r;
}

static zy_列表 *zy_字典键(zy_字典 *d) {
    zy_列表 *l = zy_列表新();
    for (int64_t i = 0; i < d->槽; i++) {
        if (d->项[i].删) continue;
        zy_列表增(l, d->项[i].k);
    }
    return l;
}

static zy_列表 *zy_字典值(zy_字典 *d) {
    zy_列表 *l = zy_列表新();
    for (int64_t i = 0; i < d->槽; i++) {
        if (d->项[i].删) continue;
        zy_列表增(l, d->项[i].v);
    }
    return l;
}

static zy_字典 *zy_字典造(int64_t 对, zy_值 *键, zy_值 *值) {
    zy_字典 *d = zy_字典新();
    for (int64_t i = 0; i < 对; i++) zy_字典增(d, 键[i], 值[i]);
    return d;
}

/* ---------------- 集合：内部就是「键 -> 空」的字典，天然去重 ---------------- */

static zy_值 zy_值集合(zy_字典 *v) { zy_值 x; memset(&x, 0, sizeof x); x.kind = ZY_集合; x.m = v; return x; }
/* 实例进容器：指针放在 .u 里，类名放在 .s 里（显示用） */
static zy_值 zy_值实例(void *p, const char *名) {
    zy_值 x;
    memset(&x, 0, sizeof x);
    x.kind = ZY_实例;
    x.u = (zy_元组 *)p;
    x.s = 名 ? 名 : "实例";
    return x;
}

/* 任意值上调用户类自己的方法（`桩.次数()`、`上级.深度()`、`构子.加(片)`）：
   C 后端给每个类、每个方法槽生成一个统一入口 (自, 个数, 参表)，
   这里按「类名 + 槽号」查到它再转发。 */
static const char *zy_值显文(zy_值 v);   /* 后面才定义，这里先声明 */

typedef zy_值 (*zy_统方法)(void *自, int64_t 个, const zy_值 *参);
typedef struct { const char *类; int64_t 槽; zy_统方法 码; } zy_统项;
static zy_统项 *zy_统表 = NULL;
static int64_t zy_统数 = 0, zy_统容 = 0;

static void zy_统加(const char *类, int64_t 槽, zy_统方法 码) {
    if (zy_统数 == zy_统容) {
        zy_统容 = zy_统容 ? zy_统容 * 2 : 32;
        zy_统表 = (zy_统项 *)realloc(zy_统表, sizeof(zy_统项) * (size_t)zy_统容);
        if (!zy_统表) zy_致命("内存不够");
    }
    zy_统表[zy_统数].类 = 类;
    zy_统表[zy_统数].槽 = 槽;
    zy_统表[zy_统数].码 = 码;
    zy_统数++;
}

static zy_值 zy_任调实例(zy_值 自, int64_t 槽, int64_t 个, const zy_值 *参) {
    if (自.kind != ZY_实例) {
        zy_致命(zy_拼("这个值身上没有方法可调，它是：", zy_值显文(自)));
        return zy_值整(0);
    }
    const zy_类 *类 = ((zy_头 *)(intptr_t)自.u)->类型;
    if (类) {
        for (int64_t k = 0; k < zy_统数; k++) {
            if (zy_统表[k].槽 == 槽 && strcmp(zy_统表[k].类, 类->名) == 0)
                return zy_统表[k].码((void *)(intptr_t)自.u, 个, 参);
        }
        zy_致命(zy_拼("这个类上没有这个方法：", 类->名));
    } else {
        zy_致命("这个值没有类型信息");
    }
    return zy_值整(0);
}

/* 任意实例按字段名取：（类和字段名在生成期就定了，这里只是查两张表） */
typedef zy_值 (*zy_取字型)(void *自, int64_t 号);
typedef struct { const char *类; zy_取字型 码; } zy_字项;
static zy_字项 *zy_字表 = NULL;
static int64_t zy_字数 = 0, zy_字容 = 0;

static void zy_字加(const char *类, zy_取字型 码) {
    if (zy_字数 == zy_字容) {
        zy_字容 = zy_字容 ? zy_字容 * 2 : 32;
        zy_字表 = (zy_字项 *)realloc(zy_字表, sizeof(zy_字项) * (size_t)zy_字容);
        if (!zy_字表) zy_致命("内存不够");
    }
    zy_字表[zy_字数].类 = 类;
    zy_字表[zy_字数].码 = 码;
    zy_字数++;
}

typedef struct { const char *名; int64_t 号; } zy_字名项;
static zy_字名项 *zy_字名表 = NULL;
static int64_t zy_字名数 = 0, zy_字名容 = 0;

static void zy_字名加(const char *名, int64_t 号) {
    if (zy_字名数 == zy_字名容) {
        zy_字名容 = zy_字名容 ? zy_字名容 * 2 : 64;
        zy_字名表 = (zy_字名项 *)realloc(zy_字名表, sizeof(zy_字名项) * (size_t)zy_字名容);
        if (!zy_字名表) zy_致命("内存不够");
    }
    zy_字名表[zy_字名数].名 = 名;
    zy_字名表[zy_字名数].号 = 号;
    zy_字名数++;
}

static int64_t zy_字段号(const char *名) {
    if (名) {
        for (int64_t k = 0; k < zy_字名数; k++)
            if (strcmp(zy_字名表[k].名, 名) == 0) return zy_字名表[k].号;
    }
    return -1;
}

static zy_值 zy_值字段(zy_值 自, const char *键, int64_t 号) {
    if (!键) 键 = "";
    if (自.kind == ZY_实例 && 自.u) {
        const zy_类 *类 = ((zy_头 *)(intptr_t)自.u)->类型;
        if (类) {
            for (int64_t k = 0; k < zy_字数; k++) {
                if (strcmp(zy_字表[k].类, 类->名) == 0)
                    return zy_字表[k].码((void *)(intptr_t)自.u, 号);
            }
        }
    }
    zy_致命(zy_拼("`", zy_拼(键, zy_拼("` 取不出来（这个值是 ",
          zy_拼(zy_值显文(自), "），它所在的类没有登记字段")))));
    return zy_值整(0);
}

/* 协议值（void *）：静态上只知道协议，显示时问运行期真实类 */
static zy_值 zy_值协议(void *p) {
    zy_值 x;
    memset(&x, 0, sizeof x);
    x.kind = ZY_实例;
    x.u = (zy_元组 *)p;
    x.s = (p && ((zy_头 *)p)->类型 && ((zy_头 *)p)->类型->文)
              ? ((zy_头 *)p)->类型->文(p) : "实例";
    return x;
}

static zy_字典 *zy_集合新(void) { return zy_字典新(); }static void zy_集合增(zy_字典 *s, zy_值 v) { zy_字典增(s, v, zy_值整(0)); }

static int zy_集合含(zy_字典 *s, zy_值 v) { return zy_字典含(s, v); }

static void zy_集合删(zy_字典 *s, zy_值 v) { zy_字典删(s, v); }

static zy_字典 *zy_集合造(int64_t n, zy_值 *项) {
    zy_字典 *s = zy_字典新();
    for (int64_t i = 0; i < n; i++) zy_字典增(s, 项[i], zy_值整(0));
    return s;
}

static zy_字典 *zy_集合复(zy_字典 *s) {
    zy_字典 *r = zy_字典新();
    if (!s) return r;
    for (int64_t i = 0; i < s->槽; i++) {
        if (s->项[i].删) continue;
        zy_字典增(r, s->项[i].k, zy_值整(0));
    }
    return r;
}

/* 遍历 / 转列表：取全部键 */
static zy_列表 *zy_集合列(zy_字典 *s) { return zy_字典键(s); }

static int zy_串升(const void *a, const void *b) {
    return strcmp(*(const char *const *)a, *(const char *const *)b);
}

static int zy_字典等(struct zy_字典 *a, struct zy_字典 *b) {
    if (a == b) return 1;
    if (!a || !b || a->n != b->n) return 0;
    for (int64_t i = 0; i < a->槽; i++) {
        if (a->项[i].删) continue;
        if (!zy_字典含(b, a->项[i].k)) return 0;
        if (!zy_值等(zy_字典取(b, a->项[i].k), a->项[i].v)) return 0;
    }
    return 1;
}
/* ---------------- 值的文本化（与解释器的 检视 对齐） ---------------- */

typedef struct { char *p; size_t n, cap; } zy_缓;

/* 已知长度的写：跳过 strlen，拼 `"行{i}"` 这种热路径时省一半开销 */
static void zy_缓写字(zy_缓 *b, const char *s, size_t k) {
    if (b->n + k + 1 > b->cap) {
        while (b->n + k + 1 > b->cap) b->cap = b->cap ? b->cap * 2 : 64;
        b->p = (char *)realloc(b->p, b->cap);
    }
    memcpy(b->p + b->n, s, k);
    b->n += k;
    b->p[b->n] = 0;
}

static void zy_缓写整(zy_缓 *b, int64_t v) {
    char t[32];
    int k = snprintf(t, sizeof t, "%lld", (long long)v);
    zy_缓写字(b, t, (size_t)k);
}

static void zy_缓写小(zy_缓 *b, double v) {
    char t[64];
    int k;
    if (v == (double)(int64_t)v && fabs(v) < 1e15)
        k = snprintf(t, sizeof t, "%lld.0", (long long)v);
    else
        k = snprintf(t, sizeof t, "%g", v);
    zy_缓写字(b, t, (size_t)k);
}

static void zy_缓写(zy_缓 *b, const char *s) {
    size_t k = strlen(s);
    if (b->n + k + 1 > b->cap) {
        while (b->n + k + 1 > b->cap) b->cap = b->cap ? b->cap * 2 : 64;
        b->p = (char *)realloc(b->p, b->cap);
    }
    memcpy(b->p + b->n, s, k);
    b->n += k;
    b->p[b->n] = 0;
}

/* 文本带引号时的转义（与 Python 的 repr 对齐：\ " “ ”） */
static void zy_文写引(zy_缓 *b, const char *s) {
    zy_缓写(b, "“");
    const unsigned char *p = (const unsigned char *)s;
    while (*p) {
        if (*p == '\\') {
            zy_缓写(b, "\\\\"); p++;
        } else if (p[0] == 0xE2 && p[1] == 0x80 && p[2] == 0x9C) {
            zy_缓写(b, "\\“"); p += 3;
        } else if (p[0] == 0xE2 && p[1] == 0x80 && p[2] == 0x9D) {
            zy_缓写(b, "\\”"); p += 3;
        } else {
            char t[2]; t[0] = (char)*p; t[1] = 0;
            zy_缓写(b, t); p++;
        }
    }
    zy_缓写(b, "”");
}

static int zy_是集合(zy_值 v) {
    return v.kind == ZY_列表 || v.kind == ZY_字典 || v.kind == ZY_元组;
}

static void zy_缩进(zy_缓 *b, int 层) {
    for (int k = 0; k < 层; k++) zy_缓写(b, "  ");
}

/* 集合的显示：｛按文本排好，用中文逗号｝——和解释器 检视 一致 */
static void zy_集合写(zy_缓 *b, zy_字典 *s) {
    if (!s || s->n == 0) { zy_缓写(b, "｛｝"); return; }
    int64_t n = s->n, i = 0;
    const char **串 = (const char **)malloc(sizeof(const char *) * (size_t)n);
    for (int64_t k = 0; k < s->槽; k++) {
        if (s->项[k].删) continue;
        串[i++] = zy_值文本(s->项[k].k);
    }
    qsort(串, (size_t)i, sizeof(const char *), zy_串升);
    zy_缓写(b, "｛");
    for (int64_t k = 0; k < i; k++) {
        if (k) zy_缓写(b, "，");
        zy_缓写(b, 串[k]);
    }
    zy_缓写(b, "｝");
    free((void *)串);
}

static void zy_值写深(zy_缓 *b, zy_值 v, int 深) {
    if (深 > 6) { zy_缓写(b, "…"); return; }
    char 数[64];
    switch (v.kind) {
    case ZY_整数: snprintf(数, sizeof 数, "%lld", (long long)v.i); zy_缓写(b, 数); break;
    case ZY_小数: zy_缓写(b, zy_小数文本(v.d)); break;
    case ZY_布尔: zy_缓写(b, v.i ? "真" : "假"); break;
    case ZY_文本: zy_文写引(b, v.s); break;
    case ZY_元组: {
        if (!v.u || v.u->n == 0) { zy_缓写(b, "〈〉"); break; }
        zy_缓写(b, "〈");
        for (int64_t k = 0; k < v.u->n; k++) {
            if (k) zy_缓写(b, "，");
            zy_值写深(b, v.u->a[k], 深 + 1);
        }
        if (v.u->n == 1) zy_缓写(b, "，");
        zy_缓写(b, "〉");
        break;
    }
    case ZY_集合: zy_集合写(b, v.m); break;
    case ZY_实例: zy_缓写(b, v.s ? v.s : "实例"); break;
    case ZY_字典: {
        if (!v.m || v.m->n == 0) { zy_缓写(b, "【】"); break; }
        zy_缓写(b, "【");
        int 首 = 1;
        for (int64_t k = 0; k < v.m->槽; k++) {
            if (v.m->项[k].删) continue;
            if (!首) zy_缓写(b, "，");
            首 = 0;
            zy_值写深(b, v.m->项[k].k, 深 + 1);
            zy_缓写(b, "：");
            zy_值写深(b, v.m->项[k].v, 深 + 1);
        }
        zy_缓写(b, "】");
        break;
    }
    case ZY_列表: {
        if (!v.l || v.l->n == 0) { zy_缓写(b, "[]"); break; }
        /* 一律紧凑单行：与解释器 检视 口径一致 */
        zy_缓写(b, "[");
        for (int64_t k = 0; k < v.l->n; k++) {
            if (k) zy_缓写(b, "，");
            zy_值写深(b, v.l->a[k], 深 + 1);
        }
        zy_缓写(b, "]");
        break;
    }
    default: zy_缓写(b, "空"); break;
    }
}

static void zy_值写(zy_缓 *b, zy_值 v) { zy_值写深(b, v, 0); }

/* 缓冲收尾：保证以 0 结尾并交出指针（与 `构建` 块配合） */
static const char *zy_缓取(zy_缓 *b) {
    if (!b->p) zy_缓写(b, "");
    return b->p;
}

static const char *zy_值文本(zy_值 v) {
    zy_缓 b; b.p = NULL; b.n = 0; b.cap = 0;
    zy_缓写(&b, "");
    zy_值写(&b, v);
    return b.p ? b.p : "";
}


static const char *zy_值显示(zy_值 v) {
    if (v.kind == ZY_文本) return v.s ? v.s : "";
    return zy_值文本(v);
}

static const char *zy_连接(zy_列表 *l, const char *隔) {
    zy_缓 b; b.p = NULL; b.n = 0; b.cap = 0;
    zy_缓写(&b, "");
    for (int64_t i = 0; i < l->n; i++) {
        if (i) zy_缓写(&b, 隔);
        zy_缓写(&b, zy_值显示(l->a[i]));
    }
    return b.p ? b.p : "";
}

/* ---------------- 文本运行库：一律按 UTF-8 码点算长度 / 下标 / 切片 ---------------- */

/* 一个 UTF-8 字符占几个字节（不合法字节按 1 字节处理，绝不越界） */
static int64_t zy_码步(const unsigned char *p) {
    unsigned char c = *p;
    if (c < 0x80) return 1;
    if ((c & 0xE0) == 0xC0 && p[1] && (p[1] & 0xC0) == 0x80) return 2;
    if ((c & 0xF0) == 0xE0 && p[1] && p[2] &&
        (p[1] & 0xC0) == 0x80 && (p[2] & 0xC0) == 0x80) return 3;
    if ((c & 0xF8) == 0xF0 && p[1] && p[2] && p[3] &&
        (p[1] & 0xC0) == 0x80 && (p[2] & 0xC0) == 0x80 &&
        (p[3] & 0xC0) == 0x80) return 4;
    return 1;
}

/* 码点个数（= 解释器里 文本.长度() 的结果，不是字节数） */
static int64_t zy_码长(const char *s) {
    const unsigned char *p = (const unsigned char *)s;
    int64_t n = 0;
    while (*p) { p += zy_码步(p); n++; }
    return n;
}

/* 第 位 个码点的字节偏移（位 == 长度 时给出结尾偏移） */
static int64_t zy_文偏(const char *s, int64_t 位) {
    const unsigned char *p = (const unsigned char *)s;
    int64_t k = 0;
    while (k < 位 && *p) { p += zy_码步(p); k++; }
    return (int64_t)((const char *)p - s);
}

static zy_缓 zy_新缓(void) {
    zy_缓 b; b.p = NULL; b.n = 0; b.cap = 0;
    zy_缓写(&b, "");
    return b;
}

static void zy_文加段(zy_缓 *b, const char *p, int64_t 宽) {
    char t[8];
    if (宽 <= 0 || 宽 > 6) return;
    memcpy(t, p, (size_t)宽);
    t[宽] = 0;
    zy_缓写(b, t);
}

/* 一个空白字符占几字节：0 表示不是空白 */
static int64_t zy_空白宽(const unsigned char *p) {
    unsigned char c = *p;
    if (c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\v' || c == '\f')
        return 1;
    if (c == 0xE3 && p[1] == 0x80 && p[2] == 0x80) return 3;   /* U+3000 全角空格 */
    if (c == 0xC2 && p[1] == 0xA0) return 2;                    /* U+00A0 */
    return 0;
}

static int64_t zy_文长(const char *s) { return zy_码长(s); }

static const char *zy_文取(const char *s, int64_t i) {
    int64_t n = zy_码长(s);
    if (i < 0) i += n;
    if (i < 0 || i >= n) {
        char m[160];
        snprintf(m, sizeof m, "索引 %lld 超出范围（长度 %lld）",
                 (long long)i, (long long)n);
        zy_致命提示(m, "幼雅会让越界报错，而不是静默返回空；切片才会自动夹取");
    }
    const unsigned char *p = (const unsigned char *)s + zy_文偏(s, i);
    zy_缓 b = zy_新缓();
    zy_文加段(&b, (const char *)p, zy_码步(p));
    return zy_缓取(&b);
}

static const char *zy_文切(const char *s, int64_t 有起, int64_t 起,
                          int64_t 有止, int64_t 止, int64_t 步) {
    int64_t n = zy_码长(s);
    if (步 == 0) zy_致命("切片步长不能是 0");
    if (步 > 0) {
        if (!有起) 起 = 0;
        else { if (起 < 0) 起 += n; if (起 < 0) 起 = 0; if (起 > n) 起 = n; }
        if (!有止) 止 = n;
        else { if (止 < 0) 止 += n; if (止 < 0) 止 = 0; if (止 > n) 止 = n; }
    } else {
        if (!有起) 起 = n - 1;
        else { if (起 < 0) 起 += n; if (起 > n - 1) 起 = n - 1; if (起 < -1) 起 = -1; }
        if (!有止) 止 = -1;
        else { if (止 < 0) 止 += n; if (止 > n - 1) 止 = n - 1; if (止 < -1) 止 = -1; }
    }
    zy_缓 b = zy_新缓();
    for (int64_t i = 起; 步 > 0 ? i < 止 : i > 止; i += 步) {
        const unsigned char *p = (const unsigned char *)s + zy_文偏(s, i);
        zy_文加段(&b, (const char *)p, zy_码步(p));
    }
    return zy_缓取(&b);
}

static const char *zy_文复(const char *s, int64_t 次) {
    zy_缓 b = zy_新缓();
    for (int64_t k = 0; k < 次; k++) zy_缓写(&b, s);
    return zy_缓取(&b);
}

/* 补齐：按码点宽度，用 `填` 的第一个字符补在左（右对齐）或右（左对齐） */
static const char *zy_文补(const char *s, int64_t 宽, const char *填, int 右) {
    int64_t n = zy_码长(s);
    if (n >= 宽) return s;
    const unsigned char *fp = (const unsigned char *)填;
    int64_t 填宽 = (fp && *fp) ? zy_码步(fp) : 1;
    if (!fp || !*fp) 填 = " ";
    zy_缓 b = zy_新缓();
    int64_t 补 = 宽 - n;
    if (右) for (int64_t k = 0; k < 补; k++) zy_文加段(&b, 填, 填宽);
    zy_缓写(&b, s);
    if (!右) for (int64_t k = 0; k < 补; k++) zy_文加段(&b, 填, 填宽);
    return zy_缓取(&b);
}

/* 替换：全部替换（与 Python 的 str.replace 一致） */
static const char *zy_文替(const char *s, const char *从, const char *到) {
    zy_缓 b = zy_新缓();
    size_t 长 = strlen(从);
    if (长 == 0) {                         /* 空串：插在每个字符之间和两端 */
        zy_缓写(&b, 到);
        const unsigned char *p = (const unsigned char *)s;
        while (*p) {
            int64_t 宽 = zy_码步(p);
            zy_文加段(&b, (const char *)p, 宽);
            zy_缓写(&b, 到);
            p += 宽;
        }
        return zy_缓取(&b);
    }
    const char *p = s;
    while (1) {
        const char *q = strstr(p, 从);
        if (!q) { zy_缓写(&b, p); break; }
        if (q != p) {
            size_t k = (size_t)(q - p);
            char *段 = (char *)malloc(k + 1);
            memcpy(段, p, k);
            段[k] = 0;
            zy_缓写(&b, 段);
            free(段);
        }
        zy_缓写(&b, 到);
        p = q + 长;
    }
    return zy_缓取(&b);
}

/* 分割：给定分隔符 */
static zy_列表 *zy_文分割(const char *s, const char *隔) {
    if (!隔 || !*隔) zy_致命("`分割()` 的分隔符不能是空文本");
    size_t 长 = strlen(隔);
    zy_列表 *l = zy_列表新();
    const char *p = s;
    while (1) {
        const char *q = strstr(p, 隔);
        if (!q) { zy_列表增(l, zy_值文(p)); break; }
        size_t k = (size_t)(q - p);
        char *段 = (char *)malloc(k + 1);
        memcpy(段, p, k);
        段[k] = 0;
        zy_列表增(l, zy_值文(段));
        p = q + 长;
    }
    return l;
}

/* 分割：不给参数 → 按空白切，多段空白算一个，去掉首尾空段 */
static zy_列表 *zy_文分割空白(const char *s) {
    zy_列表 *l = zy_列表新();
    const unsigned char *p = (const unsigned char *)s;
    while (*p) {
        while (*p && zy_空白宽(p)) p += zy_空白宽(p);
        if (!*p) break;
        const unsigned char *起 = p;
        while (*p && !zy_空白宽(p)) p += zy_码步(p);
        size_t k = (size_t)(p - 起);
        char *段 = (char *)malloc(k + 1);
        memcpy(段, 起, k);
        段[k] = 0;
        zy_列表增(l, zy_值文(段));
    }
    return l;
}

/* 分割行：按 \n、\r\n、\r 切，结尾的换行不产生空行（与 splitlines 一致） */
static zy_列表 *zy_文分割行(const char *s) {
    zy_列表 *l = zy_列表新();
    const char *p = s;
    while (*p) {
        const char *q = p;
        while (*q && *q != '\n' && *q != '\r') q++;
        size_t k = (size_t)(q - p);
        char *段 = (char *)malloc(k + 1);
        memcpy(段, p, k);
        段[k] = 0;
        zy_列表增(l, zy_值文(段));
        if (*q == '\r' && q[1] == '\n') q += 2;
        else if (*q) q += 1;
        p = q;
    }
    return l;
}

/* 查找：返回码点下标，找不到 -1（与 Python 的 str.find 一致） */
static int64_t zy_文找(const char *s, const char *子) {
    if (!*子) return 0;
    const char *q = strstr(s, 子);
    if (!q) return -1;
    size_t k = (size_t)(q - s);
    char *段 = (char *)malloc(k + 1);
    memcpy(段, s, k);
    段[k] = 0;
    int64_t 位 = zy_码长(段);
    free(段);
    return 位;
}

static int zy_是左(const char *方向) {
    return strcmp(方向, "左") == 0 || strcmp(方向, "左对齐") == 0;
}

static int zy_文含(const char *s, const char *子) { return strstr(s, 子) != NULL; }

static int zy_文头(const char *s, const char *子) {
    size_t k = strlen(子);
    return strncmp(s, 子, k) == 0;
}

static int zy_文尾(const char *s, const char *子) {
    size_t 长 = strlen(s), k = strlen(子);
    if (k > 长) return 0;
    return strcmp(s + (长 - k), 子) == 0;
}

/* 去空白：左 = 去头部，右 = 去尾部（与 Python 的 strip 一致） */
static const char *zy_文去空(const char *s, int 左, int 右) {
    const unsigned char *起 = (const unsigned char *)s;
    const unsigned char *尾 = 起 + strlen(s);
    if (左) while (*起 && zy_空白宽(起)) 起 += zy_空白宽(起);
    if (右) {
        while (尾 > 起) {
            /* 回退一个字符 */
            const unsigned char *p = 尾 - 1;
            int64_t 宽 = 1;
            while (p > 起 && ((*p & 0xC0) == 0x80)) { p--; 宽++; }
            if (!zy_空白宽(p)) break;
            尾 = 尾 - 宽;
        }
    }
    zy_缓 b = zy_新缓();
    char *段 = (char *)malloc((size_t)(尾 - 起) + 1);
    memcpy(段, 起, (size_t)(尾 - 起));
    段[尾 - 起] = 0;
    zy_缓写(&b, 段);
    free(段);
    return zy_缓取(&b);
}

/* 大小写：只改 ASCII 字母，中文原样 */
static const char *zy_文大小(const char *s, int 上) {
    zy_缓 b = zy_新缓();
    for (const char *p = s; *p; p++) {
        char c = *p;
        if (上 && c >= 'a' && c <= 'z') c = (char)(c - 'a' + 'A');
        else if (!上 && c >= 'A' && c <= 'Z') c = (char)(c - 'A' + 'a');
        char t[2]; t[0] = c; t[1] = 0;
        zy_缓写(&b, t);
    }
    return zy_缓取(&b);
}

/* ---------------- 格式词：定点小数 / 千分位 / 百分比 ---------------- */

static const char *zy_定点(double v, int64_t 位) {
    char t[96];
    if (位 < 0) 位 = 0;
    if (位 > 12) 位 = 12;
    snprintf(t, sizeof t, "%.*f", (int)位, v);
    zy_缓 b = zy_新缓();
    zy_缓写(&b, t);
    return zy_缓取(&b);
}

static void zy_千分加(zy_缓 *b, const char *整) {
    const char *p = 整;
    if (*p == '-') { zy_缓写(b, "-"); p++; }
    size_t L = strlen(p);
    for (size_t i = 0; i < L; i++) {
        zy_文加段(b, p + i, 1);
        size_t 剩 = L - 1 - i;
        if (剩 > 0 && 剩 % 3 == 0) zy_缓写(b, ",");
    }
}

static const char *zy_千分整(int64_t v) {
    char 数[32];
    snprintf(数, sizeof 数, "%lld", (long long)v);
    zy_缓 b = zy_新缓();
    zy_千分加(&b, 数);
    return zy_缓取(&b);
}

static const char *zy_千分小(double v) {
    char 数[96];
    snprintf(数, sizeof 数, "%.2f", v);
    char *点 = strchr(数, '.');
    char 整[64];
    if (点) {
        size_t k = (size_t)(点 - 数);
        memcpy(整, 数, k);
        整[k] = 0;
    } else {
        snprintf(整, sizeof 整, "%s", 数);
    }
    zy_缓 b = zy_新缓();
    zy_千分加(&b, 整);
    if (点) zy_缓写(&b, 点);
    return zy_缓取(&b);
}

static const char *zy_百分比(double v) {
    char t[64];
    snprintf(t, sizeof t, "%.0f%%", v * 100.0);
    zy_缓 b = zy_新缓();
    zy_缓写(&b, t);
    return zy_缓取(&b);
}



/* ---------------- 标准库运行库：数学 / 时间 / 随机 / 文件 / 系统 ---------------- */
/* 只做解释器已经承诺的那几件事；解释器没有的、C 里做不干净的，一律在生成期报「不支持」。 */
#include <time.h>
#include <sys/stat.h>
#include <dirent.h>

#ifdef _WIN32
#include <direct.h>
#define ZY_建一层(p) _mkdir(p)
#else
#include <unistd.h>
#define ZY_建一层(p) mkdir(p, 0777)
#endif

static ZY_线程局部 char zy_时缓冲[256];
static zy_列表 *zy_参数缓存 = NULL;

/* 运行库自身持有的堆指针：登记成根，否则会被当成垃圾清掉 */
static void zy_运行根(void) {
    static int 已登 = 0;
    if (已登) return;
    已登 = 1;
    zy_根(&zy_框栈, sizeof zy_框栈);        /* 试错帧链 */
    zy_根(&zy_错误, sizeof zy_错误);        /* 最近一次错误：类型/描述/位置都是堆文本 */
    zy_根(&zy_文件, sizeof zy_文件);        /* 当前源文件名 */
    zy_根(&zy_参数缓存, sizeof zy_参数缓存); /* 命令行参数列表缓存 */
}

static char *zy_文拷(const char *s) {
    size_t n = strlen(s);
    char *r = (char *)malloc(n + 1);
    memcpy(r, s, n + 1);
    return r;
}

static uint64_t zy_随机态 = 0x9E3779B97F4A7C15ULL;

/* xorshift64*：解释器用的是同一套，所以给了种子两边序列完全一致 */
static uint64_t zy_随机下(void) {
    uint64_t x = zy_随机态;
    x ^= x >> 12;
    x ^= x << 25;
    x ^= x >> 27;
    zy_随机态 = x;
    return x * 0x2545F4914F6CDD1DULL;
}

static void zy_设定种子(int64_t 种) {
    zy_随机态 = (uint64_t)种;
    if (!zy_随机态) zy_随机态 = 0x9E3779B97F4A7C15ULL;
    zy_随机下();
    zy_随机下();
}

static void zy_随机种(void) {
    zy_设定种子((int64_t)((uint64_t)time(NULL) ^ (uint64_t)(uintptr_t)&zy_时缓冲));
}

static void zy_延时(double 秒) {
    if (秒 <= 0) return;
#ifdef _WIN32
    Sleep((DWORD)(秒 * 1000.0 + 0.5));
#else
    struct timespec 休;
    休.tv_sec = (time_t)秒;
    休.tv_nsec = (long)((秒 - (double)休.tv_sec) * 1e9);
    nanosleep(&休, NULL);
#endif
}

static void zy_本地时间(time_t t, struct tm *出) {
#ifdef _WIN32
    localtime_s(出, &t);
#else
    localtime_r(&t, 出);
#endif
}

static const char *zy_现在(void) {
    struct tm 本地;
    zy_本地时间(time(NULL), &本地);
    strftime(zy_时缓冲, sizeof zy_时缓冲, "%Y-%m-%d %H:%M:%S", &本地);
    return zy_时缓冲;
}

static const char *zy_今天(void) {
    struct tm 本地;
    zy_本地时间(time(NULL), &本地);
    strftime(zy_时缓冲, sizeof zy_时缓冲, "%Y-%m-%d", &本地);
    return zy_时缓冲;
}

static double zy_时间戳(void) {
#ifdef _WIN32
    FILETIME ft;
    ULARGE_INTEGER u;
    GetSystemTimeAsFileTime(&ft);
    u.LowPart = ft.dwLowDateTime;
    u.HighPart = ft.dwHighDateTime;
    return (double)(u.QuadPart - 116444736000000000ULL) / 10000000.0;
#else
    struct timespec 时;
    clock_gettime(CLOCK_REALTIME, &时);
    return (double)时.tv_sec + (double)时.tv_nsec / 1e9;
#endif
}

static double zy_计时(void) {
#ifdef _WIN32
    LARGE_INTEGER 频, 数;
    QueryPerformanceFrequency(&频);
    QueryPerformanceCounter(&数);
    return (double)数.QuadPart / (double)频.QuadPart;
#else
    struct timespec 时;
    clock_gettime(CLOCK_MONOTONIC, &时);
    return (double)时.tv_sec + (double)时.tv_nsec / 1e9;
#endif
}

static const char *zy_时间格式化(double 戳, const char *格式) {
    struct tm 本地;
    zy_本地时间((time_t)戳, &本地);
    if (!strftime(zy_时缓冲, sizeof zy_时缓冲, 格式, &本地)) zy_时缓冲[0] = 0;
    return zy_时缓冲;
}

static int64_t zy_随机整数(int64_t 下, int64_t 上) {
    if (上 < 下) zy_致命("随机整数：上界比下界还小");
    uint64_t 宽 = (uint64_t)(上 - 下) + 1ULL;
    return 下 + (int64_t)(zy_随机下() % 宽);
}

static double zy_随机小数(double 下, double 上) {
    double 抽 = (double)(zy_随机下() >> 11) * (1.0 / 9007199254740992.0);
    return 下 + (上 - 下) * 抽;
}

static zy_值 zy_随机选择(zy_列表 *l) {
    if (!l->n) zy_致命("空列表不能 `选择`");
    return l->a[zy_随机下() % (uint64_t)l->n];
}

static void zy_随机打乱(zy_列表 *l) {
    for (int64_t i = l->n - 1; i > 0; i--) {
        int64_t j = (int64_t)(zy_随机下() % (uint64_t)(i + 1));
        zy_值 暂 = l->a[i];
        l->a[i] = l->a[j];
        l->a[j] = 暂;
    }
}

/* Windows 上 fopen 认 GBK，不认 UTF-8：中文路径要走宽字符版本 */
static FILE *zy_开文件(const char *路径, const char *模式) {
#ifdef _WIN32
    wchar_t 宽路[1024];
    wchar_t 宽模[8];
    if (MultiByteToWideChar(CP_UTF8, 0, 路径, -1, 宽路, 1024) > 0
        && MultiByteToWideChar(CP_UTF8, 0, 模式, -1, 宽模, 8) > 0)
        return _wfopen(宽路, 宽模);
#endif
    return fopen(路径, 模式);
}

#ifdef _WIN32
/* UTF-8 → 宽字符：四个缓冲轮着用，够应付“原路径 + 新路径”这种成对调用 */
static const wchar_t *zy_宽路(const char *路径) {
    static wchar_t 池[4][1024];
    static int 位 = 0;
    wchar_t *出 = 池[位];
    位 = (位 + 1) & 3;
    if (MultiByteToWideChar(CP_UTF8, 0, 路径 ? 路径 : "", -1, 出, 1024) <= 0)
        出[0] = 0;
    return 出;
}
#endif

static const char *zy_读文件(const char *路径) {
    FILE *f = zy_开文件(路径, "rb");
    if (!f) zy_致命(zy_拼("文件不存在：", 路径));
    fseek(f, 0, SEEK_END);
    long 长 = ftell(f);
    if (长 < 0) 长 = 0;
    fseek(f, 0, SEEK_SET);
    char *b = (char *)malloc((size_t)长 + 1);
    size_t 读到 = fread(b, 1, (size_t)长, f);
    fclose(f);
    b[读到] = 0;
    return b;
}

static zy_列表 *zy_读行列表(const char *路径) {
    return zy_文分割行(zy_读文件(路径));
}

static void zy_写文件(const char *路径, const char *内容) {
    FILE *f = zy_开文件(路径, "wb");
    if (!f) zy_致命(zy_拼("写入失败：", 路径));
    fwrite(内容, 1, strlen(内容), f);
    fclose(f);
}

static void zy_追加文件(const char *路径, const char *内容) {
    FILE *f = zy_开文件(路径, "ab");
    if (!f) zy_致命(zy_拼("追加失败：", 路径));
    fwrite(内容, 1, strlen(内容), f);
    fclose(f);
}

/* ---------------- 跑外部命令 ---------------- */

static zy_字典 *zy_系统执行(const char *命令) {
    char 错路[512];
    const char *基 = getenv("TEMP");
    if (!基) 基 = getenv("TMPDIR");
    if (!基) 基 = "/tmp";
    snprintf(错路, sizeof 错路, "%s/zy_err_%ld.txt", 基, (long)(size_t)&错路);
    char 全[4096];
#ifdef _WIN32
    /* cmd 里路径要用反斜杠，别混着写 */
    for (char *p2 = 错路; *p2; p2++) {
        if (*p2 == '/') *p2 = '\\';
    }
#endif
    snprintf(全, sizeof 全, "(%s) 2> \"%s\"", 命令, 错路);
#ifdef _WIN32
    /* 关键：命令是 UTF-8，但 cmd 走 CreateProcessA 会按 GBK 转一次，
       奇数个汉字（3 字节 × 奇数）就会转不出来、进程直接起不来。
       这里转成宽字符走 _wpopen，彻底绕开代码页。 */
    wchar_t 宽全[4096];
    FILE *f = NULL;
    if (MultiByteToWideChar(CP_UTF8, 0, 全, -1, 宽全, 4096) > 0) {
        f = _wpopen(宽全, L"r");
    }
#else
    FILE *f = popen(全, "r");
#endif
    if (!f) {
        zy_致命("系统.执行：命令起不来");
    }
    size_t 容量 = 4096, 长 = 0;
    char *出 = malloc(容量);
    出[0] = 0;
    int c;
    while ((c = fgetc(f)) != EOF) {
        if (长 + 2 > 容量) {
            容量 *= 2;
            出 = realloc(出, 容量);
        }
        出[长++] = (char)c;
    }
    出[长] = 0;
    int 码 = pclose(f);
#ifdef _WIN32
    /* Windows 的 _pclose 直接给退出码 */
#else
    if (码 != -1 && WIFEXITED(码)) {
        码 = WEXITSTATUS(码);
    }
#endif
    zy_值 键[3], 值[3];
    键[0] = zy_值文("退出码");
    值[0] = zy_值整((int64_t)码);
    键[1] = zy_值文("输出");
    值[1] = zy_值文(出);
    键[2] = zy_值文("错误");
    char *错误 = (char *)zy_读文件(错路);
    if (!错误) {
        错误 = (char *)malloc(1);
        错误[0] = 0;
    }
    值[2] = zy_值文(错误);
    remove(错路);
    /* 出 / 错误 都由 GC 管（zy_值文 只存指针，不能先 free），别手动 free */
    return zy_字典造(3, 键, 值);
}

/* ---------------- 时间：解析 / 加减 / 差值 / 星期 ---------------- */

static double zy_时间解析(const char *文本) {
    if (!文本) zy_致命("时间.解析：给的是空");
    char 缓[128];
    size_t 长 = strlen(文本);
    if (长 >= sizeof 缓) 长 = sizeof 缓 - 1;
    memcpy(缓, 文本, 长);
    缓[长] = 0;
    for (size_t i = 0; i < 长; i++) {
        if (缓[i] == 'T') 缓[i] = ' ';
    }
    int 年 = 0, 月 = 0, 日 = 0, 时 = 0, 分 = 0, 秒 = 0;
    int 读 = sscanf(缓, "%d-%d-%d %d:%d:%d", &年, &月, &日, &时, &分, &秒);
    if (读 < 3) {
        zy_致命(zy_拼("看不懂这个时间：", 文本));
    }
    if (读 == 3) {
        时 = 0; 分 = 0; 秒 = 0;
    }
    if (读 == 4) {
        分 = 0; 秒 = 0;
    }
    if (读 == 5) {
        秒 = 0;
    }
    struct tm t;
    memset(&t, 0, sizeof t);
    t.tm_year = 年 - 1900;
    t.tm_mon = 月 - 1;
    t.tm_mday = 日;
    t.tm_hour = 时;
    t.tm_min = 分;
    t.tm_sec = 秒;
    t.tm_isdst = -1;
    time_t 果 = mktime(&t);
    if (果 == (time_t)-1) zy_致命(zy_拼("这个时间算不出来：", 文本));
    return (double)果;
}

static double zy_时间加减(double 时, double 秒) { return 时 + 秒; }

static double zy_时间差值(double 甲, double 乙) { return 甲 - 乙; }

static const char *zy_时间星期(double 时) {
    time_t t = (time_t)floor(时);
    struct tm *p = localtime(&t);
    static const char *名[7] = {"星期日", "星期一", "星期二", "星期三",
                                "星期四", "星期五", "星期六"};
    if (!p) return "未知";
    return 名[p->tm_wday % 7];
}

/* ---------------- 字节（列表<整数> 当字节缓冲） ---------------- */

static zy_列表 *zy_转字节(const char *文) {
    if (!文) zy_致命("编码.转字节：给的是空");
    size_t 长 = strlen(文);
    zy_列表 *l = zy_列表新();
    for (size_t i = 0; i < 长; i++) {
        zy_列表增(l, zy_值整((int64_t)(unsigned char)文[i]));
    }
    return l;
}

static const char *zy_从字节(zy_列表 *l) {
    if (!l) zy_致命("编码.从字节：要一串字节");
    char *b = (char *)malloc((size_t)l->n + 1);
    for (int64_t i = 0; i < l->n; i++) {
        if (l->a[i].kind != ZY_整数) {
            zy_致命("编码.从字节：字节必须是 0~255 的整数");
        }
        int64_t x = l->a[i].i;
        if (x < 0 || x > 255) zy_致命("编码.从字节：一个字节只能 0~255");
        b[i] = (char)(unsigned char)x;
    }
    b[l->n] = 0;
    return b;
}

static const char *zy_转十六进制(const char *文) {
    static const char *十六 = "0123456789abcdef";
    if (!文) zy_致命("编码.转十六进制：给的是空");
    size_t 长 = strlen(文);
    char *b = (char *)malloc(长 * 2 + 1);
    for (size_t i = 0; i < 长; i++) {
        unsigned char c = (unsigned char)文[i];
        b[i * 2] = 十六[c >> 4];
        b[i * 2 + 1] = 十六[c & 15];
    }
    b[长 * 2] = 0;
    return b;
}

static zy_列表 *zy_读取字节(const char *路径) {
    FILE *f = zy_开文件(路径, "rb");
    if (!f) zy_致命(zy_拼("文件不存在：", 路径));
    fseek(f, 0, SEEK_END);
    long 长 = ftell(f);
    if (长 < 0) 长 = 0;
    fseek(f, 0, SEEK_SET);
    unsigned char *b = (unsigned char *)malloc((size_t)长 + 1);
    size_t 读到 = fread(b, 1, (size_t)长, f);
    fclose(f);
    zy_列表 *l = zy_列表新();
    for (size_t i = 0; i < 读到; i++) zy_列表增(l, zy_值整((int64_t)b[i]));
    free(b);
    return l;
}

static void zy_写入字节(const char *路径, zy_列表 *l) {
    if (!l) zy_致命("文件.写入字节：第二项要一串字节");
    FILE *f = zy_开文件(路径, "wb");
    if (!f) zy_致命(zy_拼("写入失败：", 路径));
    for (int64_t i = 0; i < l->n; i++) {
        if (l->a[i].kind != ZY_整数) {
            fclose(f);
            zy_致命("文件.写入字节：字节必须是 0~255 的整数");
        }
        int64_t x = l->a[i].i;
        if (x < 0 || x > 255) {
            fclose(f);
            zy_致命("文件.写入字节：一个字节只能 0~255");
        }
        fputc((int)(unsigned char)x, f);
    }
    fclose(f);
}

static const char *zy_系统平台(void) {
#ifdef _WIN32
    return "windows";
#elif defined(__APPLE__)
    return "macos";
#else
    return "linux";
#endif
}

static int zy_文件在(const char *路径) {
#ifdef _WIN32
    struct _stat64 状;
    return _wstat64(zy_宽路(路径), &状) == 0;
#else
    struct stat 状;
    return stat(路径, &状) == 0;
#endif
}

static void zy_删文件(const char *路径) {
#ifdef _WIN32
    if (_wremove(zy_宽路(路径)) != 0) zy_致命(zy_拼("删除失败：", 路径));
#else
    if (remove(路径) != 0) zy_致命(zy_拼("删除失败：", 路径));
#endif
}

static void zy_改文件名(const char *原, const char *新) {
#ifdef _WIN32
    if (_wrename(zy_宽路(原), zy_宽路(新)) != 0) zy_致命(zy_拼("重命名失败：", 原));
#else
    if (rename(原, 新) != 0) zy_致命(zy_拼("重命名失败：", 原));
#endif
}

static int zy_比名字(const void *x, const void *y) {
    return strcmp(*(const char *const *)x, *(const char *const *)y);
}

#ifdef _WIN32
static char *zy_宽转文(const wchar_t *宽) {
    int 需 = WideCharToMultiByte(CP_UTF8, 0, 宽, -1, NULL, 0, NULL, NULL);
    if (需 <= 0) return zy_文拷("");
    char *出 = (char *)malloc((size_t)需);
    WideCharToMultiByte(CP_UTF8, 0, 宽, -1, 出, 需, NULL, NULL);
    return 出;
}

static zy_列表 *zy_列目录(const char *路径) {
    zy_列表 *l = zy_列表新();
    wchar_t 模式[1024];
    if (MultiByteToWideChar(CP_UTF8, 0, 路径, -1, 模式, 1024) <= 0)
        zy_致命(zy_拼("列出目录失败：", 路径));
    size_t 长 = wcslen(模式);
    if (长 == 0 || (模式[长 - 1] != L'/' && 模式[长 - 1] != L'\\')) {
        if (长 + 2 < 1024) { 模式[长] = L'\\'; 模式[长 + 1] = 0; }
    }
    wcscat(模式, L"*");
    WIN32_FIND_DATAW 找;
    HANDLE 手 = FindFirstFileW(模式, &找);
    if (手 == INVALID_HANDLE_VALUE) zy_致命(zy_拼("列出目录失败：", 路径));
    char **名们 = NULL;
    int64_t 数 = 0, 容 = 0;
    do {
        if (!wcscmp(找.cFileName, L".") || !wcscmp(找.cFileName, L"..")) continue;
        if (数 == 容) {
            容 = 容 ? 容 * 2 : 8;
            名们 = (char **)realloc(名们, (size_t)容 * sizeof(char *));
        }
        名们[数++] = zy_宽转文(找.cFileName);
    } while (FindNextFileW(手, &找));
    FindClose(手);
    if (数 > 1) qsort(名们, (size_t)数, sizeof(char *), zy_比名字);
    for (int64_t i = 0; i < 数; i++) {
        zy_列表增(l, zy_值文(zy_文拷(名们[i])));   /* zy_值文 不复制，先拷再放 */
        free(名们[i]);
    }
    free(名们);
    return l;
}
#else
static zy_列表 *zy_列目录(const char *路径) {
    DIR *d = opendir(路径);
    if (!d) zy_致命(zy_拼("列出目录失败：", 路径));
    char **名们 = NULL;
    int64_t 数 = 0, 容 = 0;
    struct dirent *项;
    while ((项 = readdir(d)) != NULL) {
        if (!strcmp(项->d_name, ".") || !strcmp(项->d_name, "..")) continue;
        if (数 == 容) {
            容 = 容 ? 容 * 2 : 8;
            名们 = (char **)realloc(名们, (size_t)容 * sizeof(char *));
        }
        名们[数++] = zy_文拷(项->d_name);
    }
    closedir(d);
    if (数 > 1) qsort(名们, (size_t)数, sizeof(char *), zy_比名字);
    zy_列表 *l = zy_列表新();
    for (int64_t i = 0; i < 数; i++) {
        zy_列表增(l, zy_值文(zy_文拷(名们[i])));   /* zy_值文 不复制，先拷再放 */
        free(名们[i]);
    }
    free(名们);
    return l;
}
#endif

#ifdef _WIN32
static void zy_建一层宽(const char *路径) {
    _wmkdir(zy_宽路(路径));
}
#endif

static void zy_建目录(const char *路径) {
    char 副[1024];
    size_t 长 = strlen(路径);
    if (长 == 0) return;
    if (长 >= sizeof 副) zy_致命("目录路径太长");
    memcpy(副, 路径, 长 + 1);
    for (size_t i = 1; i < 长; i++) {
        if (副[i] == '/' || 副[i] == '\\') {
            char 存 = 副[i];
            副[i] = 0;
#ifdef _WIN32
            zy_建一层宽(副);
#else
            ZY_建一层(副);
#endif
            副[i] = 存;
        }
    }
#ifdef _WIN32
    zy_建一层宽(副);
#else
    ZY_建一层(副);
#endif
}

static int zy_是文件(const char *路径) {
#ifdef _WIN32
    struct _stat64 状;
    if (_wstat64(zy_宽路(路径), &状) != 0) return 0;
    return (状.st_mode & _S_IFMT) == _S_IFREG;
#else
    struct stat 状;
    if (stat(路径, &状) != 0) return 0;
    return (状.st_mode & S_IFMT) == S_IFREG;
#endif
}

static int zy_是目录(const char *路径) {
#ifdef _WIN32
    struct _stat64 状;
    if (_wstat64(zy_宽路(路径), &状) != 0) return 0;
    return (状.st_mode & _S_IFMT) == _S_IFDIR;
#else
    struct stat 状;
    if (stat(路径, &状) != 0) return 0;
    return (状.st_mode & S_IFMT) == S_IFDIR;
#endif
}

static const char *zy_当前目录(void) {
    static ZY_线程局部 char 缓冲[1024];
    if (!getcwd(缓冲, sizeof 缓冲)) 缓冲[0] = 0;
    return 缓冲;
}

static const char *zy_环境变量(const char *名, const char *默认) {
    const char *值 = getenv(名);
    return 值 ? 值 : (默认 ? 默认 : "");
}

static void zy_参数存(int argc, char **argv) {
    zy_参数缓存 = zy_列表新();
    for (int i = 1; i < argc; i++) zy_列表增(zy_参数缓存, zy_值文(argv[i]));
}

static zy_列表 *zy_参数(void) {
    if (!zy_参数缓存) zy_参数缓存 = zy_列表新();
    return zy_参数缓存;
}


/* ---------------- 内置函数运行库 ---------------- */

static int zy_空文(char c) {
    return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\v' || c == '\f';
}

static int zy_试整值(zy_值 v, int64_t *出) {
    if (v.kind == ZY_整数) { *出 = v.i; return 1; }
    if (v.kind == ZY_布尔) { *出 = v.i ? 1 : 0; return 1; }
    if (v.kind == ZY_小数) {
        /* double → int64 越界在 C 里是未定义行为，实测硬转给的是 INT64_MIN；
           解释器那边是大整数（1e300 也能算），两边都在「悄悄给错值」。
           这里按幼雅的 64 位口径当场报错，和解释器同一句话。 */
        /* 上界用严格小于 2^63：2^63-1 在 double 里存不下，写成 <= 9223372036854775807.0
           其实就等于 <= 2^63，正好会把「刚好 2^63」这个越界值放进 int64。 */
        if (!(v.d >= -9223372036854775808.0 && v.d < 9223372036854775808.0)) {
            char 消息[192];
            snprintf(消息, sizeof 消息, "整数溢出：超出 64 位整数的范围");
            zy_致命(消息);
        }
        *出 = (int64_t)v.d;
        return 1;
    }
    if (v.kind == ZY_文本) {
        const char *s = v.s ? v.s : "";
        char *尾 = NULL;
        while (*s && zy_空文(*s)) s++;
        if (!*s) return 0;
        errno = 0;
        long long x = strtoll(s, &尾, 10);
        if (尾 == s || errno) return 0;
        while (*尾 && zy_空文(*尾)) 尾++;
        if (*尾) return 0;
        *出 = (int64_t)x;
        return 1;
    }
    return 0;
}

static int zy_试小值(zy_值 v, double *出) {
    if (v.kind == ZY_整数) { *出 = (double)v.i; return 1; }
    if (v.kind == ZY_布尔) { *出 = v.i ? 1.0 : 0.0; return 1; }
    if (v.kind == ZY_小数) { *出 = v.d; return 1; }
    if (v.kind == ZY_文本) {
        const char *s = v.s ? v.s : "";
        char *尾 = NULL;
        while (*s && zy_空文(*s)) s++;
        if (!*s) return 0;
        errno = 0;
        double x = strtod(s, &尾);
        if (尾 == s || errno) return 0;
        while (*尾 && zy_空文(*尾)) 尾++;
        if (*尾) return 0;
        *出 = x;
        return 1;
    }
    return 0;
}

static int64_t zy_整值(zy_值 v) {
    int64_t x;
    if (!zy_试整值(v, &x)) zy_致命("这个值不能转成整数");
    return x;
}

/* 任意值取下标：解析JSON、内嵌语言回传的值都是「任意」，取下标走这里 */
static zy_值 zy_值索引(zy_值 物, zy_值 键) {
    switch (物.kind) {
    case ZY_列表: return zy_列表取(物.l, zy_整值(键));
    case ZY_元组: return zy_元组取(物.u, zy_整值(键));
    case ZY_字典: return zy_字典取(物.m, 键);
    case ZY_文本: return zy_值文(zy_文取(物.s ? 物.s : "", zy_整值(键)));
    default: zy_致命("这种值不能取下标");
    }
    return 物;
}

static double zy_小值(zy_值 v) {
    double x;
    if (!zy_试小值(v, &x)) zy_致命("这个值不能转成小数");
    return x;
}

static const char *zy_文值(zy_值 v) {
    if (v.kind == ZY_文本) return v.s ? v.s : "";
    zy_缓 b = zy_新缓();
    zy_值写(&b, v);
    return zy_缓取(&b);
}

static int zy_布值(zy_值 v) {
    if (v.kind == ZY_布尔) return v.i != 0;
    if (v.kind == ZY_整数) return v.i != 0;
    if (v.kind == ZY_小数) return v.d != 0.0;
    if (v.kind == ZY_文本) {
        const char *s = v.s ? v.s : "";
        char 小[16];
        size_t k = 0;
        while (*s && zy_空文(*s)) s++;
        while (*s && !zy_空文(*s) && k + 1 < sizeof 小) {
            char c = *s++;
            if (c >= 'A' && c <= 'Z') c = (char)(c - 'A' + 'a');
            小[k++] = c;
        }
        小[k] = 0;
        if (!strcmp(小, "真") || !strcmp(小, "是") || !strcmp(小, "true") || !strcmp(小, "1")) return 1;
        if (!strcmp(小, "假") || !strcmp(小, "否") || !strcmp(小, "false") || !strcmp(小, "0") || !*小) return 0;
        zy_致命("这个文本不能转成布尔");
    }
    zy_致命("这个值不能转成布尔");
    return 0;
}

static zy_值 zy_最值(zy_列表 *l, int 大) {
    if (!l || l->n == 0) zy_致命(大 ? "`最大` 需要一个非空列表" : "`最小` 需要一个非空列表");
    zy_值 最 = l->a[0];
    for (int64_t i = 1; i < l->n; i++) {
        int c = zy_值比(l->a[i], 最);
        if (大 ? (c > 0) : (c < 0)) 最 = l->a[i];
    }
    return 最;
}

static zy_值 zy_求和值(zy_列表 *l) {
    if (!l) zy_致命("`求和` 需要一个列表");
    int 有小数 = 0;
    for (int64_t i = 0; i < l->n; i++) {
        if (l->a[i].kind == ZY_小数) 有小数 = 1;
        else if (l->a[i].kind != ZY_整数 && l->a[i].kind != ZY_布尔)
            zy_致命("`求和` 只收数值");
    }
    if (有小数) {
        double s = 0.0;
        for (int64_t i = 0; i < l->n; i++)
            s += (l->a[i].kind == ZY_小数) ? l->a[i].d : (double)l->a[i].i;
        return zy_值小(s);
    }
    {
        int64_t s = 0;
        for (int64_t i = 0; i < l->n; i++) s += l->a[i].i;
        return zy_值整(s);
    }
}

static double zy_平均值(zy_列表 *l) {
    if (!l || l->n == 0) zy_致命("`平均` 需要一个非空列表");
    double s = 0.0;
    for (int64_t i = 0; i < l->n; i++) {
        zy_值 v = l->a[i];
        if (v.kind == ZY_整数 || v.kind == ZY_布尔) s += (double)v.i;
        else if (v.kind == ZY_小数) s += v.d;
        else zy_致命("`平均` 只收数值");
    }
    return s / (double)l->n;
}

static zy_列表 *zy_元组列(zy_元组 *t) {
    zy_列表 *r = zy_列表新();
    if (t) for (int64_t k = 0; k < t->n; k++) zy_列表增(r, t->a[k]);
    return r;
}

/* 显示口径：字符串原样，其它按 值写 的写法 */
static void zy_值显写(zy_缓 *b, zy_值 v) {
    if (v.kind == ZY_文本) { zy_缓写(b, v.s ? v.s : ""); return; }
    zy_值写(b, v);
}

static const char *zy_值显文(zy_值 v) {
    zy_缓 b = zy_新缓();
    zy_值显写(&b, v);
    return zy_缓取(&b);
}

/* 收窄：把「任意」值按运行期类型取出来，不符就报错（和解释器同一句话） */
static const char *zy_值型名(zy_值 v) {
    switch (v.kind) {
    case ZY_整数: return "整数";
    case ZY_小数: return "小数";
    case ZY_布尔: return "布尔";
    case ZY_文本: return "文本";
    case ZY_列表: return "列表";
    case ZY_字典: return "字典";
    case ZY_元组: return "元组";
    case ZY_集合: return "集合";
    case ZY_实例: return "实例";
    default:
        /* ZY_函数 = 10，只在「值即函数」那段定义；这里用数字判，
           免得拼接顺序一变就编不过。函数值以前落到 default 报「空」，
           和解释器的 `类型()` 不一致（原生说空、解释器说函数）。 */
        if (v.kind == 10) return "函数";
        return "空";
    }
}

static void zy_收窄错(zy_值 v, const char *目标) {
    char 消息[160];
    snprintf(消息, sizeof 消息, "%s `%.40s` 不能转成%s", zy_值型名(v),
             zy_值显文(v), 目标);
    zy_致命(消息);
}

/* 小数 → 整数，带 64 位边界检查（越界报错，不硬转） */
static inline int64_t zy_小转整(double d) {
    if (!(d >= -9223372036854775808.0 && d < 9223372036854775808.0))
        zy_致命("整数溢出：超出 64 位整数的范围");
    return (int64_t)d;
}

static int64_t zy_狭整(zy_值 v) {
    int64_t x;
    if (zy_试整值(v, &x)) return x;
    zy_收窄错(v, "整数");
    return 0;
}

static double zy_狭小(zy_值 v) {
    double x;
    if (zy_试小值(v, &x)) return x;
    zy_收窄错(v, "小数");
    return 0.0;
}

static int zy_狭布(zy_值 v) {
    if (v.kind == ZY_布尔 || v.kind == ZY_整数 || v.kind == ZY_小数) return zy_布值(v);
    if (v.kind == ZY_文本) return zy_布值(v);
    zy_收窄错(v, "布尔");
    return 0;
}

/* 任意取负：整数 / 小数，其余报错 */
static zy_值 zy_值负(zy_值 v) {
    if (v.kind == ZY_整数) return zy_值整(zy_整反(zy_整值(v)));
    if (v.kind == ZY_小数) return zy_值小(-zy_小值(v));
    {
        char 消息[96];
        snprintf(消息, sizeof 消息, "「%s」不能取负", zy_值型名(v));
        zy_致命(消息);
    }
    return zy_值整(0);
}

/* 任意参与算术：按运行时种类分派，语义与解释器 `_二元运算` 一致 */
static zy_值 zy_值算(zy_值 a, zy_值 b, const char *算) {
    int 甲数 = (a.kind == ZY_整数 || a.kind == ZY_小数);
    int 乙数 = (b.kind == ZY_整数 || b.kind == ZY_小数);
    int 有小数 = (a.kind == ZY_小数 || b.kind == ZY_小数);
    char 消息[160];
    if (!strcmp(算, "+")) {
        if (甲数 && 乙数) {
            if (有小数) return zy_值小(zy_小值(a) + zy_小值(b));
            return zy_值整(zy_整加(zy_整值(a), zy_整值(b)));
        }
        if (a.kind == ZY_文本 && b.kind == ZY_文本)
            return zy_值文(zy_拼(a.s, b.s));
        if (a.kind == ZY_列表 && b.kind == ZY_列表)
            return zy_值列表(zy_列表连(a.l, b.l));
        if (a.kind == ZY_元组 && b.kind == ZY_元组) {
            int64_t n = a.u->n + b.u->n;
            zy_值 *项 = (zy_值 *)malloc(sizeof(zy_值) * (size_t)(n ? n : 1));
            for (int64_t i = 0; i < a.u->n; i++) 项[i] = a.u->a[i];
            for (int64_t i = 0; i < b.u->n; i++) 项[a.u->n + i] = b.u->a[i];
            return zy_值元组(zy_元组造(n, 项));
        }
        snprintf(消息, sizeof 消息, "「%s」和「%s」不能相加",
                 zy_值型名(a), zy_值型名(b));
        if (a.kind == ZY_文本 || b.kind == ZY_文本)
            zy_致命(zy_拼(消息, "——文本之间只能拼文本：用 文本(数值) 显式转换"));
        zy_致命(消息);
    }
    if (!strcmp(算, "-") || !strcmp(算, "*")) {
        if (甲数 && 乙数) {
            if (!strcmp(算, "-")) {
                if (有小数) return zy_值小(zy_小值(a) - zy_小值(b));
                return zy_值整(zy_整减(zy_整值(a), zy_整值(b)));
            }
            if (有小数) return zy_值小(zy_小值(a) * zy_小值(b));
            return zy_值整(zy_整乘(zy_整值(a), zy_整值(b)));
        }
        if (!strcmp(算, "*") && a.kind == ZY_文本 && b.kind == ZY_整数)
            return zy_值文(zy_文复(a.s, b.i));
        snprintf(消息, sizeof 消息, "「%s」和「%s」不能%s",
                 zy_值型名(a), zy_值型名(b),
                 !strcmp(算, "-") ? "相减" : "相乘");
        zy_致命(消息);
    }
    if (!strcmp(算, "/")) {
        if (!甲数 || !乙数) {
            snprintf(消息, sizeof 消息, "「%s」和「%s」不能相除",
                     zy_值型名(a), zy_值型名(b));
            zy_致命(消息);
        }
        return zy_值小(zy_除(zy_小值(a), zy_小值(b)));
    }
    if (!strcmp(算, "//") || !strcmp(算, "%") || !strcmp(算, "**")) {
        if (!甲数 || !乙数) {
            snprintf(消息, sizeof 消息, "「%s」不支持 `%s`", zy_值型名(a), 算);
            zy_致命(消息);
        }
        if (!strcmp(算, "//"))
            return zy_值整(zy_整除(zy_整值(a), zy_整值(b)));
        if (!strcmp(算, "%"))
            return zy_值整(zy_取模(zy_整值(a), zy_整值(b)));
        return zy_值小(pow(zy_小值(a), zy_小值(b)));
    }
    snprintf(消息, sizeof 消息, "未知运算符 `%s`", 算);
    zy_致命(消息);
    return zy_值整(0);
}

/* 长度(`任意`)：静态类型定不下来时，按运行时种类量长 */
static int64_t zy_量值(zy_值 v) {
    switch (v.kind) {
    case ZY_文本: return v.s ? zy_文长(v.s) : 0;
    case ZY_列表: return v.l ? v.l->n : 0;
    case ZY_字典: return v.m ? v.m->n : 0;
    case ZY_元组: return v.u ? v.u->n : 0;
    default: break;
    }
    {
        char 消息[160];
        snprintf(消息, sizeof 消息, "`长度` 不能用于「%s」", zy_值型名(v));
        zy_致命(消息);
    }
    return 0;
}

static const char *zy_连接文(zy_列表 *l, const char *分隔) {
    if (!l) zy_致命("`连接` 需要一个列表");
    zy_缓 b = zy_新缓();
    for (int64_t i = 0; i < l->n; i++) {
        if (i && 分隔) zy_缓写(&b, 分隔);
        zy_值显写(&b, l->a[i]);
    }
    return zy_缓取(&b);
}

/* 带序号：〔(起点+i, 元素)〕，和解释器的 `带序号` 一致 */
static zy_列表 *zy_带序号(zy_列表 *l, int64_t 起) {
    zy_列表 *出 = zy_列表新();
    if (!l) return 出;
    for (int64_t i = 0; i < l->n; i++) {
        zy_值 两[2];
        两[0] = zy_值整(起 + i);
        两[1] = l->a[i];
        zy_列表增(出, zy_值元组(zy_元组造(2, 两)));
    }
    return 出;
}

/* 整列连接：转成列表再拼，语义和普通列表一致 */
static const char *zy_整列连文(zy_整列 *z, const char *隔) {
    return zy_连接文(zy_整列出值(z), 隔 ? 隔 : "");
}

static int zy_空值(zy_值 v) {
    switch (v.kind) {
    case ZY_空:   return 1;
    case ZY_文本: return !v.s || !*v.s;
    case ZY_列表: return !v.l || v.l->n == 0;
    case ZY_字典: return !v.m || v.m->n == 0;
    case ZY_元组: return !v.u || v.u->n == 0;
    default: return 0;
    }
}

static int zy_同值(zy_值 a, zy_值 b) {
    if (a.kind != b.kind) return 0;
    switch (a.kind) {
    case ZY_整数:
    case ZY_布尔: return a.i == b.i;
    case ZY_小数: return a.d == b.d;
    case ZY_文本: return a.s == b.s || (a.s && b.s && !strcmp(a.s, b.s));
    case ZY_列表: return a.l == b.l;
    case ZY_字典: return a.m == b.m;
    case ZY_元组: return a.u == b.u;
    case ZY_实例: return a.u == b.u;
    default: return 1;
    }
}

static zy_列表 *zy_文拆字(const char *s) {
    zy_列表 *r = zy_列表新();
    const unsigned char *p = (const unsigned char *)s;
    if (!s) return r;
    while (*p) {
        int64_t w = zy_码步(p);
        zy_缓 b = zy_新缓();
        zy_文加段(&b, (const char *)p, w);
        zy_列表增(r, zy_值文(zy_缓取(&b)));
        p += w;
    }
    return r;
}

/* 读一行（去掉行尾换行）；到输入末尾返回空文本 */
static const char *zy_读行(void) {
    static char *缓 = NULL;
    static size_t 容 = 0;
    if (!缓) { 容 = 256; 缓 = (char *)malloc(容); }
    size_t n = 0;
    int c = 0;
    while ((c = getchar()) != EOF && c != '\n') {
        if (n + 2 >= 容) { 容 *= 2; 缓 = (char *)realloc(缓, 容); }
        缓[n++] = (char)c;
    }
    if (n && 缓[n - 1] == '\r') n--;
    缓[n] = 0;
    return 缓;
}

/* 提示语不换行地打出来，再读一行 */
static const char *zy_问行(const char *提示) {
    if (提示 && *提示) { fputs(提示, stdout); fflush(stdout); }
    return zy_读行();
}

static double zy_四舍五入值(double v, int64_t 位) {
    double 因子 = pow(10.0, (double)位);
    double r = floor(fabs(v) * 因子 + 0.5) / 因子;
    return v >= 0 ? r : -r;
}


/* ---------------- 编码：JSON + Base64 ---------------- */

static void zy_码写(zy_缓 *b, unsigned 码) {
    char t[4];
    int n = 0;
    if (码 < 0x80) t[n++] = (char)码;
    else if (码 < 0x800) {
        t[n++] = (char)(0xC0 | (码 >> 6));
        t[n++] = (char)(0x80 | (码 & 0x3F));
    } else if (码 < 0x10000) {
        t[n++] = (char)(0xE0 | (码 >> 12));
        t[n++] = (char)(0x80 | ((码 >> 6) & 0x3F));
        t[n++] = (char)(0x80 | (码 & 0x3F));
    } else {
        t[n++] = (char)(0xF0 | (码 >> 18));
        t[n++] = (char)(0x80 | ((码 >> 12) & 0x3F));
        t[n++] = (char)(0x80 | ((码 >> 6) & 0x3F));
        t[n++] = (char)(0x80 | (码 & 0x3F));
    }
    char u[5];
    memcpy(u, t, (size_t)n);
    u[n] = 0;
    zy_缓写(b, u);
}

static void zy_json缩进(zy_缓 *b, int 层) {
    for (int k = 0; k < 层; k++) zy_缓写(b, "  ");
}

static void zy_json写串(zy_缓 *b, const char *s) {
    zy_缓写(b, "\"");
    for (const unsigned char *p = (const unsigned char *)(s ? s : ""); *p; p++) {
        unsigned char c = *p;
        if (c == '"') zy_缓写(b, "\\\"");
        else if (c == '\\') zy_缓写(b, "\\\\");
        else if (c == '\n') zy_缓写(b, "\\n");
        else if (c == '\r') zy_缓写(b, "\\r");
        else if (c == '\t') zy_缓写(b, "\\t");
        else if (c < 0x20) {
            char t[8];
            snprintf(t, sizeof t, "\\u%04x", (unsigned)c);
            zy_缓写(b, t);
        } else {
            char t[2];
            t[0] = (char)c;
            t[1] = 0;
            zy_缓写(b, t);
        }
    }
    zy_缓写(b, "\"");
}

/* 小数按「最短能还原」的写法输出，和 Python 的 repr 对齐 */
static void zy_json小数(zy_缓 *b, double d) {
    char t[64];
    int 精 = 15;
    for (; 精 <= 17; 精++) {
        snprintf(t, sizeof t, "%.*g", 精, d);
        if (strtod(t, NULL) == d) break;
    }
    zy_缓写(b, t);
}

static void zy_json写(zy_缓 *b, zy_值 v, int 美化, int 层);

static void zy_json写表(zy_缓 *b, int64_t n, zy_值 *项, int 美化, int 层) {
    if (n == 0) { zy_缓写(b, "[]"); return; }
    zy_缓写(b, "[");
    for (int64_t k = 0; k < n; k++) {
        if (k) zy_缓写(b, 美化 ? "," : ", ");
        if (美化) { zy_缓写(b, "\n"); zy_json缩进(b, 层 + 1); }
        zy_json写(b, 项[k], 美化, 层 + 1);
    }
    if (美化) { zy_缓写(b, "\n"); zy_json缩进(b, 层); }
    zy_缓写(b, "]");
}

static void zy_json写(zy_缓 *b, zy_值 v, int 美化, int 层) {
    char 数[64];
    switch (v.kind) {
    case ZY_整数:
        snprintf(数, sizeof 数, "%lld", (long long)v.i);
        zy_缓写(b, 数);
        break;
    case ZY_小数:
        if (v.d != v.d || v.d > 1e308 || v.d < -1e308) zy_缓写(b, "null");
        else zy_json小数(b, v.d);
        break;
    case ZY_布尔:
        zy_缓写(b, v.i ? "true" : "false");
        break;
    case ZY_文本:
        zy_json写串(b, v.s);
        break;
    case ZY_列表:
        zy_json写表(b, v.l ? v.l->n : 0, v.l ? v.l->a : NULL, 美化, 层);
        break;
    case ZY_元组:
        zy_json写表(b, v.u ? v.u->n : 0, v.u ? v.u->a : NULL, 美化, 层);
        break;
    case ZY_字典: {
        int64_t n = v.m ? v.m->n : 0;
        if (n == 0) { zy_缓写(b, "{}"); break; }
        zy_缓写(b, "{");
        int 首个 = 1;
        for (int64_t k = 0; k < (v.m ? v.m->槽 : 0); k++) {
            if (v.m->项[k].删) continue;
            if (!首个) zy_缓写(b, 美化 ? "," : ", ");
            首个 = 0;
            if (美化) { zy_缓写(b, "\n"); zy_json缩进(b, 层 + 1); }
            zy_值 键 = v.m->项[k].k;
            if (键.kind == ZY_文本) zy_json写串(b, 键.s);
            else zy_json写串(b, zy_文值(键));
            zy_缓写(b, ": ");
            zy_json写(b, v.m->项[k].v, 美化, 层 + 1);
        }
        if (美化) { zy_缓写(b, "\n"); zy_json缩进(b, 层); }
        zy_缓写(b, "}");
        break;
    }
    default:
        zy_缓写(b, "null");
        break;
    }
}

/* ---- 解析 ---- */

typedef struct { const char *p; int 坏; } zy_json读;

static void zy_json跳空(zy_json读 *r) {
    while (*r->p == ' ' || *r->p == '\t' || *r->p == '\n' || *r->p == '\r') r->p++;
}

static zy_值 zy_json解析值(zy_json读 *r);

static const char *zy_json读串(zy_json读 *r) {
    zy_缓 b = zy_新缓();
    if (*r->p != '"') { r->坏 = 1; zy_缓写(&b, ""); return zy_缓取(&b); }
    r->p++;
    while (*r->p && *r->p != '"') {
        char c = *r->p++;
        if (c != '\\') {
            char t[2];
            t[0] = c;
            t[1] = 0;
            zy_缓写(&b, t);
            continue;
        }
        char e = *r->p++;
        switch (e) {
        case 'n': zy_缓写(&b, "\n"); break;
        case 't': zy_缓写(&b, "\t"); break;
        case 'r': zy_缓写(&b, "\r"); break;
        case 'b': zy_缓写(&b, "\b"); break;
        case 'f': zy_缓写(&b, "\f"); break;
        case '/': zy_缓写(&b, "/"); break;
        case '\\': zy_缓写(&b, "\\"); break;
        case '"': zy_缓写(&b, "\""); break;
        case 'u': {
            unsigned 码 = 0;
            for (int k = 0; k < 4 && *r->p; k++) {
                char h = *r->p++;
                unsigned 值 = (unsigned)(h >= '0' && h <= '9' ? h - '0'
                    : (h >= 'a' && h <= 'f' ? h - 'a' + 10
                    : (h >= 'A' && h <= 'F' ? h - 'A' + 10 : 0)));
                码 = 码 * 16 + 值;
            }
            if (码 >= 0xD800 && 码 <= 0xDBFF && r->p[0] == '\\' && r->p[1] == 'u') {
                const char *存 = r->p;
                r->p += 2;
                unsigned 低 = 0;
                int 好 = 1;
                for (int k = 0; k < 4 && *r->p; k++) {
                    char h = *r->p++;
                    if (!((h >= '0' && h <= '9') || (h >= 'a' && h <= 'f') || (h >= 'A' && h <= 'F'))) {
                        好 = 0;
                        break;
                    }
                    低 = 低 * 16 + (unsigned)(h >= '0' && h <= '9' ? h - '0'
                        : (h >= 'a' && h <= 'f' ? h - 'a' + 10 : h - 'A' + 10));
                }
                if (好 && 低 >= 0xDC00 && 低 <= 0xDFFF)
                    码 = 0x10000 + ((码 - 0xD800) << 10) + (低 - 0xDC00);
                else r->p = 存;
            }
            zy_码写(&b, 码);
            break;
        }
        default:
            zy_缓写(&b, "?");
            break;
        }
    }
    if (*r->p == '"') r->p++; else r->坏 = 1;
    return zy_缓取(&b);
}

static zy_值 zy_json解析值(zy_json读 *r) {
    zy_json跳空(r);
    char c = *r->p;
    if (c == '{') {
        zy_字典 *d = zy_字典造(0, NULL, NULL);
        r->p++;
        zy_json跳空(r);
        if (*r->p == '}') { r->p++; return zy_值字典(d); }
        while (*r->p && !r->坏) {
            zy_json跳空(r);
            const char *键 = zy_json读串(r);
            zy_json跳空(r);
            if (*r->p != ':') { r->坏 = 1; break; }
            r->p++;
            zy_值 v = zy_json解析值(r);
            zy_字典增(d, zy_值文(键), v);
            zy_json跳空(r);
            if (*r->p == ',') { r->p++; continue; }
            if (*r->p == '}') { r->p++; break; }
            r->坏 = 1;
            break;
        }
        return zy_值字典(d);
    }
    if (c == '[') {
        zy_列表 *l = zy_列表新();
        r->p++;
        zy_json跳空(r);
        if (*r->p == ']') { r->p++; return zy_值列表(l); }
        while (*r->p && !r->坏) {
            zy_列表增(l, zy_json解析值(r));
            zy_json跳空(r);
            if (*r->p == ',') { r->p++; continue; }
            if (*r->p == ']') { r->p++; break; }
            r->坏 = 1;
            break;
        }
        return zy_值列表(l);
    }
    if (c == '"') return zy_值文(zy_json读串(r));
    if (!strncmp(r->p, "true", 4)) { r->p += 4; return zy_值布(1); }
    if (!strncmp(r->p, "false", 5)) { r->p += 5; return zy_值布(0); }
    if (!strncmp(r->p, "null", 4)) { r->p += 4; zy_值 x; memset(&x, 0, sizeof x); return x; }
    if (c == '-' || (c >= '0' && c <= '9')) {
        const char *起 = r->p;
        int 有小数 = 0;
        if (*r->p == '-') r->p++;
        while (*r->p >= '0' && *r->p <= '9') r->p++;
        if (*r->p == '.') {
            有小数 = 1;
            r->p++;
            while (*r->p >= '0' && *r->p <= '9') r->p++;
        }
        if (*r->p == 'e' || *r->p == 'E') {
            有小数 = 1;
            r->p++;
            if (*r->p == '+' || *r->p == '-') r->p++;
            while (*r->p >= '0' && *r->p <= '9') r->p++;
        }
        char 存[64];
        size_t 宽 = (size_t)(r->p - 起);
        if (宽 >= sizeof 存) 宽 = sizeof 存 - 1;
        memcpy(存, 起, 宽);
        存[宽] = 0;
        if (有小数) return zy_值小(strtod(存, NULL));
        return zy_值整((int64_t)strtoll(存, NULL, 10));
    }
    r->坏 = 1;
    zy_值 x;
    memset(&x, 0, sizeof x);
    return x;
}

/* ---------------- 试转：整段都是数字才算成功，否则给「空」 ---------------- */

static zy_值 zy_试整(const char *s) {
    zy_值 空值;
    memset(&空值, 0, sizeof 空值);
    if (!s) return 空值;
    const char *p = s;
    while (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r') p++;
    if (*p == 0) return 空值;
    char *止 = NULL;
    errno = 0;
    long long x = strtoll(p, &止, 10);
    if (止 == p || errno == ERANGE) return 空值;
    while (*止 == ' ' || *止 == '\t' || *止 == '\n' || *止 == '\r') 止++;
    if (*止 != 0) return 空值;
    return zy_值整((int64_t)x);
}

static zy_值 zy_试小(const char *s) {
    zy_值 空值;
    memset(&空值, 0, sizeof 空值);
    if (!s) return 空值;
    const char *p = s;
    while (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r') p++;
    if (*p == 0) return 空值;
    char *止 = NULL;
    errno = 0;
    double x = strtod(p, &止);
    if (止 == p) return 空值;
    while (*止 == ' ' || *止 == '\t' || *止 == '\n' || *止 == '\r') 止++;
    if (*止 != 0) return 空值;
    return zy_值小(x);
}

/* 整数("42") / 小数("3.5")：整段都是数字才算成功，否则跟解释器一样说中文错误 */
static int64_t zy_文整数(const char *文本) {
    zy_值 v = zy_试整(文本);
    if (v.kind != ZY_整数) {
        char 消[192];
        snprintf(消, sizeof 消, "文本 `%.120s` 不能转成整数", 文本 ? 文本 : "");
        zy_致命(消);
    }
    return v.i;
}

static double zy_文小数(const char *文本) {
    zy_值 v = zy_试小(文本);
    if (v.kind != ZY_小数) {
        char 消[192];
        snprintf(消, sizeof 消, "文本 `%.120s` 不能转成小数", 文本 ? 文本 : "");
        zy_致命(消);
    }
    return v.d;
}

static zy_值 zy_json解析(const char *文本) {
    zy_json读 r;
    r.p = 文本 ? 文本 : "";
    r.坏 = 0;
    zy_值 v = zy_json解析值(&r);
    if (r.坏) zy_致命("JSON 格式有误");
    return v;
}

static zy_值 zy_json要(zy_值 v, int64_t 种, const char *要什么) {
    if (v.kind != 种) zy_致命(zy_拼("JSON 里这一层不是", 要什么));
    return v;
}

static const char *zy_转JSON(zy_值 v, int 美化) {
    zy_缓 b = zy_新缓();
    zy_json写(&b, v, 美化, 0);
    return zy_缓取(&b);
}

static zy_字典 *zy_解析为字典(const char *文本) {
    return zy_json要(zy_json解析(文本), ZY_字典, "字典").m;
}

static zy_列表 *zy_解析为列表(const char *文本) {
    return zy_json要(zy_json解析(文本), ZY_列表, "列表").l;
}

static const char *zy_解析为文本(const char *文本) {
    return zy_json要(zy_json解析(文本), ZY_文本, "文本").s;
}

static int64_t zy_解析为整数(const char *文本) {
    zy_值 v = zy_json解析(文本);
    int64_t x;
    if (!zy_试整值(v, &x)) zy_致命("JSON 里这一层不是整数");
    return x;
}

static double zy_解析为小数(const char *文本) {
    zy_值 v = zy_json解析(文本);
    double x;
    if (!zy_试小值(v, &x)) zy_致命("JSON 里这一层不是小数");
    return x;
}

static int zy_解析为布尔(const char *文本) {
    zy_值 v = zy_json解析(文本);
    if (v.kind != ZY_布尔) zy_致命("JSON 里这一层不是布尔");
    return v.i != 0;
}

/* ---- Base64 ---- */

static const char zy_b64表[] =
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

static const char *zy_base64编码(const char *s) {
    zy_缓 b = zy_新缓();
    const unsigned char *p = (const unsigned char *)(s ? s : "");
    size_t n = strlen((const char *)p);
    size_t i = 0;
    char t[4];
    while (i + 2 < n) {
        unsigned v = ((unsigned)p[i] << 16) | ((unsigned)p[i + 1] << 8) | p[i + 2];
        t[0] = zy_b64表[(v >> 18) & 63];
        t[1] = zy_b64表[(v >> 12) & 63];
        t[2] = zy_b64表[(v >> 6) & 63];
        t[3] = zy_b64表[v & 63];
        {
            char u[5];
            memcpy(u, t, 4);
            u[4] = 0;
            zy_缓写(&b, u);
        }
        i += 3;
    }
    if (n - i == 1) {
        unsigned v = (unsigned)p[i] << 16;
        char u[5];
        u[0] = zy_b64表[(v >> 18) & 63];
        u[1] = zy_b64表[(v >> 12) & 63];
        u[2] = '=';
        u[3] = '=';
        u[4] = 0;
        zy_缓写(&b, u);
    } else if (n - i == 2) {
        unsigned v = ((unsigned)p[i] << 16) | ((unsigned)p[i + 1] << 8);
        char u[5];
        u[0] = zy_b64表[(v >> 18) & 63];
        u[1] = zy_b64表[(v >> 12) & 63];
        u[2] = zy_b64表[(v >> 6) & 63];
        u[3] = '=';
        u[4] = 0;
        zy_缓写(&b, u);
    }
    return zy_缓取(&b);
}

static int zy_b64值(char c) {
    if (c >= 'A' && c <= 'Z') return c - 'A';
    if (c >= 'a' && c <= 'z') return c - 'a' + 26;
    if (c >= '0' && c <= '9') return c - '0' + 52;
    if (c == '+') return 62;
    if (c == '/') return 63;
    return -1;
}

static const char *zy_base64解码(const char *s) {
    zy_缓 b = zy_新缓();
    zy_缓写(&b, "");
    int 缓[4];
    int 有 = 0;
    for (const char *p = s ? s : ""; *p; p++) {
        if (*p == '=' ) break;
        int v = zy_b64值(*p);
        if (v < 0) continue;
        缓[有++] = v;
        if (有 == 4) {
            unsigned w = ((unsigned)缓[0] << 18) | ((unsigned)缓[1] << 12)
                       | ((unsigned)缓[2] << 6) | (unsigned)缓[3];
            char t[4];
            t[0] = (char)((w >> 16) & 0xFF);
            t[1] = (char)((w >> 8) & 0xFF);
            t[2] = (char)(w & 0xFF);
            t[3] = 0;
            zy_缓写(&b, t);
            有 = 0;
        }
    }
    if (有 == 2) {
        unsigned w = ((unsigned)缓[0] << 18) | ((unsigned)缓[1] << 12);
        char t[3];
        t[0] = (char)((w >> 16) & 0xFF);
        t[1] = 0;
        zy_缓写(&b, t);
    } else if (有 == 3) {
        unsigned w = ((unsigned)缓[0] << 18) | ((unsigned)缓[1] << 12) | ((unsigned)缓[2] << 6);
        char t[3];
        t[0] = (char)((w >> 16) & 0xFF);
        t[1] = (char)((w >> 8) & 0xFF);
        t[2] = 0;
        zy_缓写(&b, t);
    }
    return zy_缓取(&b);
}


/* ---------------- 正则：自研引擎（回溯 VM：分组 / 交替 / {n,m}） ----------------
   写法与 Python 口径一致：`|` 优先级最低、`(...)` 分组、`{n}` `{n,}` `{n,m}` 量词，
   量词后可加 `?` 表示懒惰；`^` 只在模式开头当行首，`$` 只在模式结尾当行尾。
   坑仍照旧：字符类内不认 `\D \W \S`，中文文本按码点走。 */

typedef struct {
    int 类;        /* 0 字面量  1 点  2 字符类  3 行首  4 行尾 */
    unsigned 字;
    int 预;        /* 0 无  1 \d  2 \w  3 \s  4 \D  5 \W  6 \S */
    int 反;
    unsigned char 集[16];
} 字项;

typedef struct zy_正则点 {
    int 种;                    /* 0 空  1 单  2 连接  3 分支  4 重复  5 行首  6 行尾 */
    字项 项;
    struct zy_正则点 **列;
    int 数, 容;
    struct zy_正则点 *体;
    int64_t 最少, 最多;
    int 懒;
} zy_正则点;

typedef struct {
    int 种;        /* 0 单字符  1 分支  2 成功  3 行首  4 行尾  5 失败 */
    字项 项;
    int 下, 支0, 支1;
} zy_指令;

typedef struct {
    int64_t n, cap;
    zy_指令 *程;
    int 入;
    int 坏;
} zy_模式;

typedef struct {
    int64_t n;
    unsigned *码;
} zy_码列;

static unsigned zy_取码(const unsigned char **q) {
    const unsigned char *p = *q;
    unsigned c;
    int64_t w = zy_码步(p);
    if (w == 1) c = p[0];
    else if (w == 2) c = (unsigned)(((p[0] & 0x1F) << 6) | (p[1] & 0x3F));
    else if (w == 3) c = (unsigned)(((p[0] & 0x0F) << 12) | ((p[1] & 0x3F) << 6) | (p[2] & 0x3F));
    else c = (unsigned)(((p[0] & 0x07) << 18) | ((p[1] & 0x3F) << 12)
                        | ((p[2] & 0x3F) << 6) | (p[3] & 0x3F));
    *q = p + w;
    return c;
}

static zy_码列 zy_拆码列(const char *s) {
    zy_码列 t;
    t.n = 0;
    t.码 = NULL;
    if (!s) return t;
    int64_t 上 = zy_码长(s);
    t.码 = (unsigned *)malloc((size_t)(上 ? 上 : 1) * sizeof(unsigned));
    const unsigned char *q = (const unsigned char *)s;
    while (*q) t.码[t.n++] = zy_取码(&q);
    return t;
}

static const char *zy_码列文(const unsigned *t, int64_t 起, int64_t 止) {
    zy_缓 b = zy_新缓();
    for (int64_t k = 起; k < 止; k++) zy_码写(&b, t[k]);
    return zy_缓取(&b);
}

static void zy_集加(unsigned char *集, unsigned 起, unsigned 止) {
    for (unsigned c = 起; c <= 止 && c < 128; c++) 集[c >> 3] |= (unsigned char)(1u << (c & 7));
}

/* ---- 语法树 ---- */

typedef struct {
    const unsigned char *q;
    int 坏;
} zy_词法;

static zy_正则点 *zy_点新(zy_词法 *w, int 种) {
    zy_正则点 *n = (zy_正则点 *)malloc(sizeof(zy_正则点));
    memset(n, 0, sizeof *n);
    n->种 = 种;
    return n;
}

static void zy_点挂(zy_词法 *w, zy_正则点 *父, zy_正则点 *子) {
    if (父->数 == 父->容) {
        int 新容 = 父->容 ? 父->容 * 2 : 4;
        父->列 = (zy_正则点 **)realloc(父->列, (size_t)新容 * sizeof(zy_正则点 *));
        父->容 = 新容;
    }
    父->列[父->数++] = 子;
    (void)w;
}

static void zy_点放(zy_正则点 *n) {
    if (!n) return;
    for (int k = 0; k < n->数; k++) zy_点放(n->列[k]);
    free(n->列);
    zy_点放(n->体);
    free(n);
}

static zy_正则点 *zy_解交替(zy_词法 *w);

static zy_正则点 *zy_解原子(zy_词法 *w) {
    const unsigned char *q = w->q;
    if (!*q) return NULL;
    if (*q == '(') {
        w->q++;
        zy_正则点 *内 = zy_解交替(w);
        if (*w->q != ')') { w->坏 = 1; return 内; }
        w->q++;
        return 内;
    }
    zy_正则点 *n = zy_点新(w, 1);
    字项 *e = &n->项;
    if (*q == '^') {
        w->q = q + 1;
        n->种 = 5;
        return n;
    }
    if (*q == '$') {
        w->q = q + 1;
        n->种 = 6;
        return n;
    }
    if (*q == '.') {
        e->类 = 1;
        w->q = q + 1;
        return n;
    }
    if (*q == '[') {
        w->q = q + 1;
        e->类 = 2;
        if (*w->q == '^') { e->反 = 1; w->q++; }
        while (*w->q && *w->q != ']') {
            if (*w->q == '\\') {
                w->q++;
                char c = (char)*w->q;
                if (c == 'd') { zy_集加(e->集, '0', '9'); w->q++; }
                else if (c == 'w') {
                    zy_集加(e->集, '0', '9');
                    zy_集加(e->集, 'A', 'Z');
                    zy_集加(e->集, 'a', 'z');
                    zy_集加(e->集, '_', '_');
                    w->q++;
                } else if (c == 's') {
                    e->集[' ' >> 3] |= (unsigned char)(1u << (' ' & 7));
                    e->集['\t' >> 3] |= (unsigned char)(1u << ('\t' & 7));
                    e->集['\n' >> 3] |= (unsigned char)(1u << ('\n' & 7));
                    e->集['\r' >> 3] |= (unsigned char)(1u << ('\r' & 7));
                    w->q++;
                } else {
                    const unsigned char *p2 = w->q;
                    unsigned u = zy_取码(&p2);
                    if (u < 128) e->集[u >> 3] |= (unsigned char)(1u << (u & 7));
                    else w->坏 = 1;
                    w->q = p2;
                }
                continue;
            }
            unsigned 起 = zy_取码(&w->q);
            if (*w->q == '-' && w->q[1] != ']' && w->q[1] != 0) {
                w->q++;
                unsigned 止 = zy_取码(&w->q);
                if (起 >= 128 || 止 >= 128) w->坏 = 1;
                else zy_集加(e->集, 起, 止);
            } else if (起 < 128) {
                e->集[起 >> 3] |= (unsigned char)(1u << (起 & 7));
            } else {
                w->坏 = 1;
            }
        }
        if (*w->q == ']') w->q++;
        else w->坏 = 1;
        return n;
    }
    if (*q == '\\') {
        w->q = q + 1;
        char c = (char)*w->q;
        if (c == 'd') { e->类 = 2; e->预 = 1; w->q++; }
        else if (c == 'w') { e->类 = 2; e->预 = 2; w->q++; }
        else if (c == 's') { e->类 = 2; e->预 = 3; w->q++; }
        else if (c == 'D') { e->类 = 2; e->预 = 4; w->q++; }
        else if (c == 'W') { e->类 = 2; e->预 = 5; w->q++; }
        else if (c == 'S') { e->类 = 2; e->预 = 6; w->q++; }
        else if (c == 'n') { e->类 = 0; e->字 = '\n'; w->q++; }
        else if (c == 't') { e->类 = 0; e->字 = '\t'; w->q++; }
        else if (c == 0) { w->坏 = 1; }
        else { e->类 = 0; e->字 = (unsigned char)c; w->q++; }
        return n;
    }
    e->类 = 0;
    e->字 = zy_取码(&w->q);
    return n;
}

static zy_正则点 *zy_解重复(zy_词法 *w) {
    zy_正则点 *a = zy_解原子(w);
    if (!a) return a;
    int64_t 少 = -1, 多 = -1;
    if (*w->q == '*') { 少 = 0; 多 = -1; w->q++; }
    else if (*w->q == '+') { 少 = 1; 多 = -1; w->q++; }
    else if (*w->q == '?') { 少 = 0; 多 = 1; w->q++; }
    else if (*w->q == '{' && w->q[1] >= '0' && w->q[1] <= '9') {
        const unsigned char *p = w->q + 1;
        int64_t lo = 0, hi = 0;
        while (*p >= '0' && *p <= '9') { lo = lo * 10 + (*p - '0'); p++; }
        hi = lo;
        if (*p == ',') {
            p++;
            if (*p >= '0' && *p <= '9') {
                hi = 0;
                while (*p >= '0' && *p <= '9') { hi = hi * 10 + (*p - '0'); p++; }
            } else {
                hi = -1;
            }
        }
        if (*p == '}') { 少 = lo; 多 = hi; w->q = p + 1; }
    }
    if (少 < 0) return a;
    int 懒 = 0;
    if (*w->q == '?') { 懒 = 1; w->q++; }
    if (少 > 999 || 多 > 999) w->坏 = 1;
    if (多 >= 0 && 多 < 少) w->坏 = 1;
    zy_正则点 *n = zy_点新(w, 4);
    n->体 = a;
    n->最少 = 少;
    n->最多 = 多;
    n->懒 = 懒;
    return n;
}

static zy_正则点 *zy_解连接(zy_词法 *w) {
    zy_正则点 *n = zy_点新(w, 2);
    while (*w->q && *w->q != ')' && *w->q != '|') {
        zy_正则点 *a = zy_解重复(w);
        if (!a) break;
        zy_点挂(w, n, a);
    }
    return n;
}

static zy_正则点 *zy_解交替(zy_词法 *w) {
    zy_正则点 *首 = zy_解连接(w);
    if (*w->q != '|') return 首;
    zy_正则点 *n = zy_点新(w, 3);
    zy_点挂(w, n, 首);
    while (*w->q == '|') {
        w->q++;
        zy_点挂(w, n, zy_解连接(w));
    }
    return n;
}

/* ---- 编译成指令 ---- */

static int zy_发(zy_模式 *r, int 种) {
    if (r->n == r->cap) {
        int64_t c = r->cap ? r->cap * 2 : 32;
        r->程 = (zy_指令 *)realloc(r->程, (size_t)c * sizeof(zy_指令));
        r->cap = c;
    }
    memset(&r->程[r->n], 0, sizeof(zy_指令));
    r->程[r->n].种 = 种;
    return (int)r->n++;
}

static int zy_编点(zy_模式 *r, zy_正则点 *n, int 续) {
    switch (n->种) {
    case 0:
        return 续;
    case 1: {
        int p = zy_发(r, 0);
        r->程[p].项 = n->项;
        r->程[p].下 = 续;
        return p;
    }
    case 5:
    case 6: {
        int p = zy_发(r, n->种 == 5 ? 3 : 4);
        r->程[p].下 = 续;
        return p;
    }
    case 2: {
        int 入 = 续;
        for (int k = n->数 - 1; k >= 0; k--) 入 = zy_编点(r, n->列[k], 入);
        return 入;
    }
    case 3: {
        /* 交替：一条链接一条链，最后落到「失败」指令，绝不能落到「成功」 */
        int 有 = 0;
        int 入 = 0;
        for (int k = n->数 - 1; k >= 0; k--) {
            if (n->列[k]->种 == 0) continue;
            int a = zy_编点(r, n->列[k], 续);
            if (!有) 入 = zy_发(r, 5);      /* 5 = 失败 */
            int p = zy_发(r, 1);
            r->程[p].支0 = a;
            r->程[p].支1 = 入;
            入 = p;
            有 = 1;
        }
        return 有 ? 入 : 续;
    }
    default: {
        int64_t 少 = n->最少, 多 = n->最多;
        int 入 = 续;
        if (n->体->种 == 0) return 续;
        if (多 < 0) {
            int p = zy_发(r, 1);
            int 体 = zy_编点(r, n->体, p);
            r->程[p].支0 = n->懒 ? 续 : 体;
            r->程[p].支1 = n->懒 ? 体 : 续;
            入 = p;
        } else if (多 > 少) {
            for (int64_t k = 0; k < 多 - 少; k++) {
                int 体 = zy_编点(r, n->体, 入);
                int p = zy_发(r, 1);
                r->程[p].支0 = n->懒 ? 入 : 体;
                r->程[p].支1 = n->懒 ? 体 : 入;
                入 = p;
            }
        }
        for (int64_t k = 0; k < 少; k++) 入 = zy_编点(r, n->体, 入);
        return 入;
    }
    }
}

static zy_模式 zy_编译正则(const char *模式) {
    zy_模式 r;
    memset(&r, 0, sizeof r);
    zy_词法 w;
    w.q = (const unsigned char *)(模式 ? 模式 : "");
    w.坏 = 0;
    zy_正则点 *根 = zy_解交替(&w);
    if (*w.q) w.坏 = 1;               /* 多出来的右括号 */
    if (w.坏) { r.坏 = 1; zy_点放(根); return r; }
    int 成 = zy_发(&r, 2);
    r.入 = zy_编点(&r, 根, 成);
    zy_点放(根);
    return r;
}

static int zy_正则吃(字项 *e, unsigned ch) {
    if (e->类 == 1) return ch != '\n';
    if (e->类 == 0) return ch == e->字;
    if (e->类 != 2) return 0;
    int 中;
    if (e->预 == 1) 中 = (ch >= '0' && ch <= '9');
    else if (e->预 == 2) 中 = (ch == '_' || (ch >= '0' && ch <= '9')
        || (ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z') || ch > 127);
    else if (e->预 == 3) 中 = (ch == ' ' || ch == '\t' || ch == '\n'
        || ch == '\r' || ch == '\f' || ch == '\v');
    else if (e->预 >= 4) {
        if (e->预 == 4) 中 = (ch >= '0' && ch <= '9');
        else if (e->预 == 5) 中 = (ch == '_' || (ch >= '0' && ch <= '9')
            || (ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z') || ch > 127);
        else 中 = (ch == ' ' || ch == '\t' || ch == '\n' || ch == '\r' || ch == '\f' || ch == '\v');
        return !中;
    } else 中 = (ch < 128) && (e->集[ch >> 3] & (1u << (ch & 7))) != 0;
    if (e->反) 中 = !中;
    return 中;
}

/* ---- 回溯 VM（带记忆表：同一个 指令×位置 失败过就不再试） ---- */

typedef struct {
    zy_模式 *r;
    const unsigned *t;
    int64_t 长;
    signed char *记;
    int64_t 步;
} zy_机;

static int64_t zy_迈(zy_机 *m, int pc, int64_t 位) {
    if (++m->步 > 8000000) return -1;
    zy_指令 *x = &m->r->程[pc];
    int64_t 格 = 位 * m->r->n + pc;
    if (m->记) {
        if (m->记[格]) return -1;
    }
    switch (x->种) {
    case 2:
        return 位;
    case 3:
        if (位 != 0) break;
        return zy_迈(m, x->下, 位);
    case 4:
        if (位 != m->长) break;
        return zy_迈(m, x->下, 位);
    case 5:
        break;
    case 0:
        if (位 < m->长 && zy_正则吃(&x->项, m->t[位])) return zy_迈(m, x->下, 位 + 1);
        break;
    default: {
        int64_t 果 = zy_迈(m, x->支0, 位);
        if (果 >= 0) return 果;
        return zy_迈(m, x->支1, 位);
    }
    }
    if (m->记) m->记[格] = 1;
    return -1;
}

static int64_t zy_正则试(zy_模式 *r, const unsigned *t, int64_t n, int64_t 起) {
    zy_机 m;
    m.r = r;
    m.t = t;
    m.长 = n;
    m.步 = 0;
    m.记 = NULL;
    int64_t 格数 = r->n * (n + 1);
    if (格数 > 0 && 格数 <= 4 * 1024 * 1024)
        m.记 = (signed char *)calloc((size_t)格数, 1);
    int64_t 止 = zy_迈(&m, r->入, 起);
    if (m.记) free(m.记);
    return 止;
}

static int zy_正则搜(zy_模式 *r, const unsigned *t, int64_t n, int64_t 起,
                    int64_t *出起, int64_t *出止) {
    int 定头 = (r->n > 0 && r->程[r->入].种 == 3);
    if (定头 && 起 > 0) return 0;
    int64_t s = 定头 ? 0 : 起;
    for (; s <= n; s++) {
        int64_t 止 = zy_正则试(r, t, n, s);
        if (止 >= 0) {
            *出起 = s;
            *出止 = 止;
            return 1;
        }
        if (定头) break;
    }
    return 0;
}

static void zy_正则要支持(zy_模式 *r) {
    if (r->坏) zy_致命("这个正则模式写坏了：括号不配对，或者 `{n,m}` 的下界比上界大");
}

static const char *zy_正则查(const char *模式, const char *文本) {
    zy_模式 r = zy_编译正则(模式);
    zy_正则要支持(&r);
    zy_码列 t = zy_拆码列(文本);
    int64_t 起 = 0, 止 = 0;
    if (!zy_正则搜(&r, t.码, t.n, 0, &起, &止)) return "";
    return zy_码列文(t.码, 起, 止);
}

static zy_列表 *zy_正则全(const char *模式, const char *文本) {
    zy_模式 r = zy_编译正则(模式);
    zy_正则要支持(&r);
    zy_码列 t = zy_拆码列(文本);
    zy_列表 *出 = zy_列表新();
    int64_t 位 = 0;
    while (位 <= t.n) {
        int64_t 起 = 0, 止 = 0;
        if (!zy_正则搜(&r, t.码, t.n, 位, &起, &止)) break;
        zy_列表增(出, zy_值文(zy_码列文(t.码, 起, 止)));
        位 = (止 > 起) ? 止 : 起 + 1;
    }
    return 出;
}

static const char *zy_正则替(const char *模式, const char *换, const char *文本) {
    zy_模式 r = zy_编译正则(模式);
    zy_正则要支持(&r);
    zy_码列 t = zy_拆码列(文本);
    zy_缓 b = zy_新缓();
    zy_缓写(&b, "");
    int64_t 位 = 0;
    while (位 <= t.n) {
        int64_t 起 = 0, 止 = 0;
        if (!zy_正则搜(&r, t.码, t.n, 位, &起, &止)) break;
        zy_缓写(&b, zy_码列文(t.码, 位, 起));
        if (换) zy_缓写(&b, 换);
        位 = (止 > 起) ? 止 : 起 + 1;
    }
    zy_缓写(&b, zy_码列文(t.码, 位, t.n));
    return zy_缓取(&b);
}

static zy_列表 *zy_正则分(const char *模式, const char *文本) {
    zy_模式 r = zy_编译正则(模式);
    zy_正则要支持(&r);
    zy_码列 t = zy_拆码列(文本);
    zy_列表 *出 = zy_列表新();
    int64_t 位 = 0;
    while (位 <= t.n) {
        int64_t 起 = 0, 止 = 0;
        if (!zy_正则搜(&r, t.码, t.n, 位, &起, &止)) break;
        if (止 == 起) {
            位 = 起 + 1;
            continue;
        }
        zy_列表增(出, zy_值文(zy_码列文(t.码, 位, 起)));
        位 = 止;
    }
    zy_列表增(出, zy_值文(zy_码列文(t.码, 位, t.n)));
    return 出;
}

static int zy_正则契(const char *模式, const char *文本) {
    zy_模式 r = zy_编译正则(模式);
    zy_正则要支持(&r);
    zy_码列 t = zy_拆码列(文本);
    int 定头 = (r.n > 0 && r.程[r.入].种 == 3);
    int64_t 止 = zy_正则试(&r, t.码, t.n, 0);
    (void)定头;
    return 止 == t.n;
}

/* ---------------------------------------------------------------- 裸内存
   给底层开发用的：自己分配、自己按字节/字读写、自己移位。只在
   `构建工程` 里开放——普通文件走 Python 那套，碰不到指针。
   `址` 一律是整数，0 表示空指针。 */
static int64_t zy_内存分配(int64_t n) {
    void *p = malloc((size_t)(n > 0 ? n : 1));
    if (!p) zy_致命("malloc 失败：内存不够了");
    return (int64_t)(intptr_t)p;
}
static void zy_内存释放(int64_t 址) { if (址) free((void *)(intptr_t)址); }
static int64_t zy_内存读1(int64_t 址, int64_t 偏) {
    return (int64_t)*(const unsigned char *)(intptr_t)(址 + 偏);
}
static void zy_内存写1(int64_t 址, int64_t 偏, int64_t v) {
    *(unsigned char *)(intptr_t)(址 + 偏) = (unsigned char)v;
}
static int64_t zy_内存读4(int64_t 址, int64_t 偏) {
    int32_t v; memcpy(&v, (const void *)(intptr_t)(址 + 偏), 4); return (int64_t)v;
}
static void zy_内存写4(int64_t 址, int64_t 偏, int64_t v) {
    int32_t w = (int32_t)v; memcpy((void *)(intptr_t)(址 + 偏), &w, 4);
}
static int64_t zy_内存读8(int64_t 址, int64_t 偏) {
    int64_t v; memcpy(&v, (const void *)(intptr_t)(址 + 偏), 8); return v;
}
static void zy_内存写8(int64_t 址, int64_t 偏, int64_t v) {
    memcpy((void *)(intptr_t)(址 + 偏), &v, 8);
}
static double zy_内存读双(int64_t 址, int64_t 偏) {
    double v; memcpy(&v, (const void *)(intptr_t)(址 + 偏), 8); return v;
}
static void zy_内存写双(int64_t 址, int64_t 偏, double v) {
    memcpy((void *)(intptr_t)(址 + 偏), &v, 8);
}
static void zy_内存复制(int64_t 到, int64_t 从, int64_t n) {
    if (n > 0) memmove((void *)(intptr_t)到, (const void *)(intptr_t)从, (size_t)n);
}
static void zy_内存填(int64_t 址, int64_t 字节, int64_t n) {
    if (n > 0) memset((void *)(intptr_t)址, (int)字节, (size_t)n);
}
static int64_t zy_内存比较(int64_t a, int64_t b, int64_t n) {
    return n > 0 ? (int64_t)memcmp((const void *)(intptr_t)a,
                                  (const void *)(intptr_t)b, (size_t)n) : 0;
}
/* CPU 自己走的周期数（纳秒精度的性能测量就靠它） */
static int64_t zy_周期计数(void) {
#if defined(__x86_64__) || defined(_M_X64) || defined(__i386__)
    unsigned lo, hi;
    __asm__ __volatile__("rdtsc" : "=a"(lo), "=d"(hi));
    return (int64_t)(((uint64_t)hi << 32) | lo);
#elif defined(__aarch64__)
    int64_t v;
    __asm__ __volatile__("mrs %0, cntvct_el0" : "=r"(v));
    return v;
#else
    return (int64_t)clock();
#endif
}
/* CPU 厂商串（GenuineIntel / AuthenticAMD），取不到就是空串 */
static const char *zy_厂商串(void) {
#if defined(__x86_64__) || defined(_M_X64) || defined(__i386__)
    static ZY_线程局部 char 出[13];
    if (!出[0]) {
        unsigned a, b, c, d;
        __asm__ __volatile__("cpuid" : "=a"(a), "=b"(b), "=c"(c), "=d"(d)
                             : "a"(0));
        memcpy(出, &b, 4); memcpy(出 + 4, &d, 4); memcpy(出 + 8, &c, 4);
        出[12] = 0;
    }
    return 出;
#else
    return "";
#endif
}

/* ---------------------------------------------------------------- 多核
   `并行 遍历` 要真的把活分给多个核。这里是最薄的一层：
   核数、锁、以及「把 [0,总) 切成 N 段各开一条线程」。
   POSIX 走 pthread，Windows 走 CreateThread，接口一样。 */
#ifdef _WIN32
#include <windows.h>
static int zy_核数(void) {
    SYSTEM_INFO si;
    GetSystemInfo(&si);
    return (int)si.dwNumberOfProcessors;
}
#else
#include <pthread.h>
#include <unistd.h>
static int zy_核数(void) {
    long n = sysconf(_SC_NPROCESSORS_ONLN);
    return n > 0 ? (int)n : 1;
}
#endif

/* ---- 锁 ---- */
#ifdef _WIN32
typedef CRITICAL_SECTION zy_锁;
static zy_锁 *zy_锁新(void) {
    zy_锁 *l = (zy_锁 *)malloc(sizeof(zy_锁));
    if (!l) zy_致命("锁分配失败");
    InitializeCriticalSection(l);
    return l;
}
static void zy_锁加(zy_锁 *l) { if (l) EnterCriticalSection(l); }
static void zy_锁解(zy_锁 *l) { if (l) LeaveCriticalSection(l); }
static int zy_锁试(zy_锁 *l) { return l ? TryEnterCriticalSection(l) : 0; }
static void zy_锁扔(zy_锁 *l) {
    if (l) { DeleteCriticalSection(l); free(l); }
}
#else
typedef pthread_mutex_t zy_锁;
static zy_锁 *zy_锁新(void) {
    zy_锁 *l = (zy_锁 *)malloc(sizeof(zy_锁));
    if (!l) zy_致命("锁分配失败");
    pthread_mutex_init(l, NULL);
    return l;
}
static void zy_锁加(zy_锁 *l) { if (l) pthread_mutex_lock(l); }
static void zy_锁解(zy_锁 *l) { if (l) pthread_mutex_unlock(l); }
static int zy_锁试(zy_锁 *l) { return l ? (pthread_mutex_trylock(l) == 0) : 0; }
static void zy_锁扔(zy_锁 *l) {
    if (l) { pthread_mutex_destroy(l); free(l); }
}
#endif

/* ---- 打印锁 ----
   并行块里几条线程同时 `显示` 会把一行劈成两半（"12\n34\n" 变 "132\n4\n"）。
   整行套一把锁，单线程时它就是没竞争的空转，开销可以忽略。
   用静态初始化的锁：不 malloc、不 init，进程一启动就是可用的。 */
#ifdef _WIN32
static CRITICAL_SECTION zy_打印静;
static int zy_打印就绪 = 0;
static void zy_打印备(void) {
    if (!zy_打印就绪) { InitializeCriticalSection(&zy_打印静); zy_打印就绪 = 1; }
}
static void zy_打印行(const char *s) {
    if (zy_打印就绪) EnterCriticalSection(&zy_打印静);
    fputs(s, stdout);
    fputc('\n', stdout);
    fflush(stdout);
    if (zy_打印就绪) LeaveCriticalSection(&zy_打印静);
}
#else
static pthread_mutex_t zy_打印静 = PTHREAD_MUTEX_INITIALIZER;
static void zy_打印备(void) { }
static void zy_打印行(const char *s) {
    pthread_mutex_lock(&zy_打印静);
    fputs(s, stdout);
    fputc('\n', stdout);
    fflush(stdout);
    pthread_mutex_unlock(&zy_打印静);
}
#endif

/* 所有分片线程都 join 完：把并行期间攒下的回收请求补做一次。
   此刻只剩主线程一条栈，保守扫描的区间 [&我, zy_栈底] 是连续的。 */
static void 收尾补收(void) {
    int 补 = 0;
    zy_堆加();
    if (zy_并行中 > 0) zy_并行中--;
    if (zy_并行中 == 0 && zy_该收) { 补 = 1; zy_该收 = 0; }
    zy_堆解();
    if (补) zy_回收();
}

/* ---- 分片并行 ---- */
typedef void (*zy_分片)(int64_t 起, int64_t 止);
typedef struct { zy_分片 f; int64_t 起; int64_t 止; } zy_片环;

#ifdef _WIN32
static DWORD WINAPI zy_片跑(LPVOID p) {
    zy_片环 *e = (zy_片环 *)p;
    e->f(e->起, e->止);
    return 0;
}
#else
static void *zy_片跑(void *p) {
    zy_片环 *e = (zy_片环 *)p;
    e->f(e->起, e->止);
    return NULL;
}
#endif

#define ZY_最多线 64
static void zy_并行(zy_分片 f, int64_t 总) {
    if (总 <= 0 || !f) return;
    /* 太小就别开线程了：建线程 + 交给调度器 的开销比干活还贵。
       两万以下是经验值，纯 8 字节元素的简单循环基本打平。 */
    if (总 < 20000) { f(0, 总); return; }
    int 线 = zy_核数();
    if (线 > ZY_最多线) 线 = ZY_最多线;
    if ((int64_t)线 > 总) 线 = (int)总;
    if (线 <= 1) { f(0, 总); return; }

    zy_片环 环[ZY_最多线];
#ifdef _WIN32
    HANDLE 手[ZY_最多线];
#else
    pthread_t 手[ZY_最多线];
#endif
    zy_堆加(); zy_并行中++; zy_堆解();   /* 屏障：这段里线程只记账，不回收 */
    int64_t 段 = 总 / 线, 余 = 总 % 线, 起 = 0;
    int 用 = 0;
    for (int i = 0; i < 线; i++) {
        int64_t 长 = 段 + (i < 余 ? 1 : 0);
        环[i].f = f;
        环[i].起 = 起;
        环[i].止 = 起 + 长;
#ifdef _WIN32
        手[i] = CreateThread(NULL, 0, zy_片跑, &环[i], 0, NULL);
        if (!手[i]) { f(环[i].起, 环[i].止); }
#else
        if (pthread_create(&手[i], NULL, zy_片跑, &环[i]) != 0) {
            f(环[i].起, 环[i].止);       /* 开不出线程就自己干这一段 */
            手[i] = 0;
        }
#endif
        用++;
        起 += 长;
    }
    for (int i = 0; i < 用; i++) {
#ifdef _WIN32
        if (手[i]) { WaitForSingleObject(手[i], INFINITE); CloseHandle(手[i]); }
#else
        if (手[i]) pthread_join(手[i], NULL);
#endif
    }
    收尾补收();
}

/* ---- 带线程号的并行（归约用）----
   求和/最大/最小 这类是「每片算一个局部结果，最后合并」，
   分片函数必须知道自己是第几片——不然结果往哪放都不知道。 */
typedef void (*zy_分片带线)(int, int64_t, int64_t);
typedef struct { zy_分片带线 f; int 线; int64_t 起; int64_t 止; } zy_片环2;

#ifdef _WIN32
static DWORD WINAPI zy_片跑2(LPVOID p) {
    zy_片环2 *e = (zy_片环2 *)p;
    e->f(e->线, e->起, e->止);
    return 0;
}
#else
static void *zy_片跑2(void *p) {
    zy_片环2 *e = (zy_片环2 *)p;
    e->f(e->线, e->起, e->止);
    return NULL;
}
#endif

/* 返回实际开了几条线程（数据太小就是 1，主线程自己干完） */
static int zy_并行带(zy_分片带线 f, int64_t 总) {
    if (总 <= 0 || !f) return 0;
    if (总 < 20000) { f(0, 0, 总); return 1; }
    int 线 = zy_核数();
    if (线 > ZY_最多线) 线 = ZY_最多线;
    if ((int64_t)线 > 总) 线 = (int)总;
    if (线 <= 1) { f(0, 0, 总); return 1; }

    zy_片环2 环[ZY_最多线];
#ifdef _WIN32
    HANDLE 手[ZY_最多线];
#else
    pthread_t 手[ZY_最多线];
#endif
    int64_t 段 = 总 / 线, 余 = 总 % 线, 起 = 0;
    int 用 = 0;
    for (int i = 0; i < 线; i++) {
        int64_t 长 = 段 + (i < 余 ? 1 : 0);
        环[i].f = f;
        环[i].线 = i;
        环[i].起 = 起;
        环[i].止 = 起 + 长;
#ifdef _WIN32
        手[i] = CreateThread(NULL, 0, zy_片跑2, &环[i], 0, NULL);
        if (!手[i]) f(i, 环[i].起, 环[i].止);
#else
        if (pthread_create(&手[i], NULL, zy_片跑2, &环[i]) != 0) {
            f(i, 环[i].起, 环[i].止);
            手[i] = 0;
        }
#endif
        用++;
        起 += 长;
    }
    for (int i = 0; i < 用; i++) {
#ifdef _WIN32
        if (手[i]) { WaitForSingleObject(手[i], INFINITE); CloseHandle(手[i]); }
#else
        if (手[i]) pthread_join(手[i], NULL);
#endif
    }
    收尾补收();
    return 用;
}

"""
