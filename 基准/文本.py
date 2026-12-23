import sys
import time

N = int(sys.argv[1])
t0 = time.perf_counter()
parts = []
i = 0
while i < N:
    parts.append("行" + str(i))
    i = i + 1
n = len("".join(parts))
t1 = time.perf_counter()
print(n)
print("用时 %.6f" % (t1 - t0))
