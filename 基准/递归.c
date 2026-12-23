#include <stdio.h>
#include <stdlib.h>
#include <time.h>

static double 现在(void) {
    struct timespec ts;
    timespec_get(&ts, TIME_UTC);
    return (double)ts.tv_sec + (double)ts.tv_nsec / 1e9;
}

static long long fib(long long n) {
    if (n < 2) {
        return n;
    }
    return fib(n - 1) + fib(n - 2);
}

int main(int argc, char **argv) {
    double t0 = 现在();
    long long v = fib(atoll(argv[1]));
    double t1 = 现在();
    printf("%lld\n", v);
    printf("用时 %.6f\n", t1 - t0);
    return 0;
}
