#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""收盘后一键更新: A股市场情绪看板数据刷新 + 当日封板时间线 Excel。

由 cron 以 no_agent 模式调用(包裹脚本 post_close_update.sh):
  - stdout 非空 → 原样记录/投递
  - 出错 → 非零退出, cron 会报错, 不会静默失败
用途: 替代原来 LLM 驱动的同名任务(2026-09-09/09-10/09-12 多次卡在 600s idle 超时)。
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

BASE = "http://127.0.0.1:8080"
PLIST = os.path.expanduser("~/Library/LaunchAgents/com.limou.market-sentiment.plist")
TIMELINE = os.path.expanduser("~/.hermes/scripts/zt_timeline_excel.py")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"


def http(url, method="GET", timeout=30):
    req = urllib.request.Request(url, method=method, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8")


def ensure_service():
    """看板服务不在就 launchctl bootstrap 拉起来, 最多试 3 轮。"""
    for i in range(3):
        try:
            http(BASE + "/", timeout=5)
            return True
        except Exception:
            pass
        if i == 0:
            subprocess.run(["launchctl", "bootstrap", "gui/501", PLIST], capture_output=True)
        time.sleep(5)
    return False


def summarize_xlsx(path):
    out = []
    try:
        from openpyxl import load_workbook
    except Exception:
        return out
    try:
        wb = load_workbook(path, read_only=True)
        ws = wb[wb.sheetnames[0]]
        cnt = {"封板": 0, "炸板": 0, "回封": 0, "漏单": 0}
        stocks, top = 0, []
        for row in ws.iter_rows(min_row=2, values_only=True):
            name = row[0]
            if not name or str(name).startswith("—"):
                continue
            stocks += 1
            if not top:  # 首行即连板最高的股票(时间线已按板位降序)
                top.append(str(name))
            for v in row:
                if isinstance(v, str):
                    for k in ("回封", "封板", "炸板", "漏单"):
                        if k in v:
                            cnt[k] += 1
                            break
        out.append("  共 %d 只 | 封板 %d | 炸板 %d | 回封 %d | 漏单 %d" % (
            stocks, cnt["封板"], cnt["炸板"], cnt["回封"], cnt["漏单"]))
        if top:
            out.append("  最高板: %s" % top[0])
        out.append("  sheets: %s" % ", ".join(wb.sheetnames))
    except Exception as e:
        out.append("  (xlsx 读回失败: %s)" % e)
    return out


def main():
    lines = []

    # 1) 情绪看板
    if not ensure_service():
        print("❌ 市场情绪看板(127.0.0.1:8080)起不来: 已尝试 launchctl bootstrap 仍无响应", file=sys.stderr)
        return 2
    try:
        d = json.loads(http(BASE + "/api/refresh", method="POST", timeout=300))["data"]
        lines.append("【市场情绪看板】已刷新")
        lines.append("  交易日 %s | 涨停 %s | 跌停 %s | 炸板 %s | 炸板率 %s%% | 昨日涨停今日表现 %s%%" % (
            d.get("trade_date"), d.get("limit_up"), d.get("limit_down"),
            d.get("broken_board"), d.get("broken_rate"), d.get("prev_up_avg")))
    except Exception as e:
        lines.append("【市场情绪看板】❌ 刷新失败: %s" % e)

    # 2) 封板时间线(默认当天; 休市日脚本自己会退 1 并提示非交易日)
    try:
        p = subprocess.run([sys.executable, TIMELINE], capture_output=True, text=True, timeout=900)
    except subprocess.TimeoutExpired:
        print("❌ 封板时间线脚本超时(>15分钟)", file=sys.stderr)
        print("\n".join(lines))
        return 1
    out, err = (p.stdout or "").strip(), (p.stderr or "").strip()
    m = re.search(r"已生成 (\S+\.xlsx)", out)
    if m:
        path = m.group(1)
        lines.append("【封板时间线】已生成")
        lines.append("  %s" % path)
        lines.append("  %s" % out.split("已生成", 1)[1].strip())
        lines += summarize_xlsx(path)
    elif "非交易日" in err or "均为空" in err:
        lines.append("【封板时间线】今日非交易日, 未生成")
    else:
        print("❌ 封板时间线生成失败: %s" % (err or out or "未知错误"), file=sys.stderr)
        print("\n".join(lines))
        return 1

    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
