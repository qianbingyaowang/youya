# -*- coding: utf-8 -*-
"""任意值上的方法分派（0.12.19）

C 后端是静态的：类型推得出来就直连具体实现。但库里的 `JSON.解析(...)`、
`URL.拆(...)` 这类函数返回的是 `任意`，后面接 `.条目()` `.长度` `.取值()` 时
静态类型就给不出来了。

这里的做法：给 `任意` 上一个运行期分派表，按 `zy_值.kind` 走对应实现。
方法号写死在 `enum` 里，`后端C.任意成员号()` 和这张表一一对应——两边任何
一边加方法，另一边必须同步，否则 `tests/库自检.py` 的六组自检会当场炸。

代价是一次 `switch`（编译器会做成跳转表），换来的是「库不用为了 C 后端
把类型写死」。只在类型真的推不出来时才走这条路。
"""

任意方法C = r"""
/* ============== 任意值上的方法分派（类型推不出来时按运行期走） ============== */

enum {
    ZY_RM_长 = 1, ZY_RM_条目, ZY_RM_键, ZY_RM_值, ZY_RM_含, ZY_RM_取值,
    ZY_RM_追加, ZY_RM_分割, ZY_RM_替换, ZY_RM_开头, ZY_RM_结尾,
    ZY_RM_去空白, ZY_RM_大写, ZY_RM_小写, ZY_RM_查找, ZY_RM_复制,
    ZY_RM_删, ZY_RM_清, ZY_RM_设, ZY_RM_取, ZY_RM_拼接
};

/* ============== 值即函数：函数名可以当参数传、可以存进变量 ==============
   闭包那套已经有统一签名 `zy_值 (*)(void *环, zy_值 甲, zy_值 乙)`，
   所以在 `zy_值` 里加一个 kind 就够，不需要新造对象体系。 */

typedef struct zy_函 { zy_闭型 码; void *环; } zy_函;

#define ZY_函数 10            /* 运行时内部用的 kind，不进对外枚举 */

static zy_值 zy_值函数(zy_闭型 码, void *环) {
    zy_函 *h = (zy_函 *)malloc(sizeof(zy_函));
    if (!h) zy_致命("内存不够");
    h->码 = 码;
    h->环 = 环;
    zy_值 x;
    memset(&x, 0, sizeof x);
    x.kind = ZY_函数;
    x.i = (int64_t)(intptr_t)h;
    return x;
}

static zy_值 zy_调值(zy_值 f, int64_t 个数, const zy_值 *参) {
    if (f.kind != ZY_函数) {
        zy_致命(zy_拼("这个值不是函数，是这个：", zy_值显文(f)));
        return zy_值整(0);
    }
    zy_函 *h = (zy_函 *)(intptr_t)f.i;
    zy_值 甲 = 个数 > 0 ? 参[0] : (zy_值){0};
    zy_值 乙 = 个数 > 1 ? 参[1] : (zy_值){0};
    return h->码(h->环, 甲, 乙);
}

/* 容器互转：列表 <-> 元组（`元组` / `列表` 内置用） */
static zy_元组 *zy_列表转元组(zy_列表 *l) { return zy_元组造(l->n, l->a); }

static zy_元组 *zy_元组复(zy_元组 *u) { return zy_元组造(u->n, u->a); }

static zy_列表 *zy_元组转列表(zy_元组 *u) {
    zy_列表 *出 = zy_列表新();
    for (int64_t i = 0; i < u->n; i++) zy_列表增(出, u->a[i]);
    return 出;
}

/* `任意` 上取成员：值要是字典就按键取。实例按名反射 C 里做不到，明确报错。 */
static zy_值 zy_任取键(zy_值 对, const char *键) {
    if (对.kind == ZY_字典) return zy_字典取值(对.m, zy_值文(键), zy_值整(0));
    if (对.kind == ZY_实例) {
        int64_t 号 = zy_字段号(键);
        if (号 >= 0) return zy_值字段(对, 键, 号);
        zy_致命(zy_拼("`", zy_拼(键, zy_拼("` 不是这个类的字段（这个实例是 ",
              zy_拼(zy_值显文(对), "）")))));
    }
    zy_致命(zy_拼("`", zy_拼(键, "` 取不出来：这个值不是字典")));
    return zy_值整(0);
}

/* `遍历 任意`：把值摊成列表（字典摊键、文本摊字、集合摊元素） */
static zy_列表 *zy_任列(zy_值 v, const char *干嘛) {
    if (v.kind == ZY_列表) return v.l;
    if (v.kind == ZY_元组) {
        zy_列表 *出 = zy_列表新();
        for (int64_t i = 0; i < v.u->n; i++) zy_列表增(出, v.u->a[i]);
        return 出;
    }
    if (v.kind == ZY_字典) return zy_字典键(v.m);
    if (v.kind == ZY_集合) return zy_集合列(v.m);
    if (v.kind == ZY_文本) return zy_文拆字(v.s);
    zy_致命(zy_拼("这个值不能 ", zy_拼(干嘛, "：只有列表/元组/字典/集合/文本可以")));
    return zy_列表新();
}

static zy_值 zy_任调(zy_值 对, int64_t 号, const zy_值 *参, int64_t 参n) {
    (void)参n;
    switch (号) {
    case ZY_RM_长:
        if (对.kind == ZY_文本) return zy_值整(zy_文长(对.s));
        if (对.kind == ZY_列表) return zy_值整(对.l->n);
        if (对.kind == ZY_字典) return zy_值整(对.m->n);
        if (对.kind == ZY_元组) return zy_值整(对.u->n);
        zy_致命("这个值没有 `长度`");
        return zy_值整(0);

    case ZY_RM_条目: {
        if (对.kind != ZY_字典) {
            zy_致命(zy_拼("`条目` 只对字典有意义，这里是 ", zy_值显文(对)));
            return zy_值整(0);
        }
        zy_列表 *键们 = zy_字典键(对.m);
        zy_列表 *出 = zy_列表新();
        for (int64_t i = 0; i < 键们->n; i++) {
            zy_值 项[2];
            项[0] = 键们->a[i];
            项[1] = zy_字典取(对.m, 键们->a[i]);
            zy_列表增(出, zy_值元组(zy_元组造(2, 项)));
        }
        return zy_值列表(出);
    }

    case ZY_RM_键:
        if (对.kind == ZY_字典) return zy_值列表(zy_字典键(对.m));
        zy_致命("`键` 只对字典有意义");
        return zy_值整(0);

    case ZY_RM_值:
        if (对.kind == ZY_字典) return zy_值列表(zy_字典值(对.m));
        zy_致命("`值` 只对字典有意义");
        return zy_值整(0);

    case ZY_RM_含:
        if (对.kind == ZY_文本) return zy_值布(zy_文含(对.s, 参[0].s));
        if (对.kind == ZY_字典) return zy_值布(zy_字典含(对.m, 参[0]));
        if (对.kind == ZY_列表) {
            for (int64_t i = 0; i < 对.l->n; i++)
                if (zy_值等(对.l->a[i], 参[0])) return zy_值布(1);
            return zy_值布(0);
        }
        zy_致命("这个值没有 `含`");
        return zy_值布(0);

    case ZY_RM_取值:
        if (对.kind == ZY_字典) {
            zy_值 默 = 参n > 1 ? 参[1] : zy_值整(0);
            return zy_字典取值(对.m, 参[0], 默);
        }
        zy_致命("`取值` 只对字典有意义");
        return zy_值整(0);

    case ZY_RM_取:
        if (对.kind == ZY_列表) {
            int64_t i = zy_整值(参[0]);
            if (i < 0 || i >= 对.l->n) zy_致命("列表下标越界");
            return zy_列表取(对.l, i);
        }
        if (对.kind == ZY_元组) {
            int64_t i = zy_整值(参[0]);
            if (i < 0 || i >= 对.u->n) zy_致命("元组下标越界");
            return 对.u->a[i];
        }
        if (对.kind == ZY_字典) return zy_字典取值(对.m, 参[0], zy_值整(0));
        zy_致命("这个值不能取下标");
        return zy_值整(0);

    case ZY_RM_追加:
        if (对.kind != ZY_列表) {
            zy_致命("只有列表能 `追加`");
            return zy_值整(0);
        }
        zy_列表增(对.l, 参[0]);
        return zy_值整(0);

    case ZY_RM_分割:
        if (对.kind != ZY_文本) {
            zy_致命("只有文本能 `分割`");
            return zy_值整(0);
        }
        return zy_值列表(zy_文分割(对.s, 参[0].s));

    case ZY_RM_替换:
        if (对.kind != ZY_文本) {
            zy_致命("只有文本能 `替换`");
            return zy_值整(0);
        }
        return zy_值文(zy_文替(对.s, 参[0].s, 参[1].s));

    case ZY_RM_开头:
        if (对.kind != ZY_文本) return zy_值布(0);
        return zy_值布(zy_文头(对.s, 参[0].s));

    case ZY_RM_结尾:
        if (对.kind != ZY_文本) return zy_值布(0);
        return zy_值布(zy_文尾(对.s, 参[0].s));

    case ZY_RM_去空白:
        if (对.kind != ZY_文本) {
            zy_致命("只有文本能 `去空白`");
            return zy_值整(0);
        }
        return zy_值文(zy_文去空(对.s, 1, 1));

    case ZY_RM_大写:
        if (对.kind != ZY_文本) return zy_值整(0);
        return zy_值文(zy_文大小(对.s, 1));

    case ZY_RM_小写:
        if (对.kind != ZY_文本) return zy_值整(0);
        return zy_值文(zy_文大小(对.s, 0));

    case ZY_RM_查找:
        if (对.kind == ZY_文本) return zy_值整(zy_文找(对.s, 参[0].s));
        if (对.kind == ZY_列表) {
            for (int64_t i = 0; i < 对.l->n; i++)
                if (zy_值等(对.l->a[i], 参[0])) return zy_值整(i);
            return zy_值整(-1);
        }
        zy_致命("这个值没有 `查找`");
        return zy_值整(-1);

    case ZY_RM_复制:
        if (对.kind == ZY_列表) return zy_值列表(zy_列表复(对.l));
        if (对.kind == ZY_字典) return zy_值字典(zy_字典复(对.m));
        return 对;

    case ZY_RM_删:
        if (对.kind == ZY_字典) { zy_字典删(对.m, 参[0]); return zy_值整(0); }
        zy_致命("`移除` 只对字典有意义");
        return zy_值整(0);

    case ZY_RM_清:
        if (对.kind == ZY_字典) { zy_字典清(对.m); return zy_值整(0); }
        if (对.kind == ZY_列表) { 对.l->n = 0; return zy_值整(0); }
        zy_致命("这个值不能 `清空`");
        return zy_值整(0);

    case ZY_RM_设:
        if (对.kind == ZY_字典) {
            zy_字典增(对.m, 参[0], 参[1]);
            return zy_值整(0);
        }
        if (对.kind == ZY_列表) {
            int64_t i = zy_整值(参[0]);
            if (i < 0 || i >= 对.l->n) zy_致命("列表下标越界");
            对.l->a[i] = 参[1];
            return zy_值整(0);
        }
        zy_致命("这个值不能 `设`");
        return zy_值整(0);

    case ZY_RM_拼接:
        if (对.kind == ZY_文本) return zy_值文(zy_拼(对.s, 参[0].s));
        zy_致命("只有文本能 `拼接`");
        return zy_值整(0);

    default:
        zy_致命("未知的任意方法号");
        return zy_值整(0);
    }
}
"""
