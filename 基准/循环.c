/* 紧循环累加：与 循环.zwyy 逐行对等 */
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
    long long 和 = 0, i = 0;
    while (i < N) {
        和 = 和 + i * 2;
        i = i + 1;
    }
    double t1 = 秒();
    printf("%lld\n", 和);
    printf("用时 %.6f\n", t1 - t0);
    return 0;
}
