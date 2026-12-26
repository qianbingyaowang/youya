#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
int main(void) {
    int64_t *t = malloc(sizeof(int64_t) * 1000000);
    for (int64_t i = 0; i < 1000000; i++) t[i] = i % 256;
    int64_t 总 = 0;
    for (int p = 0; p < 20; p++)
        for (int64_t i = 0; i < 1000000; i++) 总 += t[i];
    printf("%lld\n", (long long)总);
    free(t);
    return 0;
}
