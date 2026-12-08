#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""最高板 / 历史高标联动 —— 封板时间线的第二个 sheet

口径（2026-12-08 与用户确认）：
- 观察窗口：锚点分钟后 2 分钟（含锚点分钟，即 T、T+1、T+2）
- 今日最高板：今日涨停池里连板数（lbc）最高者；若它当日没有炸板，
  保留空块并注明「全天未炸板」，不硬凑锚点
- 历史高标：最近 10 个交易日里连板数最高的股票（且已不在今日涨停池），
  取其今日「翻红」分钟作锚点 = 最后一次由绿转红（首次翻红时间另行注明）
- 骤然拉升：锚点后 2 分钟内，连续 1~2 分钟涨幅≥3%，且该股当日随后上板
- 由红转绿：锚点后 2 分钟内价格跌破昨收，且该股随后炸板
"""
import datetime
import gzip
import json
import re
import time
import urllib.request

from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
REF = "https://quote.eastmoney.com/"
MINUTE = "https://ifzq.gtimg.cn/appstock/app/minute/query?code={code}"
PUSH2EX = ("https://push2ex.eastmoney.com/getTopic{pool}Pool?ut=7eea3edcaed734bea9cbfc24409ed989"
           "&dpt=wz.ztzt&Pageindex=0&pagesize=600&sort=fbt%3Aasc&date={date}")
SINA_KLINE = ("https://quotes.sina.cn/cn/api/jsonp_v2.php/var%20_=/CN_MarketDataService."
              "getKLineData?symbol={symbol}&scale={scale}&ma=no&datalen={n}")

WINDOW = 2          # 锚点后观察窗口（分钟）
SURGE_PCT = 3.0     # 骤然拉升阈值（%）
HISTORY_DAYS = 10   # 往回找历史高标的交易日数
UP_TYPES = ("封板", "回封")


# ---------------------------------------------------------------- 基础工具
def fetch(url, referer=None, retries=3):
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Referer": referer or REF, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=20) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return raw.decode("utf-8", "replace")
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(0.8 + i)
    raise last


def to_qq_code(code):
    if code.startswith(("6", "9")):
        return "sh" + code
    if code.startswith(("8", "4", "92")):
        return "bj" + code
    return "sz" + code


def _build_trade_minutes():
    res = ["09:25"]
    for t in range(9 * 60 + 30, 11 * 60 + 31):
        res.append(f"{t // 60:02d}:{t % 60:02d}")
    for t in range(13 * 60, 15 * 60 + 1):
        res.append(f"{t // 60:02d}:{t % 60:02d}")
    return res


TRADE_MINUTES = _build_trade_minutes()
TRADE_INDEX = {m: i for i, m in enumerate(TRADE_MINUTES)}


def parse_series(rows):
    """['0930 23.50 33843 79531050.00', ...] -> [('09:30', 23.5), ...]"""
    out = []
    for row in rows or []:
        parts = str(row).split()
        if len(parts) < 2:
            continue
        t = parts[0]
        if len(t) != 4 or not t.isdigit():
            continue
        hhmm = f"{t[:2]}:{t[2:]}"
        if hhmm not in TRADE_INDEX:
            continue
        try:
            px = float(parts[1])
        except ValueError:
            continue
        if px > 0:
            out.append((hhmm, px))
    out.sort(key=lambda x: TRADE_INDEX[x[0]])
    return out


def qq_minute(code):
    """腾讯分时（仅当日），返回 (rows, 昨收)"""
    qcode = to_qq_code(code)
    txt = fetch(MINUTE.format(code=qcode), referer="https://gu.qq.com/")
    node = json.loads(txt)["data"][qcode]
    rows = node["data"]["data"]
    prev = None
    qt = (node.get("qt") or {}).get(qcode) or []
    if len(qt) > 4:
        try:
            prev = float(qt[4])
        except (TypeError, ValueError):
            prev = None
    return rows, prev


def sina_minute(code, date):
    """新浪 1 分钟 K（支持历史日），转成腾讯分时行格式"""
    sym = to_qq_code(code)
    txt = fetch(SINA_KLINE.format(symbol=sym, scale=1, n=600),
                referer="https://finance.sina.com.cn/")
    match = re.search(r"\((\[.*\])\)", txt)
    data = json.loads(match.group(1)) if match else []
    prefix = f"{date[:4]}-{date[4:6]}-{date[6:]}"
    rows = []
    for bar in data:
        day = bar.get("day", "")
        if not day.startswith(prefix):
            continue
        rows.append(f"{day[11:13]}{day[14:16]} {bar['close']} 0 0")
    return rows


def sina_prev_close(code, date):
    """目标交易日的昨收（新浪日 K 的上一根）"""
    sym = to_qq_code(code)
    txt = fetch(SINA_KLINE.format(symbol=sym, scale=240, n=40),
                referer="https://finance.sina.com.cn/")
    match = re.search(r"\((\[.*\])\)", txt)
    bars = json.loads(match.group(1)) if match else []
    prefix = f"{date[:4]}-{date[4:6]}-{date[6:]}"
    for i, bar in enumerate(bars):
        if bar.get("day", "").startswith(prefix) and i > 0:
            try:
                return float(bars[i - 1]["close"])
            except (TypeError, ValueError):
                return None
    return None


# ---------------------------------------------------------------- 锚点识别
def red_crossings(series, prev_close):
    """由绿转红的分钟（price 从 <=昨收 到 >昨收）"""
    if prev_close is None or not series:
        return []
    res, prev_up = [], None
    for t, px in series:
        up = px > prev_close
        if prev_up is not None and up and not prev_up:
            res.append(t)
        prev_up = up
    return res


def green_crossings(series, prev_close):
    """由红转绿的分钟（price 从 >=昨收 到 <昨收）"""
    if prev_close is None or not series:
        return []
    res, prev_up = [], None
    for t, px in series:
        up = px > prev_close
        if prev_up is not None and (not up) and prev_up:
            res.append(t)
        prev_up = up
    return res


def _in_window(anchor, when):
    a, w = TRADE_INDEX.get(anchor), TRADE_INDEX.get(when)
    if a is None or w is None:
        return False
    return a <= w <= a + WINDOW


def surge_after(series, anchor):
    """锚点后 2 分钟内最快的连续 1~2 分钟涨幅，>=3% 才返回
    返回 (起始分钟, 涨幅%, 结束分钟) 或 None"""
    a = TRADE_INDEX.get(anchor)
    if a is None or len(series) < 2:
        return None
    pmap = dict(series)
    best = None
    for start in range(a, min(a + WINDOW, len(TRADE_MINUTES) - 1) + 1):
        for span in (1, 2):
            end = start + span
            if end >= len(TRADE_MINUTES):
                continue
            t0, t1 = TRADE_MINUTES[start], TRADE_MINUTES[end]
            p0, p1 = pmap.get(t0), pmap.get(t1)
            if not p0 or not p1:
                continue
            gain = (p1 - p0) / p0 * 100.0
            if best is None or gain > best[1]:
                best = (t0, gain, t1)
    if best and best[1] >= SURGE_PCT:
        return best
    return None


# ---------------------------------------------------------------- 历史高标
def load_recent_pools(date_str, days=HISTORY_DAYS):
    """往回取最近 days 个交易日的涨停池 [(YYYYMMDD, pool_rows), ...]（最近的在前）"""
    cursor = datetime.datetime.strptime(date_str, "%Y%m%d").date()
    probes, pools = 0, []
    while len(pools) < days and probes < days * 3:
        cursor -= datetime.timedelta(days=1)
        probes += 1
        if cursor.weekday() >= 5:
            continue
        ds = cursor.strftime("%Y%m%d")
        try:
            data = json.loads(fetch(PUSH2EX.format(pool="ZT", date=ds)))["data"] or {}
        except Exception:  # noqa: BLE001
            continue
        # 注意: 该接口的 qdate 恒为「最近交易日」, 不能用它判断 ds 是否为交易日;
        # 请求历史日期时会返回该日池子, 只有停牌/休市才可能为空, 空池直接跳过
        rows = data.get("pool") or []
        if rows:
            pools.append((ds, rows))
    return pools


def pick_history(pools, exclude_codes):
    """最近 days 个交易日里连板数最高的股票（排除今日仍封住的）"""
    best = None
    for ds, rows in pools:
        for row in rows:
            code = row.get("c")
            lb = int(row.get("lbc") or 1)
            if code in exclude_codes or lb <= 1:
                continue
            if best is None or lb > best["lb"] or (lb == best["lb"] and ds > best["date"]):
                best = {"date": ds, "code": code, "name": row.get("n") or code, "lb": lb}
    return best


# ---------------------------------------------------------------- 数据组装
def _event_minutes(events, types):
    out = []
    for t, typ in events or []:
        if typ in types and t in TRADE_INDEX:
            out.append((TRADE_INDEX[t], t, typ))
    return out


def collect(date_str, records, series, prev_closes, is_today=True, window=WINDOW):
    """records: [(code, name, hybk, result, events, lbc), ...]
    今日最高板按「今日冲击板位」算: 封住的用 lbc; 炸板的用 昨日连板+1,
    这样最高板当天炸板收绿时它仍是锚点, 不会被次高板顶掉。"""
    global WINDOW
    WINDOW = window
    info = {}
    for code, name, hybk, result, events, lbc in records:
        info[code] = {"name": name, "hybk": hybk, "lbc": lbc,
                      "events": events or [], "result": result}
    zt_codes = {c for c, i in info.items() if i["lbc"] > 0}

    pools = load_recent_pools(date_str)
    yest_lb = {}
    if pools:
        yest_lb = {row.get("c"): int(row.get("lbc") or 1) for row in pools[0][1]}
    for code, i in info.items():
        if i["lbc"] > 0:
            i["height"] = i["lbc"]
            i["yest"] = i["lbc"] - 1
        else:
            i["yest"] = yest_lb.get(code, 0)
            i["height"] = i["yest"] + 1

    # 一、今日最高板
    max_height = max((i["height"] for i in info.values()), default=0)
    tops = []
    for code, i in info.items():
        if i["height"] != max_height or max_height <= 0:
            continue
        breaks = [t for t, typ in i["events"] if typ == "炸板"]
        blocks = []
        for brk in breaks:
            ups, downs = [], []
            for c2, i2 in info.items():
                if c2 == code:
                    continue
                for t, typ in i2["events"]:
                    if not _in_window(brk, t):
                        continue
                    delta = TRADE_INDEX[t] - TRADE_INDEX[brk]
                    if typ in UP_TYPES:
                        ups.append((t, i2["name"], i2["height"], typ, delta))
                    elif typ == "炸板":
                        downs.append((t, i2["name"], i2["height"], typ, delta))
            ups.sort(key=lambda x: (TRADE_INDEX[x[0]], x[1]))
            downs.sort(key=lambda x: (TRADE_INDEX[x[0]], x[1]))
            blocks.append({"time": brk, "ups": ups, "downs": downs})
        tops.append({"code": code, "name": i["name"], "hybk": i["hybk"],
                     "lbc": i["lbc"], "height": i["height"], "yest": i["yest"],
                     "result": i["result"], "events": i["events"],
                     "breaks": breaks, "blocks": blocks})
    tops.sort(key=lambda x: (-x["height"], -x["lbc"], x["name"]))

    # 二、最近历史高标
    hist = pick_history(pools, zt_codes)
    hist_data = None
    if hist:
        code = hist["code"]
        if is_today:
            rows, prev = qq_minute(code)
        else:
            rows, prev = sina_minute(code, date_str), sina_prev_close(code, date_str)
        hseries = parse_series(rows)
        cross_red = red_crossings(hseries, prev)
        anchor = cross_red[-1] if cross_red else None
        ups, surges, greens = [], [], []
        if anchor:
            for c2, i2 in info.items():
                if c2 == code:
                    continue
                for t, typ in i2["events"]:
                    if typ in UP_TYPES and _in_window(anchor, t):
                        ups.append((t, i2["name"], i2["height"], typ,
                                    TRADE_INDEX[t] - TRADE_INDEX[anchor]))
                up_events = _event_minutes(i2["events"], UP_TYPES)
                surge = surge_after(series.get(c2) or [], anchor)
                if surge and up_events:
                    end_idx = TRADE_INDEX[surge[2]]
                    after = [e for e in up_events if e[0] >= end_idx]
                    if after:
                        seal = min(after, key=lambda e: e[0])
                        surges.append((surge[0], i2["name"], i2["height"], surge[1],
                                       seal[1], TRADE_INDEX[seal[1]] - TRADE_INDEX[anchor]))
                break_events = _event_minutes(i2["events"], ("炸板",))
                if break_events:
                    for gt in green_crossings(series.get(c2) or [], prev_closes.get(c2)):
                        if not _in_window(anchor, gt):
                            continue
                        gidx = TRADE_INDEX[gt]
                        after = [e for e in break_events if e[0] >= gidx]
                        if after:
                            brk = min(after, key=lambda e: e[0])
                            greens.append((gt, i2["name"], i2["height"], brk[1],
                                           TRADE_INDEX[brk[1]] - TRADE_INDEX[anchor]))
                        break
            ups.sort(key=lambda x: (TRADE_INDEX[x[0]], x[1]))
            surges.sort(key=lambda x: (x[5], x[0], x[1]))
            greens.sort(key=lambda x: (x[4], x[0], x[1]))
        prices = [p for _, p in hseries]
        close_pct = (prices[-1] - prev) / prev * 100.0 if prices and prev else None
        low_pct = (min(prices) - prev) / prev * 100.0 if prices and prev else None
        hist_data = {
            "code": code, "name": hist["name"], "lb": hist["lb"], "date": hist["date"],
            "prev_close": prev, "first_red": cross_red[0] if cross_red else None,
            "anchor": anchor, "ups": ups, "surges": surges, "greens": greens,
            "has_series": bool(hseries), "close_pct": close_pct, "low_pct": low_pct,
        }
    return {"tops": tops, "hist": hist_data, "max_height": max_height}


# ---------------------------------------------------------------- 写 sheet
THIN = Side(style="thin", color="FFD9D9D9")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def _section(ws, row, text, span=5):
    cell = ws.cell(row=row, column=1, value=text)
    cell.font = Font(bold=True, size=11, color="FF244E70")
    cell.fill = PatternFill("solid", fgColor="FFDCE9F5")
    cell.alignment = Alignment(horizontal="left", vertical="center")
    for c in range(1, span + 1):
        ws.cell(row=row, column=c).fill = PatternFill("solid", fgColor="FFDCE9F5")
        ws.cell(row=row, column=c).border = BORDER
    ws.row_dimensions[row].height = 22


def _table_header(ws, row, headers):
    for ci, h in enumerate(headers, 1):
        cell = ws.cell(row=row, column=ci, value=h)
        cell.font = Font(bold=True, color="FFFFFFFF", size=10)
        cell.fill = PatternFill("solid", fgColor="FF404040")
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = BORDER
    ws.row_dimensions[row].height = 20


def _note(ws, row, text, span=5, height=30):
    cell = ws.cell(row=row, column=1, value=text)
    cell.font = Font(size=9, color="FF748095")
    cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    for c in range(1, span + 1):
        ws.cell(row=row, column=c).border = BORDER
    if span > 1:
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=span)
    ws.row_dimensions[row].height = height


def _data_row(ws, row, cells, fill=None, font=None):
    for ci, val in enumerate(cells, 1):
        cell = ws.cell(row=row, column=ci, value=val)
        cell.font = font or Font(size=9, color="FF273444")
        cell.alignment = Alignment(horizontal="center", vertical="center",
                                   wrap_text=(ci == 4))
        cell.border = BORDER
        if fill:
            cell.fill = fill
    ws.row_dimensions[row].height = 18


def write_sheet(wb, date_dash, data):
    ws = wb.create_sheet("最高板联动", 1)
    ws.sheet_view.showGridLines = False
    for col, w in {"A": 12, "B": 18, "C": 8, "D": 40, "E": 15}.items():
        ws.column_dimensions[col].width = w

    ws.merge_cells("A1:E1")
    cell = ws.cell(row=1, column=1, value=f"最高板联动｜{date_dash}")
    cell.font = Font(bold=True, size=16, color="FF172033")
    cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 30

    ws.merge_cells("A2:E2")
    cell = ws.cell(row=2, column=1, value=(
        f"口径：锚点后 {WINDOW} 分钟内；封板=首次封板、回封=炸板后再封；"
        f"骤拉=连续 1~2 分钟涨幅≥{SURGE_PCT:.0f}%；红绿=相对昨收。"
        f"②③ 只把窗口内发生的上板/炸板计入，窗口外的单独列在备查行"))
    cell.font = Font(size=9, color="FF748095")
    cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws.row_dimensions[2].height = 30

    row = 4
    _section(ws, row, "一、今日最高板")
    row += 1

    tops = data["tops"]
    if not tops:
        _note(ws, row, "今日涨停池为空，无最高板。")
        row += 2
    for top in tops:
        first_seal = next((t for t, typ in top["events"] if typ == "封板"), None)
        if top["lbc"] > 0:
            head = f"{top['height']} 板"
            status = "收盘封住"
        else:
            head = f"冲击 {top['height']} 板（昨 {top['yest']} 板）"
            status = "收盘未封"
        _note(ws, row, f"{top['name']} {top['code']}｜{head}｜首封 {first_seal or '—'}"
                       f"｜{status}｜炸板 {len(top['breaks'])} 次", height=22)
        ws.cell(row=row, column=1).font = Font(bold=True, size=10, color="FF172033")
        row += 1
        if not top["breaks"]:
            _note(ws, row, "全天未炸板，无「炸板后 2 分钟」联动；后续交易日最高板若炸板，"
                           "这里会列出上板与炸板名单。")
            row += 1
        for block in top["blocks"]:
            uniq_up = len({x[1] for x in block["ups"]})
            _note(ws, row, f"炸板 {block['time']} 后 {WINDOW} 分钟："
                           f"上板 {len(block['ups'])} 次（{uniq_up} 只）、炸板 {len(block['downs'])} 次")
            row += 1
            _table_header(ws, row, ["时间", "股票", "板位", "动作", "距锚点(分)"])
            row += 1
            if not (block["ups"] or block["downs"]):
                _note(ws, row, "（无）")
                row += 1
            for t, name, lb, typ, delta in block["ups"]:
                _data_row(ws, row, [t, name, f"{lb}板", typ, delta],
                          fill=PatternFill("solid", fgColor="FFC00000"),
                          font=Font(size=9, bold=True, color="FFFFFFFF"))
                row += 1
            for t, name, lb, typ, delta in block["downs"]:
                _data_row(ws, row, [t, name, f"{lb}板", typ, delta],
                          fill=PatternFill("solid", fgColor="FF2E7D32"),
                          font=Font(size=9, bold=True, color="FFFFFFFF"))
                row += 1
        row += 1

    _section(ws, row, "二、最近历史高标")
    row += 1
    hist = data["hist"]
    if not hist:
        _note(ws, row, "最近 10 个交易日没有高于 1 板的可用样本（或数据源异常）。")
        row += 1
    else:
        _note(ws, row,
              f"{hist['name']} {hist['code']}｜{hist['date'][:4]}-{hist['date'][4:6]}-"
              f"{hist['date'][6:]} {hist['lb']} 板（最近 {HISTORY_DAYS} 个交易日最高连板）",
              height=22)
        ws.cell(row=row, column=1).font = Font(bold=True, size=10, color="FF172033")
        row += 1
        if not hist["has_series"]:
            _note(ws, row, "今日无分时数据（停牌/数据源异常），无法定位翻红锚点。")
            row += 1
        elif not hist["anchor"]:
            _note(ws, row, "今日全天未翻红（价格始终低于昨收），无锚点。")
            row += 1
        else:
            parts = []
            if hist["first_red"]:
                parts.append(f"首次翻红 {hist['first_red']}")
            parts.append(f"最后一次站上昨收 {hist['anchor']}（昨收 {hist['prev_close']:.2f}）")
            if hist.get("close_pct") is not None:
                parts.append(f"全天最低 {hist['low_pct']:+.1f}%、收盘 {hist['close_pct']:+.1f}%")
            _note(ws, row, "今日" + "，".join(parts) + f"，以此后 {WINDOW} 分钟为窗口。")
            row += 1

            uniq_up = len({x[1] for x in hist["ups"]})
            _section(ws, row, f"① 翻红后 {WINDOW} 分钟内上板"
                              f"（{len(hist['ups'])} 次 / {uniq_up} 只）")
            row += 1
            _table_header(ws, row, ["时间", "股票", "板位", "动作", "距锚点(分)"])
            row += 1
            if not hist["ups"]:
                _note(ws, row, "（无）")
                row += 1
            for t, name, lb, typ, delta in hist["ups"]:
                fill = PatternFill("solid", fgColor="FFC00000" if typ == "封板" else "FF4472C4")
                _data_row(ws, row, [t, name, f"{lb}板", typ, delta],
                          fill=fill, font=Font(size=9, bold=True, color="FFFFFFFF"))
                row += 1
            row += 1

            sur_in = [x for x in hist["surges"] if x[5] <= WINDOW]
            sur_out = [x for x in hist["surges"] if x[5] > WINDOW]
            _section(ws, row, f"② 骤拉≥{SURGE_PCT:.0f}% 且 {WINDOW} 分钟内上板（{len(sur_in)} 只）")
            row += 1
            _table_header(ws, row, ["骤拉时间", "股票", "板位", "涨幅 / 上板时间", "上板距锚点(分)"])
            row += 1
            if not sur_in:
                _note(ws, row, "（无）")
                row += 1
            for t, name, lb, gain, seal, seal_delta in sur_in:
                _data_row(ws, row, [t, name, f"{lb}板", f"+{gain:.1f}% → 上板 {seal}", seal_delta],
                          fill=PatternFill("solid", fgColor="FFFFF2CC"))
                row += 1
            if sur_out:
                _note(ws, row, "窗口外才上板（备查）：" + "、".join(
                    f"{x[1]}（+{x[5]} 分，{x[4]}）" for x in sur_out))
                row += 1
            row += 1

            grn_in = [x for x in hist["greens"] if x[4] <= WINDOW]
            grn_out = [x for x in hist["greens"] if x[4] > WINDOW]
            _section(ws, row, f"③ 由红转绿且 {WINDOW} 分钟内炸板（{len(grn_in)} 只）")
            row += 1
            _table_header(ws, row, ["转绿时间", "股票", "板位", "炸板时间", "炸板距锚点(分)"])
            row += 1
            if not grn_in:
                _note(ws, row, "（无）")
                row += 1
            for t, name, lb, brk, brk_delta in grn_in:
                _data_row(ws, row, [t, name, f"{lb}板", f"炸板 {brk}", brk_delta],
                          fill=PatternFill("solid", fgColor="FFE2F0D9"))
                row += 1
            if grn_out:
                _note(ws, row, "窗口外才炸板（备查）：" + "、".join(
                    f"{x[1]}（+{x[4]} 分，{x[3]}）" for x in grn_out))
                row += 1
    return {
        "top": "、".join(t["name"] for t in tops),
        "ups": sum(len(b["ups"]) for t in tops for b in t["blocks"]),
        "downs": sum(len(b["downs"]) for t in tops for b in t["blocks"]),
        "hist": hist["name"] if hist else "",
        "anchor": hist["anchor"] if hist else None,
        "hist_ups": len(hist["ups"]) if hist else 0,
        "surges": len([x for x in hist["surges"] if x[5] <= WINDOW]) if hist else 0,
        "greens": len([x for x in hist["greens"] if x[4] <= WINDOW]) if hist else 0,
    }
