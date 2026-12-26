/* 拼文本：动态缓冲 + snprintf，与 文本.zwyy 的「构建 文」对等 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static double 秒(void) {
    struct timespec t;
    timespec_get(&t, TIME_UTC);
    return (double)t.tv_sec + (double)t.tv_nsec / 1e9;
}

int main(int argc, char **argv) {
    long long N = atoll(argv[1]);
    double t0 = 秒();
    char *buf = NULL;
    size_t len = 0, cap = 0;
    long long i = 0;
    char 行[64];
    while (i < N) {
        int 长 = snprintf(行, sizeof 行, "X%lld", i);
        if (len + (size_t)长 + 1 > cap) {
            while (len + (size_t)长 + 1 > cap) cap = cap ? cap * 2 : 4096;
            buf = realloc(buf, cap);
            if (!buf) return 1;
        }
        memcpy(buf + len, 行, (size_t)长);
        len += (size_t)长;
        i = i + 1;
    }
    if (buf) buf[len] = 0;
    double t1 = 秒();
    printf("%zu\n", len);
    printf("用时 %.6f\n", t1 - t0);
    free(buf);
    return 0;
}
