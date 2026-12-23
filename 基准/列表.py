import sys
import time

N = int(sys.argv[1])
t0 = time.perf_counter()
a = []
i = 0
while i < N:
    a.append(i)
    i = i + 1
s = sum(a)
t1 = time.perf_counter()
print(s)
print("用时 %.6f" % (t1 - t0))
