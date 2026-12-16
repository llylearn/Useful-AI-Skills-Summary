# -*- coding: utf-8 -*-
"""seal_linkage 纯函数断言（不联网）。

用法: python test_seal_linkage.py（在 pipeline 目录运行）
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import seal_linkage as L  # noqa: E402

check_names = [(code, name) for code, name in L.OLD_DRAGONS]
assert check_names == [("002242", "九阳股份"), ("002086", "东方海洋")], check_names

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

# 1b 主脚本缓存格式同样解析
minute_rows = [{"time": "09:30:00", "price_raw": 10000},
               {"time": "09:31:00", "price_raw": 10100},
               {"time": "25:00:00", "price_raw": 9000}]
check("rows_to_series 只保留交易分钟且转为浮点价",
      L.rows_to_series(minute_rows) == [("09:30", 10.0), ("09:31", 10.1)])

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

# 6 骤跌: 2 分钟跌幅 <=-3% 才算
rows4 = ["0948 10.00 1 1", "0949 10.00 1 1", "0950 9.69 1 1", "0951 9.69 1 1"]
drop = L.drop_after(L.parse_series(rows4), "09:49")
check("drop_after 捕捉 2 分钟 <=-3%",
      drop is not None and drop[0] == "09:49" and drop[1] <= -3.0)
check("drop_after 不足 -3% 返回 None",
      L.drop_after(L.parse_series(rows3), "09:49") is None)

# 7 涨停幅度档反推（用于跌停价）
check("limit_pct_grid 主板 10%", abs(L.limit_pct_grid(11000, 10.0) - 0.10) < 1e-9)
check("limit_pct_grid 创业/科创 20%", abs(L.limit_pct_grid(12000, 10.0) - 0.20) < 1e-9)
check("limit_pct_grid ST 5%", abs(L.limit_pct_grid(10500, 10.0) - 0.05) < 1e-9)
check("limit_pct_grid 缺昨收返回 None", L.limit_pct_grid(11000, None) is None)

# 8 跌停锚点: 分钟末首次到跌停价
ser_ld = [("09:30", 10.0), ("09:31", 9.20), ("09:32", 9.00), ("09:33", 9.00)]
check("first_limit_down 取首次到跌停价的分钟",
      L.first_limit_down(ser_ld, 9.0) == "09:32")
check("first_limit_down 未到跌停价返回 None",
      L.first_limit_down(ser_ld, 8.5) is None)

# 8b 无涨停价时按代码板块规则兜底幅度档（老龙/历史高标不在池子里）
check("limit_pct_by_code 主板 10%", abs(L.limit_pct_by_code("002242", "九阳股份") - 0.10) < 1e-9)
check("limit_pct_by_code 创业板 20%", abs(L.limit_pct_by_code("300892", "某股") - 0.20) < 1e-9)
check("limit_pct_by_code 科创板 20%", abs(L.limit_pct_by_code("688981", "某股") - 0.20) < 1e-9)
check("limit_pct_by_code 北交所 30%", abs(L.limit_pct_by_code("830799", "某股") - 0.30) < 1e-9)
check("limit_pct_by_code ST 5%", abs(L.limit_pct_by_code("600530", "ST某某") - 0.05) < 1e-9)

# 9 翻绿锚点取「最后一次由红转绿」
ser_flip = [("09:30", 10.10), ("09:31", 9.95), ("09:32", 10.05), ("09:33", 9.98)]
greens9 = L.green_crossings(ser_flip, 10.0)
check("green_crossings 多次翻绿全部记录", greens9 == ["09:31", "09:33"])
check("翻绿锚点取最后一次", (greens9[-1] if greens9 else None) == "09:33")

print()
print("failures:", len(fails))
sys.exit(1 if fails else 0)
