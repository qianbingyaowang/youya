"""幼雅 · 边写边看（增量助写）

孩子在涂鸦页上是一行一行写的：写完第一行、再写第二行。等他整段写完才编译，
中间那几秒就是干等 —— 所以我们改成**跟着他的手走**：

- 每次他按下回车 / 停手，我们只看**变了的那几行**；
- 没动的行原样用上次的结果（缓存），不重算；
- 一行改了就只重算那一行，别处不动；
- 一次性贴进来一大段（复制粘贴）才走全量，并且照样报进度。

「10 秒内出结果」是底线：正常一行一行写，单行转义是毫秒级的；
真慢的只有整份类型检查，所以它单独算、有缓存、只在需要时报。
"""

import hashlib
import re
import time

from .助写 import 转义规则, _定义了, 兜底, _干净

# 一次改超过这么多行，就当是粘贴，走全量
粘贴阈值 = 40


class 增量助写:
    """一行一行喂进来，只算变的那几行。"""

    def __init__(self, 档="幼儿"):
        self.档 = 档
        self.原文行 = []
        self.译行 = []
        self.对照 = {}          # 行号 -> {"涂鸦","代码"}
        self._验缓存 = {}
        self.上次耗时 = 0.0
        self.上次重算 = []
        self.上次全量 = False

    # ------------------------------------------------------------ 内部
    def _是一行块(self, 行):
        """`声明 py` / `end` 这种块边界，不能单独译。"""
        return bool(re.match(r"^\s*(?:声明\s+)?(py|c)\b|^\s*end\s*$", 行.strip(), re.I))

    def _译一行(self, 行, 已知):
        if not 行.strip() or 行.strip().startswith("#") or self._是一行块(行):
            return 行, None
        码, 对照, _ = 转义规则(行, self.档, 片段=True, 已知=已知)
        码行 = 码.rstrip("\n")
        if 对照:
            return 码行, 对照[0]
        return 行, None

    # ------------------------------------------------------------ 主入口
    def 喂(self, 全文):
        """喂进当前全文，返回这一拍的结论。"""
        起 = time.perf_counter()
        新行 = 全文.splitlines()
        旧行 = self.原文行
        已知 = _定义了(全文)

        # 哪儿变了：先掐掉相同的开头、再掐掉相同的结尾，中间那段才需要重算
        前 = 0
        while 前 < len(新行) and 前 < len(旧行) and 新行[前] == 旧行[前]:
            前 += 1
        尾 = 0
        while (尾 < len(新行) - 前 and 尾 < len(旧行) - 前
               and 新行[len(新行) - 1 - 尾] == 旧行[len(旧行) - 1 - 尾]):
            尾 += 1
        变了 = list(range(前, len(新行) - 尾))
        全量 = len(变了) > 粘贴阈值 or not 旧行

        if 全量:
            译 = []
            self.对照 = {}
            for i, 行 in enumerate(新行):
                码, 记 = self._译一行(行, 已知)
                译.append(码)
                if 记:
                    self.对照[i + 1] = 记
            self.上次重算 = list(range(len(新行)))
        else:
            译 = list(self.译行)
            while len(译) < len(新行):        # 新写出来的行先占个位
                译.append("")
            del 译[len(新行):]                # 删掉的行跟着去掉
            for i in 变了:
                码, 记 = self._译一行(新行[i], 已知)
                译[i] = 码
                if 记:
                    self.对照[i + 1] = 记
                else:
                    self.对照.pop(i + 1, None)

        self.原文行 = 新行
        self.译行 = 译
        self.上次全量 = 全量
        self.上次重算 = sorted(set(变了)) if not 全量 else self.上次重算
        self.上次耗时 = time.perf_counter() - 起

        return {
            "代码": self.代码,
            "改了几行": len(self.上次重算),
            "全量": 全量,
            "耗时": self.上次耗时,
            "对照": self.对照,
        }

    @property
    def 代码(self):
        return "\n".join(self.译行) + ("\n" if self.译行 else "")

    # ------------------------------------------------------------ 能不能跑
    def 能跑吗(self):
        """整份过不过语法 + 类型。慢的那一步单独算，结果按代码指纹缓存。"""
        码 = self.代码
        键 = hashlib.sha1(码.encode("utf-8")).hexdigest()
        if 键 in self._验缓存:
            return self._验缓存[键]
        起 = time.perf_counter()
        通过 = _干净(码)
        补 = []
        if not 通过:
            新码, 补 = 兜底(码, self.档)
            if 新码:
                通过 = _干净(新码)
        结果 = {"通过": 通过, "补过": 补, "耗时": time.perf_counter() - 起}
        self._验缓存[键] = 结果
        return 结果


def 逐行报告(引擎, 从=1):
    """把孩子写过的每一行，连同我们读成什么，一行一行摆出来。"""
    行们 = []
    for i, 涂 in enumerate(引擎.原文行, 1):
        if i < 从:
            continue
        译 = 引擎.译行[i - 1] if i - 1 < len(引擎.译行) else 涂
        记 = 引擎.对照.get(i)
        if 记:
            行们.append(f"  第 {i} 行  {涂.strip()}")
            行们.append(f"     ↓  我读成：{译.strip()}")
        else:
            行们.append(f"  第 {i} 行  {涂.strip()}   （本来就是正经写法）")
    return "\n".join(行们)
