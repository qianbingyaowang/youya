# 数值指纹：同一段固定短题面，比较两端前向输出（验「权重+推理」跨平台一致）
import sys, json
sys.path.insert(0, "教学AI/训练")
import numpy as np
import 推理

c, w, k = 推理.载入(None)
字 = w
t = "任务：讲讲这段为什么跑不动\n代码：\n显示 1\n出错行：2\n幼雅查到的原因：\n· 数字不能加文本\n老师：\n第2行出问题了。"
ids = [字.index(ch) if ch in 字 else 0 for ch in t][-256:]
分 = 推理.前向(k, c, np.array(ids))
o = np.argsort(分)[::-1][:5]
print("numpy", np.__version__, "长度", len(ids))
print([(字[i], round(float(分[i]), 4)) for i in o])
print("整体和 %.4f" % float(分.sum()))
