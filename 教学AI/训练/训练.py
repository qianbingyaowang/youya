# -*- coding: utf-8 -*-
"""幼雅教学 AI · 训练（M1）

从零训一个自己的小 GPT，产物只有一个自有的 npz：权重是我们自己训出来的，
不带任何第三方开源模型的参数。

前置：装 CPU 版 torch（一次性，约 200MB）
    D:\\dev\\python311\\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu

跑：
    python 教学AI\\训练\\训练.py --规格 试跑        # 极小模型，1 分钟看链路通不通
    python 教学AI\\训练\\训练.py --规格 20M --轮 3  # 正式训
    python 教学AI\\训练\\训练.py --规格 20M --续训   # 接着上次的 权重.npz 往下训

产出：教学AI\\模型\\教学.npz（权重 + 结构配置 + 词表名），推理.py 直接读它。
"""
import argparse
import json
import os
import sys
import time

根 = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
本目录 = os.path.join(根, "教学AI", "训练")
模型目录 = os.path.join(根, "教学AI", "模型")

# 规格 → (层数, 头数, 维度, 上下文)
规格表 = {
    "试跑": (2, 2, 64, 128),      # 只用来验链路
    "2M": (4, 4, 128, 256),       # 和十几万字语料相配的尺寸，先求不背串
    "6M": (6, 6, 192, 384),       # 四十万字级语料用这款，比 2M 能多记住一层规律
    "20M": (8, 8, 320, 512),      # 语料上了百万字再上这款，4bit 后约 10MB
    "60M": (12, 8, 512, 512),     # 教学对话款，4bit 后约 30MB
}


