import sys
import time

N = int(sys.argv[1])
t0 = time.perf_counter()
s = 0
i = 0
while i < N:
    s = s + i * 2
    i = i + 1
t1 = time.perf_counter()
print(s)
print("用时 %.6f" % (t1 - t0))
