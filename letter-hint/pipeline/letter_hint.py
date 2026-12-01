# -*- coding: utf-8 -*-
"""字母暗示 · 按当天上板股票名称的拼音首字母生成 26 字母索引表。

口径(2026-12-01 定版):
1. 股票范围 = 当天全部上板(触板)股票,含收盘未回封;另附封至收盘子集。
2. 名称中「科技」「股份」整词剔除。
3. 名称里的拉丁字母不参与统计(万科A 只算 k、w),但展示仍用全名。
4. 剩余汉字取拼音首字母,整串转换以保留多音字读音(厦门钨业 -> xmwy)。
5. 同一只股票里的重复字母只计一次(香飘飘 xpp -> p 只算一次)。
6. 地域取东财 f128 / 公司资料省份,缺失留空。

数据来源:
- 若有 封板时间线 的 events_<date>.json(本目录或同级 lianban-duizhao/pipeline),直接复用;
- 否则独立取东财 getTopicZTPool + getTopicZBPool(几秒,不抓分时逐笔);
- 未回封股票的触板高度 = 昨日连板数 + 1,昨日数据读 kaipan_history.json(可选),
  读不到时按首板处理。

用法:
  python letter_hint.py --date 20261201
  python letter_hint.py --date 20261201 --no-fetch
输出:
  <DESKTOP_DIR>/字母暗示_<YYYY-MM-DD>.xlsx,并在本目录留档一份(双端 hash 一致)
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
import sys
import time
from collections import Counter
from pathlib import Path

import requests
from pypinyin import Style, lazy_pinyin
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent
DATA = BASE / "seal_excel_data"
SKILLS_ROOT = BASE.parent.parent                    # ~/.dsh/skills
LIANBAN = SKILLS_ROOT / "lianban-duizhao" / "pipeline"
DESKTOP = Path(os.environ.get("DESKTOP_DIR", str(Path.home() / "Desktop" / "临时文件")))
LETTERS = "abcdefghijklmnopqrstuvwxyz"
FONT_NAME = "微软雅黑"          # 统一字体,避免不同机器默认字体不同导致观感差异
DROP_WORDS = ("科技", "股份")
DC_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
UT = "7eea3edcaed734bea9cbfc24409ed989"

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Referer": "https://data.eastmoney.com/",
})


# ---------- 名称处理 ----------
def display_name(name):
    """展示名:去空格、全角字母/数字转半角(万  科Ａ -> 万科A)。"""
    out = []
    for ch in str(name):
        if ch.isspace():
            continue
        if ("\uff21" <= ch <= "\uff3a") or ("\uff41" <= ch <= "\uff5a") or ("\uff10" <= ch <= "\uff19"):
            out.append(chr(ord(ch) - 0xFEE0))
        else:
            out.append(ch)
    return "".join(out)


def clean_name(name):
    """统计用名:展示名再去掉「科技」「股份」。"""
    s = display_name(name)
    for w in DROP_WORDS:
        s = s.replace(w, "")
    return s


def to_letters(name):
    """剔除拉丁字母/数字后,整串取拼音首字母(保留多音字上下文)。"""
    keep = []
    for ch in name:
        if ch.isascii():
            continue                       # 拉丁字母与数字都不统计
        if ("\uff21" <= ch <= "\uff3a") or ("\uff41" <= ch <= "\uff5a") or ("\uff10" <= ch <= "\uff19"):
            continue
        keep.append(ch)
    out = []
    for tok in lazy_pinyin("".join(keep), style=Style.FIRST_LETTER):
        if not tok:
            continue
        first = tok[0]
        if first.isalpha():
            out.append(first.lower())
    return "".join(out)


def uniq_letters(letters):
    """同一只股票内重复字母只计一次。"""
    seen, out = set(), ""
    for ch in letters:
        if ch not in seen:
            seen.add(ch)
            out += ch
    return out


# ---------- 数据源 ----------
def fetch_pool(endpoint, date):
    params = {"ut": UT, "dpt": "wz.ztzt", "Pageindex": 0, "pagesize": 500,
              "sort": "fbt:asc", "date": date}
    r = SESSION.get(f"https://push2ex.eastmoney.com/{endpoint}", params=params, timeout=20)
    data = (r.json().get("data") or {})
    if str(data.get("qdate") or "") != date:
        raise RuntimeError(f"{endpoint} qdate={data.get('qdate')} != {date}")
    return data.get("pool") or []


def previous_lbs(date_iso):
    """昨日(最近一个历史日)各股连板高度,用于未回封股票的触板高度。"""
    for path in (DATA / "kaipan_history.json", LIANBAN / "kaipan_history.json"):
        if not path.exists():
            continue
        try:
            hist = json.loads(path.read_text("utf-8"))
        except Exception:
            continue
        dates = [d for d in sorted(hist) if d < date_iso]
        if not dates:
            continue
        prev = dates[-1]
        return {s["code"]: s["lb"] for s in hist[prev].get("stocks", [])}
    return {}


def event_cache_paths(date_compact):
    yield DATA / f"events_{date_compact}.json"
    yield LIANBAN / "seal_excel_data" / f"events_{date_compact}.json"


def load_stocks(date_compact, no_fetch=False):
    iso = f"{date_compact[:4]}-{date_compact[4:6]}-{date_compact[6:]}"
    for path in event_cache_paths(date_compact):
        if path.exists():
            ev = json.loads(path.read_text("utf-8"))
            stocks = [{"code": s["code"], "name": s["name"], "board": s["board"],
                       "closed": bool(s["closed"])} for s in ev["stocks"]]
            return stocks, f"复用封板时间线缓存 {path.name}({len(stocks)} 只)"
    if no_fetch:
        raise SystemExit("没有 events 缓存,且指定了 --no-fetch")

    zt = fetch_pool("getTopicZTPool", date_compact)
    zb = fetch_pool("getTopicZBPool", date_compact)
    merged = {}
    for source, rows in (("ZB", zb), ("ZT", zt)):
        for item in rows:
            merged[item["c"]] = dict(item, _pool=source)
    prev = previous_lbs(iso)
    stocks = []
    for code, item in merged.items():
        closed = item["_pool"] == "ZT"
        if closed:
            board = int(item.get("lbc") or 1)
        else:
            lb = prev.get(code)
            board = int(lb) + 1 if lb else 1
        stocks.append({"code": code, "name": item["n"], "board": board, "closed": closed})
    return stocks, (f"东财涨停池 {len(zt)} + 炸板池 {len(zb)}"
                    f"(重叠 {len(set(x['c'] for x in zt) & set(x['c'] for x in zb))}),共 {len(stocks)} 只")


def resolve_trading_date(d, no_fetch=False):
    """指定日无数据(非交易日/未收盘)时,向前回退到最近有涨停池的交易日。"""
    if no_fetch or any(p.exists() for p in event_cache_paths(d)):
        return d
    base = dt.datetime.strptime(d, "%Y%m%d").date()
    for k in range(0, 8):
        cand = base - dt.timedelta(days=k)
        if cand.weekday() >= 5:
            continue
        c = cand.strftime("%Y%m%d")
        try:
            if fetch_pool("getTopicZTPool", c):
                if c != d:
                    print(f"  {d} 无当日数据,回退到 {c}")
                return c
        except Exception:
            continue
        time.sleep(0.3)
    return d


# ---------- 地域 ----------
def fetch_regions(codes):
    out = {}
    for i in range(0, len(codes), 50):
        chunk = codes[i:i + 50]
        flt = "(SECURITY_CODE in (" + ",".join(f'"{c}"' for c in chunk) + "))"
        for attempt in range(3):
            try:
                r = SESSION.get(DC_URL, params={
                    "reportName": "RPT_F10_BASIC_ORGINFO",
                    "columns": "SECURITY_CODE,PROVINCE",
                    "filter": flt, "pageNumber": 1, "pageSize": 100,
                    "source": "HSF10", "client": "PC"}, timeout=25)
                for row in ((r.json().get("result") or {}).get("data") or []):
                    p = (row.get("PROVINCE") or "").strip()
                    if p.endswith("板块"):
                        p = p[:-2]
                    out[str(row.get("SECURITY_CODE"))] = p
                break
            except Exception as e:
                print(f"  地域批次 {i//50+1} 第{attempt+1}次失败: {type(e).__name__}")
                time.sleep(2)
        time.sleep(0.3)
    return out


def load_regions(date_compact, stocks, no_fetch=False):
    iso = f"{date_compact[:4]}-{date_compact[4:6]}-{date_compact[6:]}"
    regions = {}
    cache = DATA / f"regions_{date_compact}.json"
    if cache.exists():
        regions.update(json.loads(cache.read_text("utf-8")))
    # 对照看板抓过的地域(同日)可复用
    extra_f = LIANBAN / "stock_extra.json"
    if extra_f.exists():
        try:
            raw = json.loads(extra_f.read_text("utf-8"))
            if raw.get("_date") in (iso, None):
                for code, v in (raw.get("targets") or {}).items():
                    if v.get("region") and code not in regions:
                        regions[code] = v["region"]
        except Exception:
            pass
    missing = [s["code"] for s in stocks if not regions.get(s["code"])]
    if missing and not no_fetch:
        print(f"地域缺 {len(missing)} 只,datacenter 兜底")
        regions.update(fetch_regions(missing))
        DATA.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(regions, ensure_ascii=False), "utf-8")
    still = [s["name"] for s in stocks if not regions.get(s["code"])]
    if still:
        print(f"  !! 仍缺地域 {len(still)} 只: {still[:8]}")
    return regions


# ---------- 工作簿 ----------
THIN = Side(style="thin", color="D9E2EC")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def sheet_columns(ws, rows):
    """26 字母横排:第1行字母、第2行只数、第3行起「名称 地域」。"""
    for i, ch in enumerate(LETTERS):
        c = ws.cell(1, i + 1, ch)
        c.font = Font(name=FONT_NAME, bold=True, size=14, color="1F2937")
        c.fill = PatternFill("solid", fgColor="E8F1FB")
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = BORDER
        ws.column_dimensions[get_column_letter(i + 1)].width = 17
    ws.row_dimensions[1].height = 24

    buckets = {ch: [] for ch in LETTERS}
    for r in rows:
        for ch in r["uniq"]:
            if ch in buckets:
                buckets[ch].append(r)
    for i, ch in enumerate(LETTERS):
        c = ws.cell(2, i + 1, f"{len(buckets[ch])} 只")
        c.font = Font(name=FONT_NAME, size=9, color="6B7280", italic=True)
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = BORDER

    deepest = max((len(v) for v in buckets.values()), default=0)
    for i, ch in enumerate(LETTERS):
        for j, r in enumerate(buckets[ch]):
            c = ws.cell(3 + j, i + 1, f'{r["name"]} {r["region"] or "—"}')
            c.font = Font(name=FONT_NAME, size=10, color="111827")
            c.alignment = Alignment(horizontal="left", vertical="center")
            c.border = BORDER
    for row in range(3, 3 + deepest):
        ws.row_dimensions[row].height = 18
    ws.freeze_panes = "A3"


def build_workbook(date_compact, rows, note):
    wb = Workbook()
    ws = wb.active
    ws.title = "字母统计"
    ws.append(["字母", f"全部上板({len(rows)}只)", f"封至收盘({sum(r['closed'] for r in rows)}只)", "占比(全部)"])
    all_cnt = Counter(ch for r in rows for ch in r["uniq"])
    closed_cnt = Counter(ch for r in rows if r["closed"] for ch in r["uniq"])
    total, closed_total = sum(all_cnt.values()), sum(closed_cnt.values())
    for ch in LETTERS:
        ws.append([ch, all_cnt.get(ch, 0), closed_cnt.get(ch, 0),
                   round(all_cnt.get(ch, 0) / total * 100, 2) if total else 0])
    ws.append(["合计", total, closed_total, 100.0])
    for cell in ws[1]:
        cell.font = Font(name=FONT_NAME, bold=True, size=10, color="1F2937")
        cell.fill = PatternFill("solid", fgColor="E8F1FB")
    for col, w in (("A", 8), ("B", 18), ("C", 18), ("D", 12)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A2"

    sheet_columns(wb.create_sheet("全部上板"), rows)
    closed_rows = [r for r in rows if r["closed"]]
    if closed_rows:
        sheet_columns(wb.create_sheet("封至收盘"), closed_rows)

    ws4 = wb.create_sheet("明细")
    ws4.append(["代码", "名称", "剔除「科技/股份」", "首字母(去重)", "首字母(原始)",
                "地域", "触板高度", "收盘状态"])
    for cell in ws4[1]:
        cell.font = Font(name=FONT_NAME, bold=True, size=10, color="1F2937")
        cell.fill = PatternFill("solid", fgColor="E8F1FB")
    for r in rows:
        ws4.append([r["code"], r["name"], r["cleaned"], r["uniq"], r["letters"],
                    r["region"], r["board"], "封至收盘" if r["closed"] else "未回封"])
    for col, w in (("A", 10), ("B", 14), ("C", 20), ("D", 16), ("E", 16),
                   ("F", 10), ("G", 10), ("H", 10)):
        ws4.column_dimensions[col].width = w
    ws4.freeze_panes = "A2"

    ws5 = wb.create_sheet("口径说明")
    for row in [
        ["数据日期", note["date"]],
        ["股票范围", note["scope"]],
        ["名称处理", "整词剔除「科技」「股份」；名称里的拉丁字母不参与统计（万科A 只算 k、w），展示仍用全名"],
        ["字母来源", "剩余汉字取拼音首字母；整串转换以保留多音字（厦门钨业 → xmwy）"],
        ["重复字母", "同一只股票的重复字母只计一次（香飘飘 xpp → p 只算一次）"],
        ["列内排序", "按触板高度降序，同高度按名称升序"],
        ["地域口径", "东财 f128 / 公司资料省份，去掉「板块」后缀；无源时显示 —"],
        ["合计", note["total"]],
        ["生成时间", note["ts"]],
    ]:
        ws5.append(row)
    ws5.column_dimensions["A"].width = 12
    ws5.column_dimensions["B"].width = 95
    for cell in ws5["B"]:
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    return wb


def sha16(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=dt.date.today().strftime("%Y%m%d"))
    ap.add_argument("--out", default=str(DESKTOP))
    ap.add_argument("--no-fetch", action="store_true")
    args = ap.parse_args()

    d = resolve_trading_date(args.date, args.no_fetch)
    iso = f"{d[:4]}-{d[4:6]}-{d[6:]}"
    stocks, scope = load_stocks(d, args.no_fetch)
    regions = load_regions(d, stocks, args.no_fetch)

    rows = []
    for s in stocks:
        cleaned = clean_name(s["name"])
        letters = to_letters(cleaned)
        rows.append({
            "code": s["code"], "name": display_name(s["name"]), "cleaned": cleaned,
            "letters": letters, "uniq": uniq_letters(letters),
            "region": regions.get(s["code"], ""), "board": s["board"],
            "closed": bool(s["closed"]),
        })
    rows.sort(key=lambda r: (-r["board"], r["name"]))

    empty = [r["name"] for r in rows if not r["uniq"]]
    total = sum(len(r["uniq"]) for r in rows)
    note = {
        "date": iso,
        "scope": f"{scope}；封至收盘 {sum(r['closed'] for r in rows)} 只、"
                 f"未回封 {sum(not r['closed'] for r in rows)} 只",
        "total": f"{len(rows)} 只股票、共 {total} 个「股票-字母」格（同一股票重复字母只计一次）",
        "ts": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    wb = build_workbook(d, rows, note)

    out_dir = Path(args.out).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"字母暗示_{iso}.xlsx"
    local = BASE / name
    wb.save(local)
    dest = out_dir / name
    shutil.copy(local, dest)

    print(scope)
    print(f"字母为空 {len(empty)} 只 {empty[:5]}")
    print(f"「股票-字母」格 {total} 个,平均 {total / len(rows):.2f} 个/只")
    print(f"输出 {local}  {sha16(local)}")
    print(f"主输出 {dest}  {sha16(dest)}")
    assert sha16(local) == sha16(dest), "双端 hash 不一致"
    print("hash 一致 ✓")


if __name__ == "__main__":
    main()
