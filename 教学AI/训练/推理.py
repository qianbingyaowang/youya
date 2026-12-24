# -*- coding: utf-8 -*-
"""幼雅教学 AI · 推理（M1）

只吃自家训出来的 教学AI\\模型\\教学.npz，用 numpy 手写前向，不装 torch、
不引任何第三方推理引擎。要跑起来只需要 numpy（有就用，没有也无所谓，见下）。

    python 教学AI\\训练\\推理.py --自检            # 用随机权重验一遍前向能跑通
    python 教学AI\\训练\\推理.py -p "任务：接着往下写" -n 120
    echo 需求文本 | python 教学AI\\训练\\推理.py

给幼雅调用时，就把它当一条外部命令：需求走 stdin，代码走 stdout（评测器 --模型 接这个）。
"""
import argparse
import io
import json
import os
import sys

根 = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
模型路径 = os.path.join(根, "教学AI", "模型", "教学.npz")


def 准备():
    try:
        import numpy as np
    except ModuleNotFoundError:
        print("需要 numpy：D:\\dev\\python311\\python.exe -m pip install numpy")
        raise SystemExit(2)
    return np


def 载入(路径=None):
    np = 准备()
    路径 = 路径 or 模型路径
    if not os.path.exists(路径):
        print("还没有权重：%s —— 先跑 教学AI\\训练\\训练.py" % 路径)
        raise SystemExit(1)
    z = np.load(路径, allow_pickle=False)
    配置 = json.loads(str(z["配置"]))
    词表 = json.loads(str(z["词表"]))["字表"]
    权 = {k: z[k].astype("float32") for k in z.files if k not in ("配置", "词表")}
    return 配置, 词表, 权


def 层归一(x, w, b, eps=1e-5):
    np = 准备()
    均 = x.mean(-1, keepdims=True)
    方 = ((x - 均) ** 2).mean(-1, keepdims=True)
    return (x - 均) / np.sqrt(方 + eps) * w + b


def 前向(权, 配置, 编号们):
    """返回每个位置的下一个字的分数（只算最后一个位置就够生成用）。"""
    np = 准备()
    T = len(编号们)
    维, 头数 = 配置["维"], 配置["头数"]
    每头 = 维 // 头数
    h = 权["字.weight"][编号们] + 权["位.weight"][:T]
    for i in range(配置["把数"]):
        前 = "层们.%d." % i
        x = 层归一(h, 权[前 + "注1.weight"], 权[前 + "注1.bias"])
        qkv = x @ 权[前 + "qkv.weight"].T + 权[前 + "qkv.bias"]
        q, k, v = np.split(qkv, 3, axis=-1)
        q = q.reshape(T, 头数, 每头).transpose(1, 0, 2)
        k = k.reshape(T, 头数, 每头).transpose(1, 0, 2)
        v = v.reshape(T, 头数, 每头).transpose(1, 0, 2)
        sc = q @ k.transpose(0, 2, 1) / np.sqrt(每头)
        掩 = np.triu(np.ones((T, T), dtype=bool), 1)
        sc = np.where(掩, -1e9, sc)
        sc = sc - sc.max(-1, keepdims=True)
        a = np.exp(sc)
        a /= a.sum(-1, keepdims=True)
        a = (a @ v).transpose(1, 0, 2).reshape(T, 维)
        h = h + a @ 权[前 + "投.weight"].T + 权[前 + "投.bias"]
        x = 层归一(h, 权[前 + "注2.weight"], 权[前 + "注2.bias"])
        x = x @ 权[前 + "前.0.weight"].T + 权[前 + "前.0.bias"]
        x = 0.5 * x * (1.0 + np.tanh(0.7978845608 * (x + 0.044715 * x ** 3)))  # GELU
        x = x @ 权[前 + "前.2.weight"].T + 权[前 + "前.2.bias"]
        h = h + x
    h = 层归一(h, 权["收.weight"], 权["收.bias"])
    return h[-1] @ 权["出.weight"].T


