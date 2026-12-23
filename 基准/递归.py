import sys
import time


def fib(n):
    if n < 2:
        return n
    return fib(n - 1) + fib(n - 2)


t0 = time.perf_counter()
v = fib(int(sys.argv[1]))
t1 = time.perf_counter()
print(v)
print("用时 %.6f" % (t1 - t0))
