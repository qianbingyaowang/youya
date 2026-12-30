# -*- coding: utf-8 -*-
"""幼雅 · 并发（线程 + 锁）

设计取向：

1. **只有两个动作**：`并发.开(函数)` 开一条线程，`并发.等(线程)` 等它并拿回返回值。
   没有 `start/join/is_alive/daemon` 这一套英文。
2. **线程共用全局变量**：子线程看到的是同一份全局环境，所以 `全局计数 = 全局计数 + 1`
   这类写法要配 `锁`（`并发.加锁` / `并发.解锁`，或 `并发.持锁(锁, 函数)` 自动配对）。
3. **报错不丢**：子线程里抛出的错误会在 `并发.等` 里重新抛出来，走的是同一套中文报错。

实现上每条线程都是一个独立的 `解释器` 实例（各自的调用栈、延迟栈互不干扰），
但 `全局` 环境是同一个对象——这是能安全并发的关键。
"""

import os
import threading
import time as _time

from .值 import 内置函数, 模块, 类型名
from .内置 import _错, _个


class 线程对象:
    """一条幼雅线程：装着 Python 线程、返回值、异常。"""

    def __init__(self, 函数名, 线程):
        self.函数名 = 函数名
        self.线程 = 线程
        self.结果 = None
        self.异常 = None
        self.已取 = False

    def __repr__(self):
        return f"<线程 {self.函数名}>"


class 锁对象:
    """一把互斥锁。"""

    def __init__(self):
        # RLock 而不是 Lock：`加锁` 默认无限等，而 Lock 不可重入——
        # 递归函数里再 `加锁` 一次，程序会无提示地挂死，既不报错也不超时。
        # RLock 在「不同线程互斥」上和 Lock 完全一致，只是同一条线程可以重复进。
        self.锁 = threading.RLock()

    def __repr__(self):
        return "<锁>"


class 协程对象:
    """一个协作式协程（0.11.0 起，0.12.0 起有真 yield）。

    它跑在一条线程里，但**只在两个地方交还控制权**：
    `并发.让出()`（只想歇一下）和 `产出 值`（这是真 yield，值会被 `并发.下一个` 收走）。
    也就是「自己决定什么时候让」，而不是被系统抢——切换点看得见、好调试。
    """

    def __init__(self, 函数名):
        self.函数名 = 函数名
        self.线程 = None
        self.结果 = None
        self.异常 = None
        self.完成 = False
        self.复活 = threading.Event()     # 调度器说：该你跑了
        self.停住 = threading.Event()     # 协程说：我让出了 / 我跑完了
        self.步数 = 0                     # 一共让出过几次
        self.产出们 = []                  # `产出 值` 攒下来的值
        self.已取 = 0                     # `下一个` 已经取走几个

    def __repr__(self):
        return f"<协程 {self.函数名}>"

    def 还有产出(self):
        return self.已取 < len(self.产出们)


当前协程 = threading.local()            # 每条线程记住「我现在是哪个协程」


def 有待取(对, 超时=30):
    """只看不取：还有没有下一个产出？没有就把它推到下一个 `产出` 或跑完。"""
    while True:
        if 对.还有产出():
            return True
        if 对.完成:
            return False
        对.停住.clear()
        对.复活.set()
        if not 对.停住.wait(超时):
            raise RuntimeError(
                f"协程「{对.函数名}」{超时} 秒没产出也没跑完")


def 取下一个(对, 超时=30):
    """解释器/`下一个` 共用：推协程一步，拿一个产出值。

    返回 (值, 是否真的结束了)。结束 = 协程跑完并且产出也取干净了。
    """
    while True:
        if 对.还有产出():
            值 = 对.产出们[对.已取]
            对.已取 += 1
            return 值, False
        if 对.完成:
            return None, True
        对.停住.clear()
        对.复活.set()
        if not 对.停住.wait(超时):
            raise RuntimeError(
                f"协程「{对.函数名}」{超时} 秒没产出也没跑完")


