#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""zt_linkage 纯函数断言（不联网）。

用法: python3 test_linkage.py
优先在脚本同目录找 zt_linkage.py（汇总包布局），找不到再退回 ~/.hermes/scripts（本机布局）。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for _cand in (HERE, os.path.expanduser("~/.hermes/scripts")):
    if os.path.isfile(os.path.join(_cand, "zt_linkage.py")):
        sys.path.insert(0, _cand)
        break
import zt_linkage as L  # noqa: E402

fails = []


def check(name, cond):
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


# 1 分时解析: 非法行丢弃, 只留交易分钟, 按时间排序
rows = ["0930 10.00 100 1000", "0931 10.10 200 2000", "1129 10.20 300 3000",
        "bad row", "0932 10.05 400 4000"]
series = L.parse_series(rows)
check("parse_series 只保留交易分钟且按时间排序",
      [t for t, _ in series] == ["09:30", "09:31", "09:32", "11:29"])

# 2 红绿穿越: 以昨收 10.00 为界
ser = [("09:30", 9.90), ("09:31", 10.10), ("09:32", 9.95), ("09:33", 10.05)]
check("red_crossings 记录每次由绿转红", L.red_crossings(ser, 10.0) == ["09:31", "09:33"])
check("green_crossings 记录每次由红转绿", L.green_crossings(ser, 10.0) == ["09:32"])
check("昨收缺失时不出信号", L.red_crossings(ser, None) == [])

# 3 2 分钟窗口（含锚点, 按交易分钟而不是墙钟）
check("窗口含锚点与 T+2", L._in_window("09:49", "09:49") and L._in_window("09:49", "09:51"))
check("T+3 不在窗口", not L._in_window("09:49", "09:52"))
check("午休按交易分钟连续(11:29+2=13:00)", L._in_window("11:29", "13:00"))
check("午休后 T+3 仍出窗", not L._in_window("11:29", "13:01"))

# 4 骤拉: 2 分钟涨幅 >=3% 才算
rows2 = ["0948 10.00 1 1", "0949 10.00 1 1", "0950 10.31 1 1", "0951 10.31 1 1"]
surge = L.surge_after(L.parse_series(rows2), "09:49")
check("surge_after 捕捉 2 分钟 >=3%",
      surge is not None and surge[0] == "09:49" and surge[1] >= 3.0)

rows3 = ["0948 10.00 1 1", "0949 10.00 1 1", "0950 10.10 1 1", "0951 10.10 1 1"]
check("surge_after 不足 3% 返回 None",
      L.surge_after(L.parse_series(rows3), "09:49") is None)

# 5 历史高标: 取连板最高, 同高取最近日期, 排除今日仍在涨停池的
pools = [
    ("20261205", [{"c": "000001", "n": "甲", "lbc": 4}, {"c": "000002", "n": "乙", "lbc": 2}]),
    ("20261204", [{"c": "000003", "n": "丙", "lbc": 4}, {"c": "000004", "n": "丁", "lbc": 5}]),
]
pick = L.pick_history(pools, set())
check("pick_history 取最高连板", pick and pick["code"] == "000004" and pick["lb"] == 5)
pick2 = L.pick_history(pools, {"000004"})
check("pick_history 同高取最近日期", pick2 and pick2["code"] == "000001" and pick2["date"] == "20261205")
pick3 = L.pick_history(pools, {"000004", "000003"})
check("pick_history 排除今日涨停股", pick3 and pick3["code"] == "000001")

print()
print("failures:", len(fails))
sys.exit(1 if fails else 0)
