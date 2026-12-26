/* 斐波那契递归：与 递归.zwyy 对等 */
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

static double 秒(void) {
    struct timespec t;
    timespec_get(&t, TIME_UTC);
    return (double)t.tv_sec + (double)t.tv_nsec / 1e9;
}

static long long 斐(long long 甲) {
    if (甲 < 2) return 甲;
    return 斐(甲 - 1) + 斐(甲 - 2);
}

int main(int argc, char **argv) {
    long long N = atoll(argv[1]);
    double t0 = 秒();
    long long 值 = 斐(N);
    double t1 = 秒();
    printf("%lld\n", 值);
    printf("用时 %.6f\n", t1 - t0);
    return 0;
}