def 执行产出(I, 节点, 值):
    """`产出 值`：把值交给等在外面的人，然后把这条协程挂起（真 yield）。"""
    对 = getattr(当前协程, "任务", None)
    if 对 is None:
        _错(I, 节点, "`产出` 只能在协程里面用（普通函数里没人接得住这个值）",
            "先 协 = 并发.协程(干活)，在干活里写 产出 1")
    对.产出们.append(值)
    对.步数 += 1
    # 顺序不能反：先清上一轮的「叫醒」，再喊「我产出完了」。
    # 反过来的话，消费者可能在 set 之后、clear 之前醒来取走值、又叫了一次醒，
    # 紧接的 clear 会把这声叫醒擦掉，然后 wait 永久阻塞——整条协程死在那儿。
    对.复活.clear()
    对.停住.set()                    # 我产出完了
    对.复活.wait()                   # 等调度器叫我继续
    return 值


def _要协程(I, 节点, 对象):
    if not isinstance(对象, 协程对象):
        _错(I, 节点,
            f"这里要一个协程（`并发.协程(…)` 的返回值），这里是「{类型名(对象)}」",
            "先 协 = 并发.协程(干活)，再 并发.跑([协])")
    return 对象


def _要线程(I, 节点, 对象):
    if not isinstance(对象, 线程对象):
        _错(I, 节点,
            f"这里要一条线程（`并发.开(…)` 的返回值），这里是「{类型名(对象)}」",
            "先 甲 = 并发.开(干活)，再 并发.等(甲)")
    return 对象


def _要锁(I, 节点, 对象):
    if not isinstance(对象, 锁对象):
        _错(I, 节点,
            f"这里要一把锁（`并发.锁()` 的返回值），这里是「{类型名(对象)}」",
            "先 锁 = 并发.锁()，再 并发.加锁(锁)")
    return 对象


