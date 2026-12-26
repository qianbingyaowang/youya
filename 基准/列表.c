/* 列表追加 30 万次 + 求和：翻倍 realloc，与 列表.zwyy 对等 */
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

static double 秒(void) {
    struct timespec t;
    timespec_get(&t, TIME_UTC);
    return (double)t.tv_sec + (double)t.tv_nsec / 1e9;
}

int main(int argc, char **argv) {
    long long N = atoll(argv[1]);
    double t0 = 秒();
    size_t n = 0, cap = 0;
    long long *a = NULL;
    long long i = 0;
    while (i < N) {
        if (n == cap) {
            cap = cap ? cap * 2 : 8;
            a = realloc(a, cap * sizeof *a);
            if (!a) return 1;
        }
        a[n++] = i;
        i = i + 1;
    }
    long long 和 = 0;
    for (size_t k = 0; k < n; k++) 和 += a[k];
    double t1 = 秒();
    printf("%lld\n", 和);
    printf("用时 %.6f\n", t1 - t0);
    free(a);
    return 0;
}
