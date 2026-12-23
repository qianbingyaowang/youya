#include <stdio.h>
#include <stdlib.h>
#include <time.h>

/* 计时用 timespec_get(C11)，Windows(mingw) 和 Linux 都能编 */
static double 现在(void) {
    struct timespec ts;
    timespec_get(&ts, TIME_UTC);
    return (double)ts.tv_sec + (double)ts.tv_nsec / 1e9;
}

int main(int argc, char **argv) {
    long long n = atoll(argv[1]);
    double t0 = 现在();
    long long s = 0;
    for (long long i = 0; i < n; i++) {
        s += i * 2;
    }
    double t1 = 现在();
    printf("%lld\n", s);
    printf("用时 %.6f\n", t1 - t0);
    return 0;
}
