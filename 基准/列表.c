#include <stdio.h>
#include <stdlib.h>
#include <time.h>

static double 现在(void) {
    struct timespec ts;
    timespec_get(&ts, TIME_UTC);
    return (double)ts.tv_sec + (double)ts.tv_nsec / 1e9;
}

/* 跟幼雅/Python 的「追加」对等：动态翻倍扩容，不是预分配 */
int main(int argc, char **argv) {
    long long n = atoll(argv[1]);
    double t0 = 现在();
    long long cap = 16, len = 0;
    long long *a = malloc(sizeof(long long) * (size_t)cap);
    for (long long i = 0; i < n; i++) {
        if (len == cap) {
            cap *= 2;
            a = realloc(a, sizeof(long long) * (size_t)cap);
        }
        a[len++] = i;
    }
    long long s = 0;
    for (long long i = 0; i < len; i++) {
        s += a[i];
    }
    double t1 = 现在();
    printf("%lld\n", s);
    printf("用时 %.6f\n", t1 - t0);
    free(a);
    return 0;
}
