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
- 龙头翻绿/跌停（2026-12-09 新增）：今日龙头「最后一次由红转绿」或
  「分钟末首次到跌停价」（跌停价由昨收与涨停价反推幅度档计算）后 2 分钟内，
  统计谁炸板、谁骤跌≥3%（标注随后是否炸板）
"""
import datetime
import gzip
import os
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


def drop_after(series, anchor):
    """锚点后 2 分钟内最快的连续 1~2 分钟跌幅，<=-3% 才返回
    返回 (起始分钟, 跌幅%, 结束分钟) 或 None"""
    a = TRADE_INDEX.get(anchor)
    if a is None or len(series) < 2:
        return None
    pmap = dict(series)
    worst = None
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
            if worst is None or gain < worst[1]:
                worst = (t0, gain, t1)
    if worst and worst[1] <= -SURGE_PCT:
        return worst
    return None


def limit_pct_grid(limit_raw, prev_close):
    """由涨停价（×1000）与昨收反推涨停幅度档：5/10/20/30%，用于推跌停价"""
    if not limit_raw or not prev_close:
        return None
    ratio = limit_raw / 1000.0 / prev_close - 1.0
    return min((0.05, 0.10, 0.20, 0.30), key=lambda g: abs(g - ratio))


def limit_pct_by_code(code, name):
    """无涨停价时按板块规则推幅度档：北交 30%、创业/科创 20%、ST 5%、其余 10%。
    老龙/历史高标不在今日池子、拿不到涨停价时用它兜底。"""
    if code.startswith(("8", "4", "92")):
        return 0.30
    if code.startswith(("300", "301", "688", "689")):
        return 0.20
    if "ST" in (name or ""):
        return 0.05
    return 0.10


def first_limit_down(series, limit_down_price):
    """首次分钟末价格等于跌停价的分钟，无则 None"""
    if limit_down_price is None:
        return None
    for stamp, price in series:
        if abs(price - limit_down_price) < 1e-6:
            return stamp
    return None


# ---------------------------------------------------------------- 历史高标
POOL_CACHE = os.path.expanduser("~/.hermes/scripts/.zt_pool_cache.json")
_POOL_FIELDS = ("c", "n", "lbc")


def _load_pool_cache():
    try:
        with open(POOL_CACHE, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_pool_cache(cache):
    """只留最近 60 个交易日，避免缓存无限增长"""
    try:
        keep = dict(sorted(cache.items())[-60:])
        with open(POOL_CACHE, "w", encoding="utf-8") as fh:
            json.dump(keep, fh, ensure_ascii=False)
    except OSError:
        pass


def load_recent_pools(date_str, days=HISTORY_DAYS):
    """往回取最近 days 个交易日的涨停池 [(YYYYMMDD, pool_rows), ...]（最近的在前）
    取到的池子落本地缓存: 历史池不会再变, 缓存后既可避免接口抖动把「昨日池」换成更早一天,
    也能让每天只补一个日期。"""
    cursor = datetime.datetime.strptime(date_str, "%Y%m%d").date()
    cache = _load_pool_cache()
    probes, pools = 0, []
    while len(pools) < days and probes < days * 3:
        cursor -= datetime.timedelta(days=1)
        probes += 1
        if cursor.weekday() >= 5:
            continue
        ds = cursor.strftime("%Y%m%d")
        rows = cache.get(ds) or []
        if not rows:
            try:
                data = json.loads(fetch(PUSH2EX.format(pool="ZT", date=ds)))["data"] or {}
            except Exception:  # noqa: BLE001
                continue
            # 注意: 该接口的 qdate 恒为「最近交易日」, 不能用它判断 ds 是否为交易日;
            # 请求历史日期时会返回该日池子, 只有停牌/休市才可能为空, 空池直接跳过
            rows = [{k: row.get(k) for k in _POOL_FIELDS} for row in (data.get("pool") or [])]
            if rows:
                cache[ds] = rows
        if rows:
            pools.append((ds, rows))
    _save_pool_cache(cache)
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


OLD_DRAGONS = [
    ("002242", "九阳股份"),
    ("600410", "华胜天成"),
]


def collect(date_str, records, series, prev_closes, is_today=True, window=WINDOW,
            limit_prices=None):
    """records: [(code, name, hybk, result, events, lbc), ...]
    今日龙头按「今日冲击板位」算: 封住的用 lbc; 炸板的用 昨日连板+1,
    这样龙头当天炸板收绿时它仍是锚点, 不会被次高板顶掉。
    limit_prices: {code: 涨停价×1000}，用于反推跌停价档位、定位龙头跌停锚点。"""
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

    # 一、今日龙头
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
        s_self = series.get(code) or []
        prev_self = prev_closes.get(code)
        flip = _crash_block("flip", code, s_self, prev_self, info, series)
        limit_down = _crash_block("ld", code, s_self, prev_self, info, series,
                                  limit_raw=(limit_prices or {}).get(code))
        tops.append({"code": code, "name": i["name"], "hybk": i["hybk"],
                     "lbc": i["lbc"], "height": i["height"], "yest": i["yest"],
                     "result": i["result"], "events": i["events"],
                     "breaks": breaks, "blocks": blocks,
                     "flip": flip, "limit_down": limit_down})
    tops.sort(key=lambda x: (-x["height"], -x["lbc"], x["name"]))

    # 二、老龙（用户指定名单；与历史高标一样按「翻红」找锚点）
    dragons = []
    for code, name in OLD_DRAGONS:
        dragons.append(_flip_analysis(code, name, "老龙", info, series,
                                      prev_closes, is_today, date_str))

    # 三、最近历史高标
    hist = pick_history(pools, zt_codes)
    hist_data = None
    if hist:
        label = (f"{hist['date'][:4]}-{hist['date'][4:6]}-{hist['date'][6:]} {hist['lb']} 板"
                 f"（最近 {HISTORY_DAYS} 个交易日最高连板）")
        hist_data = _flip_analysis(hist["code"], hist["name"], label, info,
                                   series, prev_closes, is_today, date_str)
    return {"tops": tops, "dragons": dragons, "hist": hist_data,
            "max_height": max_height}


def _load_anchor_series(code, is_today, date_str):
    if is_today:
        rows, prev = qq_minute(code)
    else:
        rows = sina_minute(code, date_str)
        prev = sina_prev_close(code, date_str)
    return parse_series(rows), prev


def _flip_analysis(code, name, label, info, series, prev_closes, is_today, date_str):
    """锚点股当日翻红后 2 分钟窗口内: 谁上板 / 谁骤拉后上板 / 谁由红转绿后炸板"""
    blk = {"code": code, "name": name, "label": label, "has_series": False,
           "anchor": None, "first_red": None, "prev_close": None,
           "close_pct": None, "low_pct": None,
           "ups": [], "surges": [], "greens": [], "error": None,
           "flip": None, "limit_down": None}
    try:
        s, prev = _load_anchor_series(code, is_today, date_str)
    except Exception as exc:  # noqa: BLE001 - 单只取数失败不影响整张表
        blk["error"] = str(exc)
        return blk
    blk["has_series"] = bool(s)
    blk["prev_close"] = prev
    if not s or not prev:
        return blk
    # 翻绿/跌停锚点与翻红锚点独立：不翻红也可能翻绿或跌停
    blk["flip"] = _crash_block("flip", code, s, prev, info, series,
                               leader_name=name)
    blk["limit_down"] = _crash_block("ld", code, s, prev, info, series,
                                     leader_name=name)
    prices = [p for _, p in s]
    blk["close_pct"] = (prices[-1] - prev) / prev * 100.0
    blk["low_pct"] = (min(prices) - prev) / prev * 100.0
    cross_red = red_crossings(s, prev)
    blk["first_red"] = cross_red[0] if cross_red else None
    anchor = cross_red[-1] if cross_red else None
    blk["anchor"] = anchor
    if not anchor:
        return blk
    a = TRADE_INDEX[anchor]
    ups, surges, greens = [], [], []
    for c2, i2 in info.items():
        if c2 == code:
            continue
        for t, typ in i2["events"]:
            if typ in UP_TYPES and _in_window(anchor, t):
                ups.append((t, i2["name"], i2["height"], typ, TRADE_INDEX[t] - a))
        up_events = _event_minutes(i2["events"], UP_TYPES)
        surge = surge_after(series.get(c2) or [], anchor)
        if surge and up_events:
            end_idx = TRADE_INDEX[surge[2]]
            after = [e for e in up_events if e[0] >= end_idx]
            if after:
                seal = min(after, key=lambda e: e[0])
                surges.append((surge[0], i2["name"], i2["height"], surge[1],
                               seal[1], TRADE_INDEX[seal[1]] - a))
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
                                   TRADE_INDEX[brk[1]] - a))
                break
    blk["ups"] = sorted(ups, key=lambda x: (TRADE_INDEX[x[0]], x[1]))
    blk["surges"] = sorted(surges, key=lambda x: (x[5], x[0], x[1]))
    blk["greens"] = sorted(greens, key=lambda x: (x[4], x[0], x[1]))
    return blk


def _crash_block(kind, leader_code, leader_series, leader_prev, info, series,
                 limit_raw=None, leader_name=None):
    """锚点股（今日龙头/老龙/历史高标）「翻绿 / 跌停」锚点联动。
    flip：最后一次由红转绿（跌破昨收）为锚点，首次翻绿另注；
    ld：分钟末首次到达跌停价（昨收 × (1-幅度档)，幅度档优先由涨停价反推，
        缺涨停价时按代码板块规则兜底）为锚点。
    锚点后 2 分钟窗口内统计：谁炸板、谁骤跌>=3%（标注随后是否炸板）。"""
    blk = {"anchor": None, "first": None, "limit_price": None,
           "no_prev": not leader_prev,
           "has_series": bool(leader_series), "downs": [], "drops": []}
    if not leader_series or not leader_prev:
        return blk
    if kind == "flip":
        crosses = green_crossings(leader_series, leader_prev)
        if not crosses:
            return blk
        blk["anchor"] = crosses[-1]
        blk["first"] = crosses[0]
    else:
        pct = limit_pct_grid(limit_raw, leader_prev)
        if pct is None:
            pct = limit_pct_by_code(leader_code, leader_name)
        price = round(leader_prev * (1.0 - pct), 2)
        blk["limit_price"] = price
        anchor = first_limit_down(leader_series, price)
        if not anchor:
            return blk
        blk["anchor"] = anchor
    anchor = blk["anchor"]
    a = TRADE_INDEX[anchor]
    for c2, i2 in info.items():
        if c2 == leader_code:
            continue
        for t, typ in i2["events"]:
            if typ == "炸板" and _in_window(anchor, t):
                blk["downs"].append((t, i2["name"], i2["height"],
                                     TRADE_INDEX[t] - a))
        drop = drop_after(series.get(c2) or [], anchor)
        if drop:
            after = [e for e in _event_minutes(i2["events"], ("炸板",))
                     if e[0] >= TRADE_INDEX[drop[2]]]
            brk = min(after, key=lambda e: e[0])[1] if after else None
            blk["drops"].append((drop[0], i2["name"], i2["height"], drop[1],
                                 brk, TRADE_INDEX[drop[0]] - a))
    blk["downs"].sort(key=lambda x: (TRADE_INDEX[x[0]], x[1]))
    blk["drops"].sort(key=lambda x: (TRADE_INDEX[x[0]], x[1]))
    return blk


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


_COL_WIDTH = {1: 12, 2: 30, 3: 38, 4: 78, 5: 93}


def _note(ws, row, text, span=5, height=None):
    cell = ws.cell(row=row, column=1, value=text)
    cell.font = Font(size=9, color="FF748095")
    cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    for c in range(1, span + 1):
        ws.cell(row=row, column=c).border = BORDER
    if span > 1:
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=span)
    if height is None:
        # 按合并列宽估算行数: 中文按 2 个单位宽, 每行 ~列宽 个单位
        units = sum(2 if ord(ch) > 127 else 1 for ch in str(text))
        per_line = max(20, _COL_WIDTH.get(span, 93))
        lines = max(1, (units + per_line - 1) // per_line)
        height = min(96, 16 * lines + 8)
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


def _crash_render(ws, row, label, blk):
    """渲染一个「翻绿 / 跌停」锚点块：无锚点写注明行，有锚点出一张联动表。"""
    anchor = blk.get("anchor")
    if not anchor:
        if blk.get("no_prev"):
            note = f"{label}：缺昨收，无法判定锚点。"
        elif not blk.get("has_series"):
            note = f"{label}：今日无分时数据，无法判定锚点。"
        elif label == "翻绿":
            note = "翻绿：全天未翻绿（未跌破昨收），无「翻绿后 2 分钟」联动。"
        else:
            note = "跌停：全天分钟末未到跌停价，无「跌停后 2 分钟」联动。"
        _note(ws, row, note)
        return row + 1
    extra = ""
    if label == "翻绿" and blk.get("first") and blk["first"] != anchor:
        extra = f"（首次翻绿 {blk['first']}）"
    if label == "跌停" and blk.get("limit_price"):
        extra = f"（跌停价 {blk['limit_price']}）"
    uniq = len({x[1] for x in blk["downs"]})
    _note(ws, row, f"{label} {anchor}{extra} 后 {WINDOW} 分钟："
                   f"炸板 {len(blk['downs'])} 次（{uniq} 只）、"
                   f"骤跌≥{SURGE_PCT:.0f}% {len(blk['drops'])} 只")
    row += 1
    _table_header(ws, row, ["时间", "股票", "板位", "动作", "距锚点(分)"])
    row += 1
    merged = [(TRADE_INDEX[t], t, n, lb, "炸板", d, "down")
              for t, n, lb, d in blk["downs"]]
    for t, n, lb, drop, brk, d in blk["drops"]:
        desc = (f"骤跌 {drop:.1f}% → 炸板 {brk}" if brk
                else f"骤跌 {drop:.1f}%（随后未炸板）")
        merged.append((TRADE_INDEX[t], t, n, lb, desc, d, "drop"))
    merged.sort(key=lambda x: (x[0], x[2]))
    if not merged:
        _note(ws, row, "（窗口内无炸板、无骤跌≥3%）")
        row += 1
    for _, t, n, lb, desc, d, kind2 in merged:
        if kind2 == "down":
            fill = PatternFill("solid", fgColor="FF2E7D32")
            font = Font(size=9, bold=True, color="FFFFFFFF")
        else:
            fill = PatternFill("solid", fgColor="FFE2F0D9")
            font = Font(size=9, color="FF273444")
        _data_row(ws, row, [t, n, f"{lb}板", desc, d], fill=fill, font=font)
        row += 1
    return row


def _flip_block(ws, row, blk):
    """翻红锚点段: 一行概况 + 一张按时间排序的联动表(类型列区分上板/骤拉/转绿)，
    随后追加该锚点股的「翻绿 / 跌停」锚点块（与翻红锚点独立）。"""
    head = f"{blk['name']} {blk['code']}｜{blk['label']}" if blk["label"] else f"{blk['name']} {blk['code']}"
    if blk["error"]:
        _note(ws, row, head + f"｜取分时失败：{blk['error']}")
        row += 1
    elif not blk["has_series"]:
        _note(ws, row, head + "｜今日无分时数据（停牌/数据源异常），无法定位翻红锚点。")
        row += 1
    elif not blk["anchor"]:
        pct = f"（收盘 {blk['close_pct']:+.1f}%）" if blk["close_pct"] is not None else ""
        _note(ws, row, head + f"｜今日全天未翻红{pct}，无翻红锚点。")
        row += 1
    else:
        first = f"首次翻红 {blk['first_red']}，" if blk["first_red"] else ""
        ctx = f"今日{first}最后一次站上昨收 {blk['anchor']}（昨收 {blk['prev_close']:.2f}）"
        ctx += f"，全天最低 {blk['low_pct']:+.1f}%、收盘 {blk['close_pct']:+.1f}%"
        _note(ws, row, head + "｜" + ctx)
        ws.cell(row=row, column=1).font = Font(bold=True, size=10, color="FF172033")
        row += 1

        a = TRADE_INDEX[blk["anchor"]]
        sur_in = [x for x in blk["surges"] if x[5] <= WINDOW]
        sur_out = [x for x in blk["surges"] if x[5] > WINDOW]
        grn_in = [x for x in blk["greens"] if x[4] <= WINDOW]
        grn_out = [x for x in blk["greens"] if x[4] > WINDOW]
        uniq = len({x[1] for x in blk["ups"]})
        _note(ws, row, f"窗口内 {WINDOW} 分钟：上板 {len(blk['ups'])} 次（{uniq} 只）、"
                       f"骤拉≥{SURGE_PCT:.0f}% 且上板 {len(sur_in)} 只、"
                       f"转绿且炸板 {len(grn_in)} 只")
        row += 1

        _table_header(ws, row, ["时间", "股票", "板位", "类型 / 后续", "距锚点(分)"])
        row += 1
        rows = []
        for t, n, lb, typ, d in blk["ups"]:
            rows.append((TRADE_INDEX[t], t, n, lb, f"上板 / {typ}", d, "up", typ))
        for t, n, lb, gain, seal, sd in sur_in:
            rows.append((TRADE_INDEX[t], t, n, lb,
                         f"骤拉 +{gain:.1f}% → 上板 {seal}（+{sd} 分）",
                         TRADE_INDEX[t] - a, "surge", ""))
        for t, n, lb, brk, bd in grn_in:
            rows.append((TRADE_INDEX[t], t, n, lb,
                         f"转绿 → 炸板 {brk}（+{bd} 分）",
                         TRADE_INDEX[t] - a, "green", ""))
        rows.sort(key=lambda x: (x[0], x[2]))
        if not rows:
            _note(ws, row, "（无）")
            row += 1
        for _, t, n, lb, desc, d, kind, typ in rows:
            if kind == "up":
                fill = PatternFill("solid", fgColor="FFC00000" if typ == "封板" else "FF4472C4")
                font = Font(size=9, bold=True, color="FFFFFFFF")
            elif kind == "surge":
                fill = PatternFill("solid", fgColor="FFFFF2CC")
                font = Font(size=9, color="FF273444")
            else:
                fill = PatternFill("solid", fgColor="FFE2F0D9")
                font = Font(size=9, color="FF273444")
            _data_row(ws, row, [t, n, f"{lb}板", desc, d], fill=fill, font=font)
            row += 1

        outs = []
        if sur_out:
            outs.append("窗口外才上板：" + "、".join(
                f"{x[1]}（+{x[5]} 分，{x[4]}）" for x in sur_out))
        if grn_out:
            outs.append("窗口外才炸板：" + "、".join(
                f"{x[1]}（+{x[4]} 分，{x[3]}）" for x in grn_out))
        if outs:
            _note(ws, row, "；".join(outs))
            row += 1
    # 翻绿/跌停锚点块（取数失败/无分时时不输出，_crash_block 未计算）
    for label, sub in (("翻绿", blk.get("flip")), ("跌停", blk.get("limit_down"))):
        if not sub:
            continue
        row = _crash_render(ws, row, label, sub)
    return row


def _crash_totals(blocks):
    """汇总一组锚点块（今日龙头/老龙/历史高标）的翻绿/跌停联动计数。"""
    downs = drops = 0
    for blk in blocks:
        for sub in (blk.get("flip"), blk.get("limit_down")):
            if sub:
                downs += len(sub["downs"])
                drops += len(sub["drops"])
    return downs, drops


def write_sheet(wb, date_dash, data):
    ws = wb.create_sheet("龙头联动", 1)
    ws.sheet_view.showGridLines = False
    for col, w in {"A": 12, "B": 18, "C": 8, "D": 40, "E": 15}.items():
        ws.column_dimensions[col].width = w

    ws.merge_cells("A1:E1")
    cell = ws.cell(row=1, column=1, value=f"龙头联动｜{date_dash}")
    cell.font = Font(bold=True, size=16, color="FF172033")
    cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 30

    ws.merge_cells("A2:E2")
    cell = ws.cell(row=2, column=1, value=(
        f"口径：锚点后 {WINDOW} 分钟内；上板=首次封板或炸板后回封；"
        f"骤拉=连续 1~2 分钟涨幅≥{SURGE_PCT:.0f}%；红绿=相对昨收。"
        f"窗口外的上板/炸板单独列在备查行，不计入窗口内"))
    cell.font = Font(size=9, color="FF748095")
    cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws.row_dimensions[2].height = 30

    row = 4
    _section(ws, row, "一、今日龙头（最高板）")
    row += 1

    tops = data["tops"]
    if not tops:
        _note(ws, row, "今日涨停池为空，无龙头。")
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
            _note(ws, row, "全天未炸板，无「炸板后 2 分钟」联动；后续交易日龙头若炸板，"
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
        for label, blk in (("翻绿", top.get("flip") or {}),
                           ("跌停", top.get("limit_down") or {})):
            row = _crash_render(ws, row, label, blk)
        row += 1

    _section(ws, row, f"二、老龙（{len(data['dragons'])} 只）")
    row += 1
    for blk in data["dragons"]:
        row = _flip_block(ws, row, blk)
        row += 1

    _section(ws, row, "三、最近历史高标")
    row += 1
    if data["hist"]:
        row = _flip_block(ws, row, data["hist"])
    else:
        _note(ws, row, "最近 10 个交易日没有高于 1 板的可用样本（或数据源异常）。")
        row += 1

    crash_downs, crash_drops = _crash_totals(
        list(tops) + list(data["dragons"]) + ([data["hist"]] if data["hist"] else []))
    return {
        "top": "、".join(t["name"] for t in tops),
        "ups": sum(len(b["ups"]) for t in tops for b in t["blocks"]),
        "downs": sum(len(b["downs"]) for t in tops for b in t["blocks"]),
        "crash_downs": crash_downs,
        "crash_drops": crash_drops,
        "dragons": "、".join(b["name"] for b in data["dragons"]),
        "dragon_hits": sum(len([x for x in b["surges"] if x[5] <= WINDOW])
                           + len([x for x in b["greens"] if x[4] <= WINDOW])
                           + len(b["ups"]) for b in data["dragons"]),
        "hist": data["hist"]["name"] if data["hist"] else "",
        "anchor": data["hist"]["anchor"] if data["hist"] else None,
        "surges": len([x for x in data["hist"]["surges"] if x[5] <= WINDOW]) if data["hist"] else 0,
        "greens": len([x for x in data["hist"]["greens"] if x[4] <= WINDOW]) if data["hist"] else 0,
        "hist_ups": len(data["hist"]["ups"]) if data["hist"] else 0,
    }