def _模块并发(I):
    def 开(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 2, "开")
        函数 = 参[0]
        参数 = 参[1] if len(参) > 1 else []
        if not isinstance(参数, list):
            _错(I2, 节点, "`开` 的第二个参数要列表（传给函数的参数）",
                "比如 并发.开(干活, [1，2])")
        名 = getattr(函数, "名", None) or getattr(函数, "名字", None) or "匿名"

        from .运行时 import 解释器
        子 = 解释器(文件=I2.文件, 输出流=I2.输出流, 错误流=I2.错误流,
                    程序参数=list(I2.程序参数 or []))
        子.全局 = I2.全局            # 共用全局变量
        子.行列表 = I2.行列表
        子.提示 = I2.提示

        def 跑():
            try:
                对.结果 = 子.调用值(函数, list(参数), {}, 节点)
            except BaseException as e:   # 连 用户抛出 / 幼雅错误 一起接住
                对.异常 = e

        对 = 线程对象(str(名), None)
        对.线程 = threading.Thread(target=跑, name=f"幼雅-{名}", daemon=True)
        对.线程.start()
        return 对

    def 等(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "等")
        对 = _要线程(I2, 节点, 参[0])
        if 对.线程 is threading.current_thread():
            _错(I2, 节点, "一条线程不能等它自己",
                "`并发.等` 放在主线程里调，别写在线程自己的函数里")
        if 对.线程 is not None:
            对.线程.join()
        if 对.异常 is not None:
            e = 对.异常
            对.异常 = None
            raise e
        return 对.结果

    def 都等(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "都等")
        组 = 参[0]
        if not isinstance(组, list):
            _错(I2, 节点, "`都等` 要一个线程列表",
                "比如 并发.都等([甲，乙])")
        结果 = []
        for 项 in 组:
            结果.append(等(I2, [项], 标, 节点))
        return 结果

    def 锁(I2, 参, 标, 节点):
        return 锁对象()

    def 加锁(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 2, "加锁")
        对 = _要锁(I2, 节点, 参[0])
        等多久 = 参[1] if len(参) > 1 else -1
        if 等多久 < 0:
            对.锁.acquire()
        else:
            if not 对.锁.acquire(timeout=float(等多久)):
                _错(I2, 节点, f"等锁超时了（等了 {等多久} 秒）",
                    "别的线程一直没解锁，检查是不是漏了 `并发.解锁(锁)`")
        return 空()

    def 解锁(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "解锁")
        对 = _要锁(I2, 节点, 参[0])
        try:
            对.锁.release()
        except RuntimeError:
            _错(I2, 节点, "这把锁没被锁上，不用解锁",
                "只有 `并发.加锁` 过的锁才需要 `并发.解锁`")
        return 空()

    def 持锁(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 2, "持锁")
        对 = _要锁(I2, 节点, 参[0])
        函数 = 参[1]
        对.锁.acquire()
        try:
            return I2.调用值(函数, [], {}, 节点)
        finally:
            对.锁.release()

    def 睡(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "睡")
        秒 = 参[0]
        if not isinstance(秒, (int, float)) or isinstance(秒, bool):
            _错(I2, 节点, f"`睡` 要一个数字（秒），这里是「{类型名(秒)}」",
                "比如 并发.睡(0.5)")
        _time.sleep(float(秒))
        return 空()

    def 线程名(I2, 参, 标, 节点):
        return threading.current_thread().name

    # ------------------------------------------------------------ 协程（0.11.0）
    def 协程(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 2, "协程")
        函数 = 参[0]
        参数 = 参[1] if len(参) > 1 else []
        if not isinstance(参数, list):
            _错(I2, 节点, "`协程` 的第二个参数要列表（传给函数的参数）",
                "比如 并发.协程(干活, [1，2])")
        名 = getattr(函数, "名", None) or getattr(函数, "名字", None) or "匿名"

        from .运行时 import 解释器
        子 = 解释器(文件=I2.文件, 输出流=I2.输出流, 错误流=I2.错误流,
                    程序参数=list(I2.程序参数 or []))
        子.全局 = I2.全局
        子.行列表 = I2.行列表
        子.提示 = I2.提示
        对 = 协程对象(str(名))

        def 跑():
            对.复活.wait()               # 等第一次被唤醒才动
            当前协程.任务 = 对
            try:
                对.结果 = 子.调用值(函数, list(参数), {}, 节点)
            except BaseException as e:
                对.异常 = e
            finally:
                对.完成 = True
                对.停住.set()            # 告诉调度器：我结束了

        对.线程 = threading.Thread(target=跑, name=f"幼雅协程-{名}", daemon=True)
        对.线程.start()
        return 对

    def 让出(I2, 参, 标, 节点):
        对 = getattr(当前协程, "任务", None)
        if 对 is None:
            _错(I2, 节点, "`让出` 只能在协程里面用（普通代码里没东西可让）",
                "先 协 = 并发.协程(干活)，在干活里写 并发.让出()")
        对.步数 += 1
        对.复活.clear()                  # 同上：先清叫醒，再喊「我让出了」
        对.停住.set()                    # 我让出了
        对.复活.wait()                   # 等调度器叫我
        return 空()

    def 唤醒(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 2, "唤醒")
        对 = _要协程(I2, 节点, 参[0])
        秒 = 参[1] if len(参) > 1 else 5
        对.停住.clear()
        对.复活.set()
        if not 对.停住.wait(float(秒)):
            _错(I2, 节点,
                f"协程「{对.函数名}」{秒} 秒没让出（`并发.让出`）也没跑完",
                "协程里要 并发.让出()，否则它会一直占着不放")
        if 对.异常 is not None:
            e = 对.异常
            对.异常 = None
            raise e
        return 对.结果 if 对.完成 else 空()

    def 跑(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 2, "跑")
        组 = 参[0]
        if not isinstance(组, list):
            _错(I2, 节点, "`跑` 要一个协程列表", "比如 并发.跑([甲，乙])")
        每步 = 参[1] if len(参) > 1 else 5
        组 = [_要协程(I2, 节点, x) for x in 组]
        while True:
            活 = [x for x in 组 if not x.完成]
            if not 活:
                break
            for x in 活:
                x.停住.clear()
                x.复活.set()
                if not x.停住.wait(float(每步)):
                    _错(I2, 节点,
                        f"协程「{x.函数名}」{每步} 秒没让出（`并发.让出`）也没跑完",
                        "协程里要 并发.让出()，否则它会一直占着不放")
        结果 = []
        for x in 组:
            if x.异常 is not None:
                e = x.异常
                x.异常 = None
                raise e
            结果.append(x.结果)
        return 结果

    def 完成(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "完成")
        return bool(_要协程(I2, 节点, 参[0]).完成)

    def 结果(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "结果")
        对 = _要协程(I2, 节点, 参[0])
        次 = 0
        while not 对.完成 and 次 < 100000:
            对.停住.clear()
            对.复活.set()
            if not 对.停住.wait(30):
                break
            次 += 1
        if 对.异常 is not None:
            e = 对.异常
            对.异常 = None
            raise e
        return 对.结果

    def 下一个(I2, 参, 标, 节点):
        """真 yield 的另一半：推进协程，直到它 `产出` 一个值（或跑完）。"""
        _个(I2, 节点, 参, 1, 1, "下一个")
        对 = _要协程(I2, 节点, 参[0])
        try:
            值, 结束 = 取下一个(对)
        except RuntimeError as e:
            _错(I2, 节点, str(e), "协程里要写 `产出 值`，否则它一直占着不放")
        if 结束:
            if 对.异常 is not None:
                e = 对.异常
                对.异常 = None
                raise e
            return 空()
        return 值

    def 已完(I2, 参, 标, 节点):
        """问一句「还有没有下一个」：有 → 假，没了 → 真。

        它是「看一眼」，不会把值吃掉：协程还挂着、手上又没现成的值，
        就先把它推到下一个 `产出` 或推到跑完，然后再回答。
        所以循环里可以放心先问再取：

            循环 真：
                如果 并发.已完（协）：跳出
                显示 并发.下一个（协）
        """
        _个(I2, 节点, 参, 1, 1, "已完")
        对 = _要协程(I2, 节点, 参[0])
        try:
            有 = 有待取(对)
        except RuntimeError as e:
            _错(I2, 节点, str(e), "协程里要写 `产出 值`，否则它一直占着不放")
        if not 有 and 对.异常 is not None:
            e = 对.异常
            对.异常 = None
            raise e
        return not 有

    def 核数(I2=None, 参=None, 标=None, 节点=None):
        return os.cpu_count() or 1

    def 新建锁(I2=None, 参=None, 标=None, 节点=None):
        return 锁对象()

    def 释放锁(I2=None, 参=None, 标=None, 节点=None):
        return None

    def 试锁(I2=None, 参=None, 标=None, 节点=None):
        锁 = 参[0] if 参 else None
        if not isinstance(锁, 锁对象):
            return False
        return 锁.锁.acquire(blocking=False)

    return 模块("并发", {
        "核数": 内置函数("核数", 核数),
        "新建锁": 内置函数("新建锁", 新建锁),
        "释放锁": 内置函数("释放锁", 释放锁),
        "试锁": 内置函数("试锁", 试锁),
        "开": 内置函数("开", 开),
        "等": 内置函数("等", 等),
        "都等": 内置函数("都等", 都等),
        "锁": 内置函数("锁", 锁),
        "加锁": 内置函数("加锁", 加锁),
        "解锁": 内置函数("解锁", 解锁),
        "持锁": 内置函数("持锁", 持锁),
        "睡": 内置函数("睡", 睡),
        "线程名": 内置函数("线程名", 线程名),
        "协程": 内置函数("协程", 协程),
        "让出": 内置函数("让出", 让出),
        "唤醒": 内置函数("唤醒", 唤醒),
        "跑": 内置函数("跑", 跑),
        "完成": 内置函数("完成", 完成),
        "结果": 内置函数("结果", 结果),
        "下一个": 内置函数("下一个", 下一个),
        "已完": 内置函数("已完", 已完),
    })


def 空():
    return None
