# -*- coding: utf-8 -*-
"""生成今日全部触板股票的 Excel 封板时间线。

范围：东财收盘涨停池 + 炸板池（含收盘未回封）。
事件：09:25集合竞价上板、腾讯分时分钟末价格确认的上板/炸板、大漏单。
大漏单：连续竞价期间，涨停价主动卖出且单条逐笔成交量严格大于 10000 手；
        每只股票按固定 10 分钟窗口只保留成交量最大的一条。
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import requests
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

import seal_linkage

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent
DATA = BASE / "seal_excel_data"
WINDOWS = os.name == "nt"
DESKTOP = Path(os.environ.get("DESKTOP_DIR", str(Path.home() / "Desktop" / "临时文件"))).expanduser()
REVIEW_ROOT = Path(os.environ.get("REVIEW_DIR", str(Path.home() / "Documents" / "A" / "大A" / "每日复盘"))).expanduser()


def output_dir_for(date_iso):
    """Windows 平铺到桌面/临时文件；macOS/Linux 归档到 每日复盘/<年>/<N>月/<日>/。"""
    if WINDOWS:
        return DESKTOP
    year, month, day = date_iso.split("-")
    return REVIEW_ROOT / year / f"{int(month)}月" / str(int(day))
UT = "7eea3edcaed734bea9cbfc24409ed989"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Referer": "https://quote.eastmoney.com/",
}
SESSION = requests.Session()
SESSION.headers.update(HEADERS)
EVENT_ORDER = {"上板": 0, "炸板": 1, "漏单": 2}


def fmt_time(value):
    if value in (None, ""):
        return ""
    text = f"{int(value):06d}"
    return f"{text[:2]}:{text[2:4]}:{text[4:]}"


def minute_columns():
    """分钟表头：09:25、09:30~11:30、13:00~15:00。"""
    result = ["09:25"]
    for start, end in ((570, 690), (780, 900)):
        result.extend(f"{m // 60:02d}:{m % 60:02d}" for m in range(start, end + 1))
    return result


def is_trade_time(text):
    return (text == "09:25:00" or "09:30:00" <= text <= "11:30:00"
            or "13:00:00" <= text <= "15:00:00")


def is_continuous(text):
    return ("09:30:00" <= text <= "11:30:00"
            or "13:00:00" <= text < "14:57:00")


def leak_window(text):
    return f"{text[:2]}:{int(text[3:5]) // 10 * 10:02d}"


def timeline_minute(text):
    """分时图分钟结束标签：09:33:01~09:34:00 均归入 09:34。"""
    if text == "09:25:00":
        return "09:25"
    hour, minute, second = int(text[:2]), int(text[3:5]), int(text[6:8])
    if second:
        minute += 1
        if minute == 60:
            hour += 1
            minute = 0
    return f"{hour:02d}:{minute:02d}"


def request_json(url, params, timeout=25):
    response = SESSION.get(url, params=params, timeout=timeout)
    response.raise_for_status()
    return response.json()


def fetch_pool(endpoint, date):
    params = {"ut": UT, "dpt": "wz.ztzt", "Pageindex": 0, "pagesize": 500,
              "sort": "fbt:asc", "date": date}
    data = (request_json(f"https://push2ex.eastmoney.com/{endpoint}", params).get("data") or {})
    if str(data.get("qdate") or "") != date:
        raise RuntimeError(f"{endpoint} qdate={data.get('qdate')} != {date}")
    return data.get("pool") or []


def is_suspended(item):
    """停牌股：全天无成交（成交额 0）且没有首封时间。东财涨停池会保留其停牌前的旧记录。"""
    try:
        amount = float(item.get("amount") or 0)
    except (TypeError, ValueError):
        amount = 0
    return amount == 0 and not (item.get("fbt") or 0)


def load_pools(date, no_fetch=False):
    DATA.mkdir(parents=True, exist_ok=True)
    cache = DATA / f"pools_{date}.json"
    if no_fetch:
        raw = json.loads(cache.read_text("utf-8"))
    else:
        raw = {"date": date, "zt": fetch_pool("getTopicZTPool", date),
               "zb": fetch_pool("getTopicZBPool", date)}
        cache.write_text(json.dumps(raw, ensure_ascii=False), "utf-8")
    # 停牌股（全天无成交）剔除：东财两池会保留其停牌前的旧涨停记录，不是今日天梯成员。
    suspended = [x for x in list(raw["zt"]) + list(raw["zb"]) if is_suspended(x)]
    if suspended:
        raw["zt"] = [x for x in raw["zt"] if not is_suspended(x)]
        raw["zb"] = [x for x in raw["zb"] if not is_suspended(x)]
        raw["suspended"] = [{"code": x["c"], "name": x["n"], "lbc": x.get("lbc")} for x in suspended]
        print("剔除停牌股 %d 只：%s" % (
            len(suspended), "、".join(f"{x['c']} {x['n']}" for x in suspended)), flush=True)
    # 两池若因刷新瞬间出现重叠，以收盘涨停池为准。
    stocks = {}
    for source, key in (("ZB", "zb"), ("ZT", "zt")):
        for item in raw[key]:
            stocks[item["c"]] = dict(item, _pool=source)
    raw["overlap"] = sorted({x["c"] for x in raw["zt"]} & {x["c"] for x in raw["zb"]})
    return raw, stocks


def previous_trading_date(date_iso):
    path = BASE / "kaipan_history.json"
    if not path.exists():
        return None, {}
    hist = json.loads(path.read_text("utf-8"))
    dates = [d for d in sorted(hist) if d < date_iso]
    if not dates:
        return None, {}
    previous = dates[-1]
    return previous, {s["code"]: s["lb"] for s in hist[previous].get("stocks", [])}


def prepare_stock(raw, date_iso, previous_date, previous_lbs):
    code = raw["c"]
    closed = raw["_pool"] == "ZT"
    if closed:
        board = int(raw.get("lbc") or 1)
        previous_lb = None
    else:
        # 未回封股票按“今日冲击的板位”分区：昨日连板高度 + 1；昨日未涨停则按首板。
        previous_lb = previous_lbs.get(code)
        board = int(previous_lb) + 1 if previous_lb else 1
    zbc = raw.get("zbc")
    if zbc is None:
        raise RuntimeError(f"{code} {raw.get('n')} 缺炸板次数")
    market = int(raw.get("m") if raw.get("m") is not None else (1 if code.startswith(("5", "6", "9")) else 0))
    # 昨收（龙头联动红绿判定基准）：东财现价 p 与涨跌幅 zdp 反推。
    try:
        prev_close = round(int(raw["p"]) / 1000.0 / (1 + float(raw.get("zdp")) / 100.0), 2)
    except (TypeError, ValueError, ZeroDivisionError):
        prev_close = None
    return {
        "code": code, "name": raw["n"], "market": market,
        "industry": raw.get("hybk") or "", "board": board,
        "closed": closed, "status": "封至收盘" if closed else "未回封",
        "source_pool": raw["_pool"], "first_time": fmt_time(raw.get("fbt")),
        "last_time": fmt_time(raw.get("lbt")) if closed else "",
        "official_zbc": int(zbc), "limit_raw": int(raw.get("ztp") or raw.get("p")),
        "close_raw": raw.get("p"), "previous_lb": previous_lb,
        "previous_date": previous_date if not closed else None,
        "zttj": raw.get("zttj") or {}, "prev_close": prev_close,
    }


def tick_cache_path(date, code):
    folder = DATA / f"ticks_{date}"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{code}.json"


def fetch_tencent_ticks(stock, date):
    """腾讯3秒逐笔分页，转换为东财 details 格式；整日约数十页。"""
    code = stock["code"]
    symbol = ("bj" if code.startswith(("8", "4", "920")) else "sh" if stock["market"] == 1 else "sz") + code
    converted = []
    pattern = re.compile(r"(\d+)/(\d{2}:\d{2}:\d{2})/([0-9.]+)/(-?[0-9.]+)/(\d+)/(\d+)/([BSM])")
    side_map = {"B": 1, "S": 2, "M": 4}
    for page in range(200):
        params = {"appn": "detail", "action": "data", "c": symbol, "p": page}
        text = ""
        for attempt in range(3):
            try:
                response = SESSION.get("https://stock.gtimg.cn/data/index.php", params=params,
                                       headers={"Referer": "https://gu.qq.com/"}, timeout=25)
                response.raise_for_status()
                text = response.content.decode("gb18030", errors="replace")
                break
            except Exception:
                if attempt == 2:
                    raise
                time.sleep(0.5 * (attempt + 1))
        rows = pattern.findall(text)
        if not rows:
            if page == 0:
                raise RuntimeError(f"{code} 腾讯逐笔首页为空")
            break
        for _, text_time, price, _change, volume, _amount, side in rows:
            converted.append(f"{text_time},{price},{volume},0,{side_map[side]}")
        if len(rows) < 70:
            break
        time.sleep(0.025)
    if not converted:
        raise RuntimeError(f"{code} 腾讯逐笔为空")
    tick_cache_path(date, code).write_text(json.dumps({"date": date, "code": code, "rows": converted,
                                                       "source": "tencent"}, ensure_ascii=False), "utf-8")
    return converted, "tencent"


def fetch_em_mobile_ticks(stock, date):
    """东财移动分时成交分页；标准 details 主机限流时补齐同一来源的逐笔。"""
    if date != dt.date.today().strftime("%Y%m%d"):
        raise RuntimeError("东财移动逐笔兜底仅用于当日数据")
    code = stock["code"]
    converted = []
    total = None
    page_size = 144
    for page in range(200):
        params = {
            "pagesize": page_size, "ut": UT, "dpt": "wzfscj", "pageindex": page,
            "id": f"{code}{stock['market']}", "sort": 1, "ft": 1,
            "code": code, "market": stock["market"],
        }
        payload = request_json("https://push2ex.eastmoney.com/getStockFenShi", params)
        data = payload.get("data") or {}
        if str(data.get("code") or data.get("c") or "") != code:
            raise RuntimeError(f"{code} 东财移动逐笔代码不符")
        if total is None:
            total = int(data.get("tc") or 0)
        rows = data.get("data") or []
        if not rows:
            break
        for item in rows:
            stamp = f"{int(item['t']):06d}"
            price = f"{int(item['p']) / 1000:.3f}".rstrip("0").rstrip(".")
            converted.append(f"{stamp[:2]}:{stamp[2:4]}:{stamp[4:]},{price},{int(item['v'])},0,{int(item['bs'])}")
        if total and len(converted) >= total:
            break
        if len(rows) < page_size:
            break
        time.sleep(0.05)
    if not converted:
        raise RuntimeError(f"{code} 东财移动逐笔为空")
    if total and len(converted) != total:
        raise RuntimeError(f"{code} 东财移动逐笔分页不完整：{len(converted)}/{total}")
    tick_cache_path(date, code).write_text(json.dumps({
        "date": date, "code": code, "rows": converted, "source": "eastmoney_mobile"
    }, ensure_ascii=False), "utf-8")
    return converted, "eastmoney_mobile"


def load_ticks(stock, date, no_fetch=False, tick_source="auto"):
    code = stock["code"]
    cache = tick_cache_path(date, code)
    if cache.exists():
        payload = json.loads(cache.read_text("utf-8"))
        if payload.get("rows"):
            return payload["rows"], payload.get("source") or "eastmoney"
    if no_fetch:
        raise RuntimeError(f"{code} 无逐笔缓存")
    if tick_source == "tencent":
        return fetch_tencent_ticks(stock, date)
    params = {"secid": f"{stock['market']}.{code}", "fields1": "f1,f2,f3,f4",
              "fields2": "f51,f52,f53,f54,f55", "pos": "-100000", "iscca": 0}
    errors = []
    for attempt in range(4):
        hosts = ("push2", "push2delay") if attempt % 2 == 0 else ("push2delay", "push2")
        for host in hosts:
            try:
                payload = request_json(f"https://{host}.eastmoney.com/api/qt/stock/details/get", params)
                data = payload.get("data") or {}
                rows = data.get("details") or []
                if rows and str(data.get("code") or code) == code:
                    cache.write_text(json.dumps({"date": date, "code": code, "rows": rows},
                                                ensure_ascii=False), "utf-8")
                    return rows, host
                errors.append(f"{host}:空数据")
            except Exception as exc:
                errors.append(f"{host}:{type(exc).__name__}:{exc}")
        time.sleep(0.8 * (attempt + 1))
    print(f"  {code} 东财标准逐笔限流，改抓东财移动逐笔", flush=True)
    try:
        return fetch_em_mobile_ticks(stock, date)
    except Exception as mobile_exc:
        errors.append(f"eastmoney_mobile:{mobile_exc}")
    print(f"  {code} 东财移动逐笔不可用，改抓腾讯逐笔", flush=True)
    try:
        return fetch_tencent_ticks(stock, date)
    except Exception as fallback_exc:
        errors.append(f"tencent:{fallback_exc}")
        raise RuntimeError(f"{code} {stock['name']} 逐笔抓取失败：" + " | ".join(errors[-5:]))


def minute_cache_path(date, code):
    folder = DATA / f"minutes_{date}"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{code}.json"


def fetch_ths_minutes(stock, date):
    """腾讯分时被 WAF/限流时，用同花顺分时的分钟收盘价兜底。"""
    code = stock["code"]
    url = f"https://d.10jqka.com.cn/v6/time/hs_{code}/last.js"
    response = SESSION.get(url, headers={"Referer": "https://stockpage.10jqka.com.cn/"}, timeout=20)
    response.raise_for_status()
    match = re.search(r"\((.*)\)\s*$", response.text, re.S)
    if not match:
        raise RuntimeError(f"{code} 同花顺分时响应格式异常")
    payload = json.loads(match.group(1)).get(f"hs_{code}") or {}
    if str(payload.get("date") or "") != date.replace("-", ""):
        raise RuntimeError(f"{code} 同花顺分时日期 {payload.get('date')} != {date}")
    rows = []
    for item in str(payload.get("data") or "").split(";"):
        parts = item.split(",")
        if len(parts) < 2 or not re.fullmatch(r"\d{4}", parts[0]):
            continue
        rows.append({"time": f"{parts[0][:2]}:{parts[0][2:]}:00",
                     "price_raw": int(round(float(parts[1]) * 1000)), "raw": item})
    if not rows:
        raise RuntimeError(f"{code} 同花顺分时分钟数据为空")
    return rows


def fetch_em_minutes(stock, date):
    """腾讯/同花顺均不可用时，用东财 trends2 的分钟收盘价兜底。"""
    code = stock["code"]
    secid = ("1." if stock["market"] == 1 else "0.") + code
    url = "https://push2his.eastmoney.com/api/qt/stock/trends2/get"
    params = {
        "secid": secid,
        "fields1": "f1,f2,f3,f4,f5,f6,f7,f8,f9,f10,f11,f12,f13",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58",
        "ndays": 1,
        "iscr": 0,
    }
    last_error = None
    for attempt in range(2):
        try:
            response = SESSION.get(url, params=params,
                                   headers={"Referer": "https://quote.eastmoney.com/"}, timeout=20)
            response.raise_for_status()
            data = response.json().get("data") or {}
            trends = data.get("trends") or []
            rows = []
            for raw in trends:
                parts = str(raw).split(",")
                if len(parts) < 3:
                    continue
                stamp, close = parts[0], parts[2]
                if not stamp.startswith(date + " "):
                    continue
                rows.append({"time": stamp[11:16] + ":00",
                             "price_raw": int(round(float(close) * 1000)), "raw": raw})
            if not rows:
                raise RuntimeError(f"{code} 东财分时分钟数据为空或日期不符")
            return rows
        except Exception as exc:
            last_error = exc
            if attempt == 0:
                time.sleep(1)
    raise RuntimeError(f"{code} 腾讯分时失败且东财兜底失败：{last_error}")


def load_minutes(stock, date, no_fetch=False):
    """分钟末价格，用于确认上板/炸板，而非分钟内瞬时触价。腾讯优先，同花顺、东财兜底。"""
    code = stock["code"]
    cache = minute_cache_path(date, code)
    if cache.exists():
        payload = json.loads(cache.read_text("utf-8"))
        if payload.get("rows"):
            stock["_minute_source"] = payload.get("source") or "tencent"
            return payload["rows"]
    if no_fetch:
        raise RuntimeError(f"{code} 无分时分钟缓存")
    symbol = ("bj" if code.startswith(("8", "4", "920")) else "sh" if stock["market"] == 1 else "sz") + code
    params = {"code": symbol}
    payload = None
    last_error = None
    for attempt in range(3):
        try:
            response = SESSION.get("https://web.ifzq.gtimg.cn/appstock/app/minute/query", params=params,
                                   headers={"Referer": "https://gu.qq.com/"}, timeout=25)
            response.raise_for_status()
            payload = response.json()
            break
        except Exception as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(0.8 * (attempt + 1))
    if payload is None:
        print(f"  {code} 腾讯分时失败，改抓同花顺：{last_error}", flush=True)
        try:
            rows = fetch_ths_minutes(stock, date)
            stock["_minute_source"] = "ths"
            cache.write_text(json.dumps({"date": date, "code": code, "source": "ths",
                                         "rows": rows}, ensure_ascii=False), "utf-8")
            return rows
        except Exception as ths_error:
            print(f"  {code} 同花顺分时失败，改抓东财trends2：{ths_error}", flush=True)
        rows = fetch_em_minutes(stock, date)
        stock["_minute_source"] = "eastmoney_trends2"
        cache.write_text(json.dumps({"date": date, "code": code, "source": "eastmoney_trends2",
                                     "rows": rows}, ensure_ascii=False), "utf-8")
        return rows
    node = ((payload.get("data") or {}).get(symbol) or {}).get("data") or {}
    if str(node.get("date") or date) != date:
        raise RuntimeError(f"{code} 分时日期 {node.get('date')} != {date}")
    rows = []
    for raw in node.get("data") or []:
        parts = str(raw).split()
        if len(parts) < 2 or not re.fullmatch(r"\d{4}", parts[0]):
            continue
        rows.append({"time": f"{parts[0][:2]}:{parts[0][2:]}:00",
                     "price_raw": int(round(float(parts[1]) * 1000)), "raw": raw})
    if not rows:
        raise RuntimeError(f"{code} 分时分钟数据为空")
    stock["_minute_source"] = "tencent"
    cache.write_text(json.dumps({"date": date, "code": code, "source": "tencent", "rows": rows},
                                ensure_ascii=False), "utf-8")
    return rows


def select_large_leaks(candidates):
    """固定 10 分钟窗口只保留最大一条；同量保留最早时间。"""
    selected = {}
    for item in sorted(candidates, key=lambda x: (x["time"], x["volume"])):
        key = item["window"]
        if key not in selected or item["volume"] > selected[key]["volume"]:
            selected[key] = item
    return sorted(selected.values(), key=lambda x: x["time"])


def extract_events(stock, rows, minute_rows):
    """上板/炸板由分时分钟末价格确认；逐笔仅用于大漏单。"""
    first = stock["first_time"]
    if not first:
        raise RuntimeError(f"{stock['code']} 缺首次触价时间")
    limit_raw = stock["limit_raw"]
    events = []
    candidates = []
    sealed = False
    minute_state = {}
    previous_state = {}
    valid_minutes = set(minute_columns())
    minute_label = {"tencent": "腾讯分时", "ths": "同花顺", "eastmoney_trends2": "东财trends2"}.get(
        stock.get("_minute_source", "tencent"), "分时")

    # 09:25集合竞价官方已封板的股票保留09:25节点；其余一律等待分钟末确认。
    if first == "09:25:00":
        events.append({"time": "09:25:00", "type": "上板", "volume": None,
                       "source": "东财fbt集合竞价"})
        sealed = True
    for bar in sorted(minute_rows, key=lambda x: x["time"]):
        text = bar["time"]
        minute = text[:5]
        if minute not in valid_minutes or minute == "09:25":
            continue
        current = bar["price_raw"] == limit_raw
        previous_state[minute] = sealed
        minute_state[minute] = current
        if current and not sealed:
            events.append({"time": text, "type": "上板", "volume": None,
                           "source": f"{minute_label}分钟末价格"})
        elif not current and sealed:
            events.append({"time": text, "type": "炸板", "volume": None,
                           "source": f"{minute_label}分钟末价格"})
        sealed = current

    if stock["closed"] and not sealed:
        events.append({"time": "15:00:00", "type": "上板", "volume": None,
                       "source": "东财涨停池收盘状态补记"})
        sealed = True
    elif not stock["closed"] and sealed:
        events.append({"time": "15:00:00", "type": "炸板", "volume": None,
                       "source": "东财炸板池收盘状态补记"})
        sealed = False

    valid_ticks = 0
    for raw in rows:
        parts = raw.split(",")
        if len(parts) < 5:
            continue
        text = parts[0]
        if text <= first or not is_trade_time(text):
            continue
        try:
            price_raw = int(round(float(parts[1]) * 1000))
            volume = int(float(parts[2]))
            side = int(parts[4])
        except (TypeError, ValueError):
            continue
        valid_ticks += 1
        if not (is_continuous(text) and price_raw == limit_raw and side == 2 and volume > 10000):
            continue
        minute = timeline_minute(text)
        # 上一分时分钟已经封板才纳入；上板所在分钟不产生漏单。
        if previous_state.get(minute, False):
            candidates.append({"time": text, "volume": volume, "window": leak_window(text)})

    up_minutes = {e["time"][:5] for e in events if e["type"] == "上板"}
    candidates = [item for item in candidates if timeline_minute(item["time"]) not in up_minutes]
    selected_leaks = select_large_leaks(candidates)
    for item in selected_leaks:
        events.append({"time": item["time"], "type": "漏单", "volume": item["volume"],
                       "window": item["window"], "source": "逐笔主动卖出+分时状态确认"})

    unique = {}
    for event in sorted(events, key=lambda e: (e["time"], EVENT_ORDER[e["type"]],
                                                0 if e["volume"] is None else e["volume"])):
        key = (event["time"], event["type"])
        if key not in unique or event["type"] == "漏单":
            unique[key] = event
    events = sorted(unique.values(), key=lambda e: (e["time"], EVENT_ORDER[e["type"]]))
    derived_zbc = sum(e["type"] == "炸板" for e in events)
    return {
        **stock, "events": events, "leak_candidates": candidates,
        "selected_leaks": selected_leaks,
        "stats": {
            "tick_rows": len(rows), "valid_ticks_after_fbt": valid_ticks,
            "minute_bars": len(minute_rows), "derived_zbc": derived_zbc,
            "zbc_delta": derived_zbc - stock["official_zbc"],
            "leak_candidates": len(candidates), "selected_leaks": len(selected_leaks),
            "final_sealed": sealed,
        },
    }


def event_text(event):
    """时间线交叉单元格只显示动作；精确时间和手数保留在事件明细。"""
    return event["type"]


def add_table_header(ws, row, headers):
    fill = PatternFill("solid", fgColor="356B9A")
    for col, value in enumerate(headers, 1):
        cell = ws.cell(row, col, value)
        cell.fill = fill
        cell.font = Font(color="FFFFFF", bold=True, size=10)
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = Border(bottom=Side(style="thin", color="D9E2EC"))


# ---- 地域分类（第三张表）：省级地域取数与解析 ----
REGION_API = ("https://datacenter-web.eastmoney.com/api/data/v1/get"
              "?reportName=RPT_F10_BASIC_ORGINFO"
              "&columns=SECURITY_CODE,SECURITY_NAME_ABBR,PROVINCE,ADDRESS,REG_ADDRESS"
              "&pageNumber=1&pageSize=50&sortTypes=-1&sortColumns=SECURITY_CODE"
              "&source=HSF10&client=PC")
PROVINCES = ("北京", "天津", "上海", "重庆", "河北", "山西", "内蒙古", "辽宁", "吉林",
             "黑龙江", "江苏", "浙江", "安徽", "福建", "江西", "山东", "河南", "湖北",
             "湖南", "广东", "广西", "海南", "四川", "贵州", "云南", "西藏", "陕西",
             "甘肃", "青海", "宁夏", "新疆", "香港", "澳门", "台湾")


def parse_province(address, fallback_prov):
    """注册地址 → 省级地域（去掉市/区：广西南宁 → 广西）。
    不信东财 PROVINCE 字段（注册地/办公地分离时不可靠，仅兜底）；
    中段匹配必须带“省/市/自治区”后缀，防止“河南路”这类路名误判。"""
    a = re.sub(r"^(中华人民共和国|中国)", "", address or "")
    for name in PROVINCES:
        if a.startswith(name):
            return name
    best = None
    for name in PROVINCES:
        for suffix in ("省", "市", "壮族自治区", "维吾尔自治区", "回族自治区",
                       "自治区", "特别行政区"):
            idx = a.find(name + suffix)
            if idx >= 0 and (best is None or idx < best[0]):
                best = (idx, name)
    if best:
        return best[1]
    return (fallback_prov or "").strip() or "未知"


def fetch_regions(codes):
    """东财 datacenter F10 批量拉注册地址 → 省级地域，{code: 省}，每批约 40 只。"""
    import urllib.parse
    result = {}
    for i in range(0, len(codes), 40):
        chunk = codes[i:i + 40]
        flt = urllib.parse.quote('(SECURITY_CODE in ("' + '","'.join(chunk) + '"))')
        try:
            data = request_json(REGION_API + "&filter=" + flt, {}).get("result") or {}
            for row0 in data.get("data") or []:
                code = row0.get("SECURITY_CODE", "")
                addr = row0.get("REG_ADDRESS") or row0.get("ADDRESS") or ""
                result[code] = parse_province(addr, row0.get("PROVINCE", ""))
        except Exception as exc:
            print(f"地域批次 {chunk[0]}~ 取数失败：{exc}", flush=True)
        time.sleep(0.2)
    return result


def load_regions(codes, date_str):
    """地域缓存优先、缺则补抓（静态数据，不受 --no-fetch 限制）。"""
    path = DATA / f"regions_{date_str}.json"
    cached = {}
    if path.exists():
        cached = json.loads(path.read_text("utf-8"))
    missing = [c for c in codes if not cached.get(c)]
    if missing:
        cached.update(fetch_regions(missing))
        DATA.mkdir(exist_ok=True)
        path.write_text(json.dumps(cached, ensure_ascii=False, indent=2), "utf-8")
    return {c: cached.get(c) or "未知" for c in codes}


def write_region_sheet(wb, records):
    """第三张表「地域分类」：顶行为省份列（按列内最高板降序、只数降序、省名），
    行按连板天数从高到低，每层前一行蓝色填充作间隔；未回封股名后带 *。"""
    ws = wb.create_sheet("地域分类", 2)
    ws.sheet_view.showGridLines = False
    by_prov = defaultdict(list)
    for r in records:
        by_prov[r.get("region") or "未知"].append(r)
    provs = sorted(by_prov, key=lambda p: (-max(x["board"] for x in by_prov[p]),
                                           -len(by_prov[p]), p))
    max_board = max(r["board"] for r in records)
    head_fill = PatternFill("solid", fgColor="356B9A")
    sep_fill = PatternFill("solid", fgColor="4472C4")
    thin = Side(style="thin", color="E7ECF1")
    ncols = len(provs) + 1
    ws.cell(1, 1, "连板＼地域")
    for ci in range(1, ncols + 1):
        cell = ws.cell(1, ci)
        cell.fill = head_fill
        cell.font = Font(color="FFFFFF", bold=True, size=10)
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for ci, prov in enumerate(provs, 2):
        ws.cell(1, ci, prov)
    ws.row_dimensions[1].height = 22
    ws.column_dimensions["A"].width = 10
    for ci in range(2, ncols + 1):
        ws.column_dimensions[get_column_letter(ci)].width = 13
    row = 2
    for board in range(max_board, 0, -1):
        members_all = [x for x in records if x["board"] == board]
        if not members_all:
            continue
        for ci in range(1, ncols + 1):
            ws.cell(row, ci).fill = sep_fill
        label = "首板" if board == 1 else f"{board}板"
        cell = ws.cell(row, 1, label)
        cell.font = Font(color="FFFFFF", bold=True, size=10)
        cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[row].height = 18
        row += 1
        max_lines = 1
        for ci, prov in enumerate(provs, 2):
            names = sorted((x for x in by_prov[prov] if x["board"] == board),
                           key=lambda x: (not x["closed"], x["code"]))
            if not names:
                continue
            cell = ws.cell(row, ci, "\n".join(
                x["name"] + ("" if x["closed"] else " *") for x in names))
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.font = Font(size=9, color="273444")
            cell.border = Border(bottom=thin)
            max_lines = max(max_lines, len(names))
        cell = ws.cell(row, 1, f"{len(members_all)}只")
        cell.font = Font(size=9, color="7A8795")
        cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[row].height = max(20, 14 * max_lines + 6)
        row += 1
    ws.freeze_panes = "B2"


def code_similar_groups(records):
    """连板天梯（今日封至收盘涨停）按「相似代码」分组：代码后三位数字排序后相同的算一组
    （如 113 组含 113、131、311，相同数字、不同顺序算一列）。只返回 ≥2 只的组，
    按列内最高板降序、只数降序、相似代码升序排列。返回 [(key, members)]。"""
    sealed = [r for r in records if r["closed"]]
    buckets = defaultdict(list)
    for record in sealed:
        buckets["".join(sorted(record["code"][-3:]))].append(record)
    groups = [(key, members) for key, members in buckets.items() if len(members) >= 2]
    groups.sort(key=lambda item: (-max(x["board"] for x in item[1]), -len(item[1]), item[0]))
    return groups


def write_code_similar_sheet(wb, records, date_iso):
    """第四张表「相似代码」：矩阵布局。第 1 行为相似代码列（代码后三位数字排序后的三位数，
    113 列含 113/131/311），列内股票按连板天数分段、高的在上；每个连板层级前一行中蓝色填充
    （4472C4）隔开，不同列之间用蓝色列隔开；只列 ≥2 只的相似代码。"""
    ws = wb.create_sheet("相似代码", 3)
    ws.sheet_view.showGridLines = False
    sealed = [r for r in records if r["closed"]]
    groups = code_similar_groups(records)
    board_label = lambda b: "首板" if b == 1 else f"{b}板"
    covered = {r["code"] for _, members in groups for r in members}
    lone = [r for r in sealed if r["code"] not in covered]
    head_fill = PatternFill("solid", fgColor="356B9A")
    sep_fill = PatternFill("solid", fgColor="4472C4")
    thin = Side(style="thin", color="E7ECF1")

    ws.cell(1, 1, "连板＼相似代码")
    if not groups:
        ws.cell(1, 1).fill = head_fill
        ws.cell(1, 1).font = Font(color="FFFFFF", bold=True, size=10)
        ws.cell(2, 1, "今日连板天梯没有相似代码（≥2 只）")
        return 0
    ncol = 2 * len(groups)                      # A 列 + 每组一列 + 列间蓝色分隔列
    data_cols = [2 + 2 * gi for gi in range(len(groups))]
    sep_cols = [3 + 2 * gi for gi in range(len(groups) - 1)]
    for ci in range(1, ncol + 1):
        cell = ws.cell(1, ci)
        cell.fill = head_fill
        cell.font = Font(color="FFFFFF", bold=True, size=10)
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for gi, (key, _members) in enumerate(groups):
        ws.cell(1, data_cols[gi], key)
    ws.row_dimensions[1].height = 22
    ws.column_dimensions["A"].width = 10
    for col in data_cols:
        ws.column_dimensions[get_column_letter(col)].width = 14
    for col in sep_cols:
        ws.column_dimensions[get_column_letter(col)].width = 3

    levels = sorted({x["board"] for _, members in groups for x in members}, reverse=True)
    row = 2
    for board in levels:
        for ci in range(1, ncol + 1):
            ws.cell(row, ci).fill = sep_fill
        cell = ws.cell(row, 1, board_label(board))
        cell.font = Font(color="FFFFFF", bold=True, size=10)
        cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[row].height = 18
        row += 1
        at_level = [x for _, members in groups for x in members if x["board"] == board]
        max_lines = 1
        for gi, (_key, members) in enumerate(groups):
            names = sorted((x for x in members if x["board"] == board), key=lambda x: x["code"])
            if not names:
                continue
            cell = ws.cell(row, data_cols[gi], "\n".join(x["name"] for x in names))
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.font = Font(size=9, color="273444")
            cell.border = Border(bottom=thin)
            max_lines = max(max_lines, len(names))
        for ci in sep_cols:
            ws.cell(row, ci).fill = sep_fill
        cell = ws.cell(row, 1, f"{len(at_level)}只")
        cell.font = Font(size=9, color="7A8795")
        cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[row].height = max(20, 14 * max_lines + 6)
        row += 1
    ws.freeze_panes = "B2"

    row += 1
    ws.cell(row, 1, f"相似代码＝代码后三位数字排序后的三位数（113 列含 113/131/311，相同数字不同顺序算一列）；"
                    f"连板天梯 {len(sealed)} 只中相似代码 {len(groups)} 列、覆盖 {len(covered)} 只，"
                    f"未成组 {len(lone)} 只未列；连板数高的在上，中蓝色行隔开连板层级，蓝色列隔开各列。")
    ws.cell(row, 1).font = Font(size=9, color="748095")
    return len(groups)


def create_workbook(records, date_iso, pool_counts, output_path, linkage=None):
    wb = Workbook()
    ws = wb.active
    ws.title = "封板时间线"
    ws.sheet_view.showGridLines = False
    ws.sheet_view.zoomScale = 70
    minutes = minute_columns()
    minute_col = {minute: index + 4 for index, minute in enumerate(minutes)}
    last_col = 3 + len(minutes)
    last_letter = get_column_letter(last_col)

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=last_col)
    ws.cell(1, 1, f"封板时间线 · {date_iso}")
    ws.cell(1, 1).font = Font(size=18, bold=True, color="172033")
    ws.cell(1, 1).alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 32
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=last_col)
    ws.cell(2, 1, f"全部触板 {len(records)} 只｜封至收盘 {pool_counts['sealed']} 只｜未回封 {pool_counts['failed']} 只｜"
                  f"大漏单：单条逐笔主动卖出 >10000手，每10分钟仅保留最大一条｜"
                  f"分时分钟末确认（腾讯优先，同花顺/东财兜底）")
    ws.cell(2, 1).font = Font(size=11, color="536175")
    ws.merge_cells(start_row=3, start_column=1, end_row=3, end_column=last_col)
    ws.cell(3, 1, "上板/炸板按分时分钟末价格确认，分钟内瞬时触价不记；漏单仅在封板后的分钟产生。单元格只填动作，同分钟同类去重，有上板或炸板则不显示漏单。股票名后*=未回封；秒级时间、漏单手数及补记来源见事件数据缓存 events_YYYYMMDD.json。")
    ws.cell(3, 1).font = Font(size=10, color="748095")
    add_table_header(ws, 4, ["股票名称", "代码", "收盘状态"] + minutes)
    ws.row_dimensions[4].height = 32
    ws.freeze_panes = "D5"
    ws.column_dimensions["A"].width = 24
    ws.column_dimensions["B"].width = 12
    ws.column_dimensions["C"].width = 12
    for col in range(4, last_col + 1):
        ws.column_dimensions[get_column_letter(col)].width = 13

    groups = defaultdict(list)
    for record in records:
        groups[record["board"]].append(record)
    thin = Side(style="thin", color="E7ECF1")
    section_fill = PatternFill("solid", fgColor="DCE9F5")
    up_fill = PatternFill("solid", fgColor="FCE4D6")
    down_fill = PatternFill("solid", fgColor="E2F0D9")
    leak_fill = PatternFill("solid", fgColor="FFF2CC")
    failed_fill = PatternFill("solid", fgColor="F2F2F2")
    row = 5
    stock_order = []
    for board in sorted(groups, reverse=True):
        members = sorted(groups[board], key=lambda x: (not x["closed"], x["code"]))
        stock_order.extend(members)
        sealed_n = sum(x["closed"] for x in members)
        label = "首板" if board == 1 else f"{board}板"
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=last_col)
        cell = ws.cell(row, 1, f"{label}区｜{len(members)}只（封至收盘 {sealed_n}，未回封 {len(members)-sealed_n}）")
        cell.fill = section_fill
        cell.font = Font(bold=True, color="244E70", size=11)
        cell.alignment = Alignment(vertical="center")
        ws.row_dimensions[row].height = 24
        row += 1
        for record in members:
            name = record["name"] + ("" if record["closed"] else " *")
            ws.cell(row, 1, name)
            ws.cell(row, 2, record["code"])
            ws.cell(row, 3, record["status"])
            for col in range(1, last_col + 1):
                c = ws.cell(row, col)
                c.border = Border(bottom=thin)
                c.alignment = Alignment(vertical="center", wrap_text=True)
                c.font = Font(size=9, color="273444")
            ws.cell(row, 1).font = Font(size=10, bold=True, color="9C3D35" if not record["closed"] else "172033")
            ws.cell(row, 2).font = Font(size=9, color="7A8795")
            ws.cell(row, 3).font = Font(size=9, color="9C3D35" if not record["closed"] else "23755B")
            if not record["closed"]:
                for col in range(1, 4):
                    ws.cell(row, col).fill = failed_fill
            note = (f"今日触板高度：{record['board']}板\n东财首次触价fbt：{record['first_time']}\n"
                    f"东财炸板次数：{record['official_zbc']}\n分时分钟确认炸板：{record['stats']['derived_zbc']}")
            if not record["closed"] and record.get("previous_lb"):
                note += f"\n前一交易日（{record['previous_date']}）{record['previous_lb']}板，今日冲击{record['board']}板"
            ws.cell(row, 1).comment = Comment(note, "OpenAI")

            by_minute = defaultdict(list)
            for event in record["events"]:
                minute = timeline_minute(event["time"])
                if minute not in minute_col:
                    raise RuntimeError(f"{record['code']} 事件时间无对应列：{event}")
                by_minute[minute].append(event)
            max_lines = 1
            for minute, events in by_minute.items():
                events.sort(key=lambda e: (e["time"], EVENT_ORDER[e["type"]]))
                actions = list(dict.fromkeys(event_text(e) for e in events))
                if {"上板", "炸板"} & set(actions):
                    actions = [action for action in actions if action != "漏单"]
                cell = ws.cell(row, minute_col[minute], "\n".join(actions))
                types = {e["type"] for e in events}
                cell.fill = down_fill if "炸板" in types else up_fill if "上板" in types else leak_fill
                cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
                cell.font = Font(size=9, color="7030A0" if types == {"漏单"} else "273444")
                max_lines = max(max_lines, len(actions))
            ws.row_dimensions[row].height = min(120, max(32, 15 * max_lines + 8))
            row += 1
    ws.auto_filter.ref = f"A4:{last_letter}{row-1}"
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.orientation = "landscape"
    ws.print_title_rows = "1:4"
    ws.print_title_cols = "A:C"

    # 第二张表：龙头联动（今日龙头炸板后 / 老龙与历史高标翻红后的 2 分钟窗口）。
    link_stat = None
    if linkage is not None:
        link_stat = seal_linkage.write_sheet(wb, date_iso, linkage)

    # 第三张表：地域分类（省份 × 连板天数矩阵）。
    write_region_sheet(wb, records)

    # 第四张表：连板天梯·代码相似（代码后三位至少两位数字相同的连板股归为一组）。
    similar_group_count = write_code_similar_sheet(wb, records, date_iso)

    notes = wb.create_sheet("口径说明")
    notes.column_dimensions["A"].width = 22
    notes.column_dimensions["B"].width = 110
    notes.sheet_view.showGridLines = False
    note_rows = [
        ("项目", "说明"),
        ("股票范围", f"东财 getTopicZTPool（封至收盘 {pool_counts['sealed']} 只）+ getTopicZBPool（未回封 {pool_counts['failed']} 只），按代码合并去重，共 {len(records)} 只。盘中触板但收盘未封住的股票已纳入。"),
        ("停牌剔除", "东财两池中全天无成交（成交额 0 且无首封时间）的停牌股不进入今日连板天梯与时间线（东财池会保留其停牌前的旧涨停记录）" + ("：" + "、".join(f"{x['code']} {x['name']}" for x in pool_counts.get("suspended", [])) if pool_counts.get("suspended") else "") + "。"),
        ("连板分区", "封至收盘股票采用东财 lbc。未回封股票按今日冲击板位：开盘啦前一交易日 lb+1；昨日未涨停则归入首板区。"),
        ("上板/炸板", "采用分时分钟末价格确认：分钟末等于涨停价且上一分钟未封，记上板；分钟末低于涨停价且上一分钟封板，记炸板。腾讯分时优先，腾讯WAF/限流时用同花顺分时，仍失败用东财trends2；各股实际来源见事件数据缓存 events_YYYYMMDD.json。分钟内瞬时触及涨停但分钟末回落，不记上板/炸板。09:25集合竞价封板保留东财fbt节点。"),
        ("分钟未确认触板", "炸板池中仅分钟内瞬时触价、没有任何分钟末涨停记录的股票仍保留个股行，但不生成上板/炸板动作，因此该行可能为空。"),
        ("收盘状态补记", "未回封股票若分时分钟末仍为涨停状态，则在15:00按东财炸板池状态补记炸板；封至收盘股票若分钟数据末尾未封，则按东财涨停池状态补记上板。来源在事件数据缓存 events_YYYYMMDD.json 中明确标注。"),
        ("大漏单定义", "连续竞价期间，成交价等于涨停价、主动卖出方向（东财逐笔f55=2）、单条逐笔成交量严格大于10000手，且上一分时分钟已为涨停状态（上板所在分钟不产生漏单）。这里是一口价大卖单代理口径，不是交易所委托队列原始漏单。"),
        ("10分钟去重", "按自然时钟固定窗口（如09:30~09:39、09:40~09:49）分组，每只股每窗口仅保留成交量最大的一条；同量取最早。"),
        ("集合竞价", "上板时间保留09:25及15:00等官方节点；漏单只扫描09:30~11:30、13:00~14:56:59，避免把开盘/收盘集合竞价成交量误算为漏单。"),
        ("时间线单元格", "横向采用分时图分钟结束标签：09:33:01~09:34:00归入09:34，整点秒数00不后移；09:25集合竞价单列。交叉单元格只填写“上板 / 炸板 / 漏单”动作，不写时间或手数，同分钟同类动作只显示一次；同分钟出现上板或炸板时隐藏漏单。秒级时间、漏单手数和来源另见事件数据缓存 events_YYYYMMDD.json。"),
        ("逐笔粒度", "上板/炸板不使用约3秒聚合逐笔直接判定，而由分时分钟末价格确认；东财 details/get 或腾讯 detail/data 逐笔仅用于大漏单。分钟确认炸板数与东财zbc可能不同，差值在事件数据缓存 events_YYYYMMDD.json 的 stats 中列明。"),
        ("龙头联动", "龙头联动第二张表。今日龙头按今日冲击板位取最高者（封住用东财lbc；未回封用昨日连板+1），其炸板后2分钟窗口（含锚点分钟）内统计谁上板、谁炸板；所有锚点股（今日龙头、老龙、历史高标）另设翻绿（最后一次由红转绿，跌破昨收）与跌停（分钟末首次到跌停价；跌停价=昨收×(1-幅度档)，幅度档优先由涨停价÷昨收反推，缺涨停价按代码板块规则：北交30%/创业科创20%/ST5%/其余10%）两类锚点，锚点后2分钟内统计谁炸板、谁骤跌≥3%（骤跌标注随后是否炸板），全天未翻绿/未到跌停价写注明行不出表。老龙（固定名单：九阳股份002242、东方海洋002086）与最近10个交易日连板最高且今日不在涨停池的历史高标，以「最后一次由绿转红」为翻红锚点，锚点后2分钟内统计上板、骤拉≥3%且随后上板、由红转绿且随后炸板三类联动，窗口外事件写入备查行不计数。上板按是否已炸过板区分首次封板/回封；红绿相对昨收判定。昨日涨停池缓存 seal_excel_data/zt_pool_cache.json，避免接口抖动把昨日池换成更早一天；锚点股分时缓存于 minutes_<date> 同格式文件。"),
        ("地域分类", "第三张表。顶行为省份列（按列内最高板降序、只数降序、省名排列），行按连板天数从高到低、每层前一行蓝色填充作间隔；未回封股名后带 *。地域取东财 F10 注册地址 REG_ADDRESS 解析到省级（去掉市/区，如广西南宁→广西），不信 PROVINCE 字段（注册地/办公地分离时不可靠，仅兜底），仍失败记“未知”。地域缓存 seal_excel_data/regions_YYYYMMDD.json。"),
        ("相似代码", "第四张表「相似代码」。连板天梯取今日封至收盘涨停股（东财 lbc；未回封不参与）。相似代码 = 代码后三位数字排序后的三位数，相同数字、不同顺序算一列（113 列含 113、131、311）；只列 ≥2 只的相似代码。矩阵布局：第 1 行为相似代码列（按列内最高板降序、只数降序、相似代码升序），行按连板天数从高到低（连板数高的在上），每个层级前一行中蓝色填充（4472C4）隔开，不同列之间用蓝色列隔开；同列同层多只股票在单元格内换行堆叠，A 列数据行写该层只数；冻结窗格 B2。"),
        ("生成时间", dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    ]
    for r, values in enumerate(note_rows, 1):
        notes.cell(r, 1, values[0])
        notes.cell(r, 2, values[1])
        notes.cell(r, 1).font = Font(bold=True, color="FFFFFF" if r == 1 else "356B9A")
        notes.cell(r, 2).font = Font(bold=r == 1, color="FFFFFF" if r == 1 else "273444")
        if r == 1:
            notes.cell(r, 1).fill = PatternFill("solid", fgColor="356B9A")
            notes.cell(r, 2).fill = PatternFill("solid", fgColor="356B9A")
        notes.cell(r, 2).alignment = Alignment(wrap_text=True, vertical="top")
        notes.row_dimensions[r].height = 32 if r > 1 else 24

    wb.properties.title = f"封板时间线 {date_iso}"
    wb.properties.subject = "全部触板股票的上板、炸板与大漏单事件"
    wb.properties.creator = "OpenAI"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_path)
    return link_stat


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=dt.date.today().strftime("%Y%m%d"))
    parser.add_argument("--no-fetch", action="store_true")
    parser.add_argument("--tick-source", choices=["auto", "tencent"], default="auto")
    parser.add_argument("--out", default=None, help="主输出目录；默认 Windows 桌面/临时文件，macOS/Linux 每日复盘/<年>/<N>月/<日>/")
    args = parser.parse_args()
    date_iso = f"{args.date[:4]}-{args.date[4:6]}-{args.date[6:]}"
    previous_date, previous_lbs = previous_trading_date(date_iso)
    pools, raw_stocks = load_pools(args.date, args.no_fetch)
    records = []
    missing = []
    series_map = {}
    total = len(raw_stocks)
    print(f"触板股票 {total} 只（ZT {len(pools['zt'])}，ZB {len(pools['zb'])}，重叠 {len(pools['overlap'])}）", flush=True)
    for index, raw in enumerate(raw_stocks.values(), 1):
        stock = prepare_stock(raw, date_iso, previous_date, previous_lbs)
        try:
            rows, source = load_ticks(stock, args.date, args.no_fetch, args.tick_source)
            minute_rows = load_minutes(stock, args.date, args.no_fetch)
            record = extract_events(stock, rows, minute_rows)
            record["tick_source"] = source
            record["minute_source"] = stock.get("_minute_source", "tencent")
            series_map[stock["code"]] = seal_linkage.rows_to_series(minute_rows)
            records.append(record)
            print(f"[{index}/{total}] {stock['code']} {stock['name']}｜{source}｜"
                  f"事件 {len(record['events'])}｜炸板 {record['stats']['derived_zbc']}/{stock['official_zbc']}｜"
                  f"漏单 {record['stats']['selected_leaks']}", flush=True)
        except Exception as exc:
            missing.append({"code": stock["code"], "name": stock["name"], "error": str(exc)})
            print(f"[{index}/{total}] {stock['code']} 失败：{exc}", flush=True)
        time.sleep(0.06)
    if missing:
        (DATA / f"missing_{args.date}.json").write_text(json.dumps(missing, ensure_ascii=False, indent=2), "utf-8")
        raise SystemExit(f"有 {len(missing)} 只股票缺逐笔或分时数据，暂不生成不完整Excel")

    records.sort(key=lambda x: (-x["board"], not x["closed"], x["code"]))
    sealed_n = sum(x["closed"] for x in records)
    counts = {"sealed": sealed_n, "failed": len(records) - sealed_n,
              "suspended": pools.get("suspended") or []}

    # 地域分类：省级地域缓存优先、缺则补抓（静态数据，不受 --no-fetch 限制）。
    regions = load_regions([x["code"] for x in records], args.date)
    for record in records:
        record["region"] = regions.get(record["code"], "未知")

    # 龙头联动：昨日涨停池与锚点股分时缓存优先、缺则补抓，不受 --no-fetch 限制。
    live_date = os.environ.get("ZT_LIVE_DATE") or dt.date.today().strftime("%Y%m%d")
    link_records, prev_closes = [], {}
    for record in records:
        prev_closes[record["code"]] = record.get("prev_close")
        mapped, broke = [], False
        for event in sorted(record["events"], key=lambda e: (e["time"], EVENT_ORDER[e["type"]])):
            if event["type"] == "上板":
                mapped.append((event["time"][:5], "回封" if broke else "封板"))
            elif event["type"] == "炸板":
                broke = True
                mapped.append((event["time"][:5], "炸板"))
        link_records.append((record["code"], record["name"], record["industry"],
                             record["status"], mapped,
                             record["board"] if record["closed"] else 0))
    limit_prices = {record["code"]: record.get("limit_raw") for record in records}
    linkage = seal_linkage.collect(args.date, link_records, series_map, prev_closes,
                                   is_today=args.date == live_date,
                                   limit_prices=limit_prices)

    filename = f"封板时间线_{date_iso}.xlsx"
    local = BASE / filename
    link_stat = create_workbook(records, date_iso, counts, local, linkage=linkage)
    events_path = DATA / f"events_{args.date}.json"
    events_path.write_text(json.dumps({"date": date_iso, "pools": {"zt": len(pools["zt"]), "zb": len(pools["zb"]),
                                                                  "overlap": pools["overlap"]},
                                       "stocks": records, "linkage": link_stat}, ensure_ascii=False), "utf-8")
    out_dir = (Path(args.out).expanduser().resolve() if args.out else output_dir_for(date_iso))
    out_dir.mkdir(parents=True, exist_ok=True)
    desktop = out_dir / filename
    shutil.copy2(local, desktop)
    digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    assert digest(local) == digest(desktop)
    n_events = sum(len(x["events"]) for x in records)
    n_leaks = sum(x["stats"]["selected_leaks"] for x in records)
    n_mismatch = sum(x["stats"]["zbc_delta"] != 0 for x in records)
    print(f"完成：{len(records)}只｜封至收盘{sealed_n}｜未回封{len(records)-sealed_n}｜"
          f"事件{n_events}｜大漏单{n_leaks}｜zbc口径差异{n_mismatch}只")
    if link_stat:
        print(f"龙头联动：今日龙头 {link_stat['top']} 炸板后上板 {link_stat['ups']}/炸板 {link_stat['downs']}；"
              f"翻绿/跌停后炸板 {link_stat.get('crash_downs', 0)}/骤跌 {link_stat.get('crash_drops', 0)}；"
              f"老龙 {link_stat['dragons']} 窗口内命中 {link_stat['dragon_hits']}；"
              f"历史高标 {link_stat['hist']} 翻红 {link_stat['anchor']} → 上板 {link_stat['hist_ups']}/"
              f"骤拉 {link_stat['surges']}/转绿炸板 {link_stat['greens']}")
    print(f"输出 {local}")
    print(f"主输出 {desktop}")
    print(f"SHA256 {digest(local)}")


if __name__ == "__main__":
    main()