def 读bin(路径):
    with open(路径, "rb") as f:
        return list(__import__("struct").unpack("<%dH" % (os.path.getsize(路径) // 2), f.read()))


def main():
    ap = argparse.ArgumentParser(description="幼雅教学 AI 训练")
    ap.add_argument("--规格", default="试跑", choices=sorted(规格表))
    ap.add_argument("--轮", type=int, default=1)
    ap.add_argument("--批", type=int, default=8)
    ap.add_argument("--学习率", type=float, default=3e-4)
    ap.add_argument("--续训", action="store_true")
    args = ap.parse_args()

    try:
        import numpy as np
        import torch
        import torch.nn.functional as F
    except ModuleNotFoundError as e:
        print("缺依赖：%s" % e.name)
        print("装一次就好：")
        print("  D:\\dev\\python311\\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu")
        return 2

    词表路径 = os.path.join(本目录, "词表.json")
    训练路径 = os.path.join(本目录, "训练.bin")
    校验路径 = os.path.join(本目录, "校验.bin")
    for p in (词表路径, 训练路径, 校验路径):
        if not os.path.exists(p):
            print("缺数据：%s —— 先跑 教学AI\\训练\\准备数据.py" % p)
            return 1

    词表 = json.load(io_open(词表路径))
    字数 = 词表["字数"]
    训练 = torch.tensor(读bin(训练路径), dtype=torch.long)
    校验 = torch.tensor(读bin(校验路径), dtype=torch.long)
    把数, 头数, 维, 窗 = 规格表[args.规格]
    if len(训练) <= 窗 + 1:
        print("语料太短（%d 字），至少要比窗口 %d 长" % (len(训练), 窗))
        return 1

    class 小块(torch.nn.Module):
        """标准的那套：字嵌入 + 位置嵌入 + 预归一化的注意力/前馈。"""

        def __init__(self):
            super().__init__()
            self.字 = torch.nn.Embedding(字数, 维)
            self.位 = torch.nn.Embedding(窗, 维)
            self.层们 = torch.nn.ModuleList([块() for _ in range(把数)])
            self.收 = torch.nn.LayerNorm(维)
            self.出 = torch.nn.Linear(维, 字数, bias=False)

        def forward(self, x):
            B, T = x.shape
            pos = torch.arange(T, device=x.device)
            h = self.字(x) + self.位(pos)[None]
            for 层 in self.层们:
                h = 层(h)
            return self.出(self.收(h))

    class 块(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.注1 = torch.nn.LayerNorm(维)
            self.qkv = torch.nn.Linear(维, 3 * 维)
            self.投 = torch.nn.Linear(维, 维)
            self.注2 = torch.nn.LayerNorm(维)
            self.前 = torch.nn.Sequential(
                torch.nn.Linear(维, 4 * 维), torch.nn.GELU(), torch.nn.Linear(4 * 维, 维))

        def forward(self, h):
            B, T, C = h.shape
            q, k, v = self.qkv(self.注1(h)).split(C, dim=2)
            q = q.view(B, T, 头数, C // 头数).transpose(1, 2)
            k = k.view(B, T, 头数, C // 头数).transpose(1, 2)
            v = v.view(B, T, 头数, C // 头数).transpose(1, 2)
            掩 = torch.tril(torch.ones(T, T, device=h.device, dtype=torch.bool))
            a = F.scaled_dot_product_attention(q, k, v, attn_mask=掩)
            a = a.transpose(1, 2).contiguous().view(B, T, C)
            h = h + self.投(a)
            return h + self.前(self.注2(h))

    模型 = 小块()
    参数量 = sum(p.numel() for p in 模型.parameters())
    print("规格 %s ｜ 参数量 %.2fM ｜ 训练 %d 字 ｜ 校验 %d 字"
          % (args.规格, 参数量 / 1e6, len(训练), len(校验)))

    # 续训：从自家 npz 里搬回权重（这就是「只用自己的权重」的意思）
    npz = os.path.join(模型目录, "教学.npz")
    if args.续训 and os.path.exists(npz):
        z = np.load(npz)
        状态 = {k: torch.tensor(z[k]) for k in z.files if k not in ("配置", "词表")}
        try:
            模型.load_state_dict(状态)
            print("已接上上次的权重：", npz)
        except Exception as e:
            print("权重结构对不上，改成从头训：", e)

    优化器 = torch.optim.AdamW(模型.parameters(), lr=args.学习率)
    for 轮 in range(1, args.轮 + 1):
        模型.train()
        起 = time.time()
        总 = 0.0
        步数 = max(1, len(训练) // (args.批 * 窗))
        for 步 in range(步数):
            i = torch.randint(0, len(训练) - 窗 - 1, (args.批,))
            x = torch.stack([训练[j:j + 窗] for j in i])
            y = torch.stack([训练[j + 1:j + 窗 + 1] for j in i])
            loss = F.cross_entropy(模型(x).view(-1, 字数), y.reshape(-1))
            优化器.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(模型.parameters(), 1.0)
            优化器.step()
            总 += loss.item()
            if 步 % 20 == 0:
                print("  轮 %d 步 %d/%d 损失 %.3f（%.0fs）" % (轮, 步, 步数, loss.item(), time.time() - 起))
        模型.eval()
        with torch.no_grad():
            if len(校验) > 窗 + 1:
                vx = 校验[:窗][None]
                vy = 校验[1:窗 + 1][None]
                v = F.cross_entropy(模型(vx).view(-1, 字数), vy.reshape(-1)).item()
            else:
                v = float("nan")
        模型.train()
        print("轮 %d 平均损失 %.3f · 校验 %.3f ｜ %.1f 分钟" % (轮, 总 / 步数, v, (time.time() - 起) / 60))

    # 校验一下
    模型.eval()
    with torch.no_grad():
        if len(校验) > 窗 + 1:
            vx = 校验[:窗][None]
            vy = 校验[1:窗 + 1][None]
            vloss = F.cross_entropy(模型(vx).view(-1, 字数), vy.reshape(-1)).item()
            print("校验损失 %.3f（比训练损失高太多就是背串了）" % vloss)

    os.makedirs(模型目录, exist_ok=True)
    存 = {k: v.detach().cpu().numpy() for k, v in 模型.state_dict().items()}
    存["配置"] = np.array(json.dumps({"把数": 把数, "头数": 头数, "维": 维, "窗": 窗,
                                    "字数": 字数, "规格": args.规格}, ensure_ascii=False))
    存["词表"] = np.array(json.dumps({"字表": 词表["字表"]}, ensure_ascii=False))
    np.savez_compressed(npz, **存)
    print("权重写出", npz, "（%.1f MB）" % (os.path.getsize(npz) / 1e6))
    return 0


def io_open(路径):
    import io
    return io.open(路径, encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