def 生成(权, 配置, 词表, 提示, 最多=200, 温度=0.0, 随机种子=0):
    np = 准备()
    编号 = {c: i for i, c in enumerate(词表)}
    窗 = 配置["窗"]
    序 = [编号.get(c, 0) for c in 提示][-窗:]
    出 = []
    rng = np.random.default_rng(随机种子)
    for _ in range(最多):
        分 = 前向(权, 配置, 序)[-len(词表):]
        if 温度 <= 0:
            取 = int(分.argmax())
        else:
            分 = 分 / 温度
            分 = np.exp(分 - 分.max())
            取 = int(rng.choice(len(分), p=分 / 分.sum()))
        出.append(词表[取])
        序 = (序 + [取])[-窗:]
    return "".join(出)


def 自检():
    """随机权重造一份 npz，把前向和生成全跑一遍——只验代码通不通。"""
    np = 准备()
    import tempfile
    配置 = {"把数": 2, "头数": 2, "维": 32, "窗": 64, "字数": 64}
    词表 = [chr(0x4E00 + i) for i in range(64)]
    rng = np.random.default_rng(1)
    权 = {"字.weight": rng.normal(0, 0.02, (64, 32)).astype("float32"),
          "位.weight": rng.normal(0, 0.02, (64, 32)).astype("float32"),
          "收.weight": np.ones(32, "float32"), "收.bias": np.zeros(32, "float32"),
          "出.weight": rng.normal(0, 0.02, (64, 32)).astype("float32")}
    for i in range(配置["把数"]):
        前 = "层们.%d." % i
        for 名, 形 in (("注1.weight", 32), ("注1.bias", 32), ("qkv.weight", (96, 32)),
                    ("qkv.bias", 96), ("投.weight", (32, 32)), ("投.bias", 32),
                    ("注2.weight", 32), ("注2.bias", 32), ("前.0.weight", (128, 32)),
                    ("前.0.bias", 128), ("前.2.weight", (32, 128)), ("前.2.bias", 32)):
            权[前 + 名] = (np.ones(形, "float32") if 名.endswith("weight") and len(np.shape(形)) == 1
                          else rng.normal(0, 0.02, 形).astype("float32"))
    文 = 生成(权, 配置, 词表, "任务：接着往下写\n", 最多=8, 温度=0.8, 随机种子=7)
    print("前向通；随机权重输出（应当是乱码，正常）：", 文)
    print("配置：%d 层 %d 头 %d 维 窗 %d" % (配置["把数"], 配置["头数"], 配置["维"], 配置["窗"]))
    return 0


def main():
    ap = argparse.ArgumentParser(description="幼雅教学 AI 推理")
    ap.add_argument("--自检", action="store_true", help="随机权重验前向")
    ap.add_argument("-p", "--提示", default="", help="提示文本（不给就从 stdin 读）")
    ap.add_argument("-n", "--最多", type=int, default=200)
    ap.add_argument("--温度", type=float, default=0.0, help="0 就是贪心，别乱编")
    ap.add_argument("--模型", default="", help="换成别的自有 npz")
    ap.add_argument("--桥", action="store_true",
                    help="评测器接口：从 stdin 读「需求：…」，按自家题面生成，只吐代码")
    args = ap.parse_args()

    if args.自检:
        return 自检()

    if args.桥:
        入 = sys.stdin.read()
        需求 = ""
        for 行 in 入.splitlines():
            if 行.startswith("需求："):
                需求 = 行[len("需求："):].strip()
        if not 需求:
            需求 = 入.strip().splitlines()[-1] if 入.strip() else ""
        配置, 词表, 权 = 载入(args.模型 or None)
        出 = 生成(权, 配置, 词表, "任务：" + 需求 + "\n答案：\n", args.最多, args.温度)
        sys.stdout.write(出.split("\n任务：")[0].strip() + "\n")
        return 0

    提示 = args.提示 or sys.stdin.read()
    配置, 词表, 权 = 载入(args.模型 or None)
    sys.stdout.write(生成(权, 配置, 词表, 提示, args.最多, args.温度))
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
