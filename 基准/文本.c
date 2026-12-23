#include <stdio.h>
#include <stdlib.h>
#include <time.h>

static double 现在(void) {
    struct timespec ts;
    timespec_get(&ts, TIME_UTC);
    return (double)ts.tv_sec + (double)ts.tv_nsec / 1e9;
}

/* 幼雅的 长度(文本) 数的是「字」，所以 C 这边也按 UTF-8 码点数，不是字节数 */
int main(int argc, char **argv) {
    long long n = atoll(argv[1]);
    double t0 = 现在();
    char *buf = malloc((size_t)n * 24 + 1);
    size_t len = 0;
    for (long long i = 0; i < n; i++) {
        len += (size_t)snprintf(buf + len, 24, "行%lld", i);
    }
    long long 字 = 0;
    for (size_t i = 0; i < len; i++) {
        if (((unsigned char)buf[i] & 0xC0) != 0x80) {
            字++;
        }
    }
    double t1 = 现在();
    printf("%lld\n", 字);
    printf("用时 %.6f\n", t1 - t0);
    free(buf);
    return 0;
}
