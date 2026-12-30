# -*- coding: utf-8 -*-
"""幼雅 · 数据库（SQLite）

只有六个词，够写完整应用：

    库 = 数据库.打开("数据.db")
    数据库.执行(库, "create table 记账(编号 integer primary key autoincrement, 说明 text)")
    数据库.执行(库, "insert into 记账(说明) values(?)", ["午饭"])
    数据库.查询(库, "select * from 记账")

- 有参数的 SQL 用 `?` 占位，参数放列表里（防注入，别自己拼字符串）。
- 查询拿到的是「列表<字典>」，键就是列名，拿来直接 `行["说明"]`。
- `数据库.关闭(库)` 会自动提交，不用记 commit。

0.11.0 加了**语句缓存**：同一条 SQL 第二次起直接复用编译好的语句和游标，
循环里插一万行也不会反复解析 SQL。`数据库.缓存信息(库)` 能看到省了多少活。
"""

import sqlite3
import threading

from .值 import 内置函数, 模块, 类型名
from .内置 import _错, _个


缓存上限 = 512


class 库对象:
    """一个数据库句柄：包着 sqlite3 连接，外加一张「SQL → 游标」缓存。"""

    def __init__(self, 连接):
        self.连接 = 连接
        self.缓存 = {}
        self.命中 = 0
        self.未中 = 0
        self.锁 = threading.RLock()

    def 游标(self, sql):
        c = self.缓存.get(sql)
        if c is not None:
            self.命中 += 1
            return c
        self.未中 += 1
        if len(self.缓存) >= 缓存上限:
            # 拼 SQL 的程序一定会把缓存撑大，撑到上限就丢掉最旧的一条，不封顶迟早吃满内存
            self.缓存.pop(next(iter(self.缓存)), None)
        c = self.连接.cursor()
        self.缓存[sql] = c
        return c

    def __repr__(self):
        return "<数据库>"

    def 关闭(self):
        """`使用 库 = 数据库.打开(…)：` 出块时自动调；等价 数据库.关闭(库)。"""
        try:
            self.连接.commit()
        except sqlite3.Error:
            pass
        self.缓存.clear()
        self.连接.close()


def _要库(I, 节点, 对象):
    if not isinstance(对象, 库对象):
        _错(I, 节点,
            f"这里要一个数据库（`数据库.打开(…)` 的返回值），这里是「{类型名(对象)}」",
            "先 库 = 数据库.打开(\"数据.db\")")
    return 对象


def _参数(I, 节点, 参):
    if len(参) > 2 and 参[2] is not None:
        表 = 参[2]
        if not isinstance(表, list):
            _错(I, 节点, "SQL 参数要放一个列表里",
                "比如 数据库.执行(库, \"insert into 表 values(?)\", [1])")
        return list(表)
    return []


def _模块数据库(I):
    def 打开(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "打开")
        路径 = 参[0]
        if not isinstance(路径, str):
            _错(I2, 节点, f"`打开` 要文件路径（文本），这里是「{类型名(路径)}」",
                "比如 数据库.打开(\"数据.db\")")
        try:
            return 库对象(sqlite3.connect(路径, cached_statements=512))
        except sqlite3.Error as e:
            _错(I2, 节点, f"数据库打不开：{e}",
                "检查路径里有没有不该出现的字符，或者文件是不是被别的程序占了")

    def 内存(I2, 参, 标, 节点):
        return 库对象(sqlite3.connect(":memory:", cached_statements=512))

    def 执行(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 3, "执行")
        库 = _要库(I2, 节点, 参[0])
        sql = 参[1]
        if not isinstance(sql, str):
            _错(I2, 节点, "第二条要是 SQL 文本")
        参数 = _参数(I2, 节点, 参)
        try:
            with 库.锁:
                游 = 库.游标(sql)
                游.execute(sql, 参数)
                行数 = 游.rowcount
            return 行数 if 行数 is not None and 行数 >= 0 else 0
        except sqlite3.Error as e:
            _错(I2, 节点, f"SQL 出错：{e}", f"出错的语句：{sql}")

    def 查询(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 3, "查询")
        库 = _要库(I2, 节点, 参[0])
        sql = 参[1]
        if not isinstance(sql, str):
            _错(I2, 节点, "第二条要是 SQL 文本")
        参数 = _参数(I2, 节点, 参)
        try:
            with 库.锁:
                库.连接.row_factory = sqlite3.Row
                游 = 库.游标(sql)
                游.execute(sql, 参数)
                行们 = [{k: 行[k] for k in 行.keys()} for 行 in 游.fetchall()]
            return 行们
        except sqlite3.Error as e:
            _错(I2, 节点, f"SQL 出错：{e}", f"出错的语句：{sql}")
        finally:
            库.连接.row_factory = None

    def 一行(I2, 参, 标, 节点):
        行们 = 查询(I2, 参, 标, 节点)
        return 行们[0] if 行们 else None

    def 值(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 2, 3, "值")
        库 = _要库(I2, 节点, 参[0])
        try:
            with 库.锁:
                游 = 库.游标(参[1])
                游.execute(参[1], _参数(I2, 节点, 参))
                行 = 游.fetchone()
            return 行[0] if 行 is not None else None
        except sqlite3.Error as e:
            _错(I2, 节点, f"SQL 出错：{e}", f"出错的语句：{参[1]}")

    def 插入号(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "插入号")
        库 = _要库(I2, 节点, 参[0])
        return 库.连接.execute("select last_insert_rowid()").fetchone()[0]

    def 提交(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "提交")
        _要库(I2, 节点, 参[0]).连接.commit()
        return None

    def 缓存信息(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "缓存信息")
        库 = _要库(I2, 节点, 参[0])
        return {"语句数": len(库.缓存), "命中": 库.命中, "未中": 库.未中}

    def 清缓存(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "清缓存")
        库 = _要库(I2, 节点, 参[0])
        with 库.锁:
            库.缓存.clear()
        库.命中 = 0
        库.未中 = 0
        return None

    def 关闭(I2, 参, 标, 节点):
        _个(I2, 节点, 参, 1, 1, "关闭")
        库 = 参[0]
        if 库 is None:
            return None
        if not isinstance(库, 库对象):
            _错(I2, 节点, "`关闭` 要一个数据库")
        try:
            库.连接.commit()
        except sqlite3.Error:
            pass
        库.缓存.clear()
        库.连接.close()
        return None

    return 模块("数据库", {
        "打开": 内置函数("打开", 打开),
        "内存": 内置函数("内存", 内存),
        "执行": 内置函数("执行", 执行),
        "查询": 内置函数("查询", 查询),
        "一行": 内置函数("一行", 一行),
        "值": 内置函数("值", 值),
        "插入号": 内置函数("插入号", 插入号),
        "提交": 内置函数("提交", 提交),
        "缓存信息": 内置函数("缓存信息", 缓存信息),
        "清缓存": 内置函数("清缓存", 清缓存),
        "关闭": 内置函数("关闭", 关闭),
    })
