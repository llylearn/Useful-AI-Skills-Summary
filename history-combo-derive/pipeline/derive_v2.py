# -*- coding: utf-8 -*-
"""历史组合 · 组合看板 v2（新口径）

今日 N 板（首板/二板/三板）涨停票为锚点：
- 找近两年来（开盘啦 kaipan_history，2024-01-01 起）该锚点股自己站上 N 板的每个历史交易日 D；
- D 当天「同身位」（同 N 板）及「低一个身位」（N-1 板，首板组无）的股票中，
  从首板起连续涨停走到 >=5 板的为「龙」；
- 锚点股展示封单比（封单额/成交额，与梯队看板同口径）；页面上所有股票标注今日领涨概念
  （F10 所属概念板块按今日涨幅取前二，与梯队看板同口径；历史龙同口径补齐）。
- 锚点股之间插入蓝色隔断行；龙的连板天数直接写在个股 tag 里。

板数截至目标交易日（今日东财池并入连板链末段，进行中的周期按已观察到的高度计）。
历史结果不是对今天的预测，不构成投资建议。北交所历史源未覆盖，不参与。
"""

import argparse
import datetime as dt
import hashlib
import io
import json
import os
import re
import sys
import time
from collections import defaultdict

import requests

PIPE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(PIPE, "data")
HOME = os.path.expanduser("~")
LIANBAN = os.path.join(HOME, ".dsh", "skills", "lianban-duizhao", "pipeline")
HISTORY_START = "2024-01-01"          # 近两年口径起点（开盘啦可靠覆盖）
MIN_DRAGON = 5                        # 龙：从首板起连续涨停 >=5
TODAY_FMT = "%Y-%m-%d"

# 输出目录按平台分流（与 xunlong-kanban 一致）：
# Windows 平铺到桌面/临时文件（DESKTOP_DIR 可覆盖）；macOS/Linux 归档到复盘目录 <年>/<N>月/<日>/
IS_WINDOWS = sys.platform.startswith("win")
DEFAULT_DESKTOP = os.environ.get("DESKTOP_DIR") or os.path.join(HOME, "Desktop", "临时文件")
DEFAULT_ROOT = os.path.join(HOME, "Documents", "A", "大A", "每日复盘")


def resolve_out_dir(out_arg, root_arg, target_date):
    """--out 优先；显式 --root 走归档结构；否则按平台：
    Windows → 桌面/临时文件，macOS/Linux → 复盘归档 <年>/<N>月/<日>/。"""
    if out_arg:
        return os.path.expanduser(out_arg)
    if root_arg:
        root = os.path.expanduser(root_arg)
    elif IS_WINDOWS:
        return os.path.expanduser(DEFAULT_DESKTOP)
    else:
        root = DEFAULT_ROOT
    return os.path.join(root, str(target_date.year), f"{target_date.month}月", str(target_date.day))

EMWEB = "https://emweb.securities.eastmoney.com/PC_HSF10/CoreConception/PageAjax"
ULIST = "https://push2his.eastmoney.com/api/qt/ulist.np/get"
DC_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
META_KEYS = ("昨日", "涨停", "连板", "多板", "破净", "百元")
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "Mozilla/5.0"})


def load_today_pool(date_str):
    """今日东财涨停池（封至收盘），优先封板时间线缓存。"""
    cache = os.path.join(LIANBAN, "seal_excel_data", f"pools_{date_str}.json")
    if os.path.exists(cache):
        with io.open(cache, encoding="utf-8") as f:
            payload = json.load(f)
        zt = payload.get("zt") or {}
        rows = zt if isinstance(zt, list) else zt.get("pool") or []
        return [(r.get("c"), r.get("n"), int(r.get("lbc") or 1)) for r in rows]
    raise SystemExit(f"缺今日池缓存 {cache}，请先跑封板时间线或梯队看板")


def load_anchor_extras():
    """梯队看板同源数据：封单额/成交额/封单比/领涨概念前二。"""
    path = os.path.join(LIANBAN, "section_data.json")
    if not os.path.exists(path):
        return {}
    with io.open(path, encoding="utf-8") as f:
        j = json.load(f)
    extras = {}
    for c in j.get("cur_cards") or []:
        extras[c["code"]] = {
            "pct": c.get("seal_turnover_pct"),
            "fund": c.get("order_amount"),
            "amount": c.get("turnover_amount"),
            "concepts": c.get("tags") or [],
            "region": c.get("region") or "",
        }
    return extras


def fetch_regions(codes):
    """datacenter 批量查注册地省份（去掉「板块」后缀），与梯队看板/字母暗示同口径。"""
    out = {}
    codes = [c for c in codes if c]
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
            except Exception:
                if attempt == 2:
                    break
                time.sleep(1.5 * (attempt + 1))
        time.sleep(0.3)
    return out


def load_dragon_regions(date_str, codes):
    """历史龙地域：datacenter 批量补齐，带缓存。"""
    os.makedirs(DATA_DIR, exist_ok=True)
    cache_path = os.path.join(DATA_DIR, f"regions_v2_{date_str}.json")
    cached = {}
    if os.path.exists(cache_path):
        try:
            cached = json.load(io.open(cache_path, encoding="utf-8"))
        except Exception:
            cached = {}
    regions = dict(cached)
    missing = [c for c in codes if c not in regions]
    if missing:
        regions.update(fetch_regions(missing))
    with io.open(cache_path, "w", encoding="utf-8") as f:
        json.dump(regions, f, ensure_ascii=False)
    hit = sum(1 for c in codes if regions.get(c))
    print(f"历史龙地域命中 {hit}/{len(codes)} 只（datacenter 注册地省份）")
    return regions


def load_history():
    with io.open(os.path.join(LIANBAN, "kaipan_history.json"), encoding="utf-8") as f:
        raw = json.load(f)
    days = sorted(d for d in raw.keys() if d >= HISTORY_START)
    by_date = {}
    names = {}
    for d in days:
        cell = {}
        for s in (raw[d].get("stocks") or []):
            cell[s["code"]] = int(s.get("lb") or 1)
            names[s["code"]] = s.get("name") or s["code"]
        by_date[d] = cell
    return days, by_date, names


def build_run_max(days, by_date):
    """run_max(code, 日D) = 从 D 日所在连板周期走到已观察末端的最高 lb。"""
    idx = {d: i for i, d in enumerate(days)}

    def run_max(code, d):
        cell = by_date.get(d) or {}
        cur = cell.get(code)
        if cur is None:
            return None
        top = cur
        for j in range(idx[d] + 1, len(days)):
            nxt = (by_date.get(days[j]) or {}).get(code)
            if nxt is None:
                break
            if nxt == top + 1:
                top = nxt
                continue
            break
        return top

    return run_max


def derive(anchors, days, by_date, names, today_dash):
    """anchors: [(code, name, N)]。返回 {N: [rows]}，每行 dict。"""
    run_max = build_run_max(days, by_date)
    hist_days = [d for d in days if d < today_dash]
    sections = {}
    stats = {"with_dragon": 0, "no_dragon": 0, "never": 0}
    for n in (1, 2, 3):
        rows = []
        for code, name, lbc in anchors:
            if lbc != n:
                continue
            hits = [d for d in hist_days if (by_date.get(d) or {}).get(code) == n]
            if not hits:
                stats["never"] += 1
                rows.append({"code": code, "name": name, "hits": 0,
                             "days": None, "total": 0})
                continue
            dragon_rows = []
            for d in hits:
                cell = by_date.get(d) or {}
                cohort = []
                for c2, lb in cell.items():
                    if lb == n or (n >= 2 and lb == n - 1):
                        cohort.append((c2, lb))
                dragons = []
                for c2, lb in sorted(cohort, key=lambda x: (-x[1], names.get(x[0], x[0]))):
                    top = run_max(c2, d)
                    if top is not None and top >= MIN_DRAGON:
                        dragons.append({
                            "code": c2,
                            "name": names.get(c2, c2),
                            "tier": "同" if lb == n else "低",
                            "board": lb,
                            "top": top,
                            "self": c2 == code,
                        })
                if dragons:
                    dragon_rows.append({"date": d, "dragons": dragons})
            if dragon_rows:
                stats["with_dragon"] += 1
                total = sum(len(r["dragons"]) for r in dragon_rows)
                rows.append({"code": code, "name": name, "hits": len(hits),
                             "days": dragon_rows, "total": total})
            else:
                stats["no_dragon"] += 1
                rows.append({"code": code, "name": name, "hits": len(hits),
                             "days": [], "total": 0})
        rows.sort(key=lambda r: (-r["total"], -r["hits"], r["name"]))
        sections[n] = rows
    return sections, stats


# ---------------------------------------------------------------- 领涨概念（历史龙补齐，梯队看板同口径）
def _emweb_code(code):
    return ("SH" if code[0] in "69" else "SZ") + code


def concept_boards(code):
    """F10 所属板块中 IS_PRECISE=1 的东财概念板块，[(board_code, name)]。"""
    if code.startswith(("4", "8", "92")):
        return []
    payload = None
    for attempt in range(3):
        try:
            r = SESSION.get(EMWEB, params={"code": _emweb_code(code)}, timeout=15)
            r.raise_for_status()
            payload = r.json()
            break
        except Exception:
            if attempt == 2:
                return []
            time.sleep(1.2 * (attempt + 1))
    out = []
    for b in payload.get("ssbk") or []:
        if str(b.get("IS_PRECISE")) != "1":
            continue
        nm = b.get("BOARD_NAME") or ""
        bc = str(b.get("BOARD_CODE") or "").strip()
        if nm and bc and not any(k in nm for k in META_KEYS):
            out.append((bc, nm))
    return out


def board_gains(board_codes):
    """push2his ulist 批量查 90.BKxxxx 当日涨幅 f3（东财同源），返回 {code: f3}。"""
    gains, codes = {}, sorted(c for c in set(board_codes) if c)
    for i in range(0, len(codes), 80):
        chunk = codes[i:i + 80]
        secids = ",".join("90.BK" + c.zfill(4) for c in chunk)
        for attempt in range(3):
            try:
                r = SESSION.get(ULIST, params={"secids": secids, "fields": "f12,f14,f3"},
                                timeout=15)
                r.raise_for_status()
                for d in ((r.json().get("data") or {}).get("diff") or []):
                    if d.get("f3") is not None and d.get("f12"):
                        gains[d["f12"].replace("BK", "")] = d["f3"]
                break
            except Exception:
                if attempt == 2:
                    break
                time.sleep(0.8 * (attempt + 1))
        time.sleep(0.25)
    return gains


def load_dragon_concepts(date_str, codes):
    """历史龙（不在今日池）领涨概念：F10 概念板块按今日涨幅取前二，带缓存。"""
    os.makedirs(DATA_DIR, exist_ok=True)
    cache_path = os.path.join(DATA_DIR, f"concepts_v2_{date_str}.json")
    cached = {}
    if os.path.exists(cache_path):
        try:
            cached = json.load(io.open(cache_path, encoding="utf-8"))
        except Exception:
            cached = {}
    boards_map = dict(cached.get("boards") or {})
    missing = [c for c in codes if c not in boards_map]
    for i, code in enumerate(missing):
        bs = concept_boards(code)
        boards_map[code] = [[bc, nm] for bc, nm in bs]
        if (i + 1) % 25 == 0:
            print(f"  概念 F10 {i+1}/{len(missing)} 只")
        time.sleep(0.15)
    all_bc = {bc for bs in boards_map.values() for bc, _ in bs}
    gains = dict(cached.get("gains") or {})
    if len(gains) < len(all_bc):
        new = board_gains(all_bc - set(gains))
        gains.update(new)
    concepts = {}
    for code in codes:
        bs = boards_map.get(code) or []
        ranked = sorted(bs, key=lambda x: -(gains.get(str(int(x[0])), -99999)))
        concepts[code] = [nm for _, nm in ranked][:2]
    with io.open(cache_path, "w", encoding="utf-8") as f:
        json.dump({"boards": boards_map, "gains": gains}, f, ensure_ascii=False)
    hit = sum(1 for c in codes if concepts.get(c))
    print(f"历史龙概念命中 {hit}/{len(codes)} 只（F10+push2his 按今日涨幅取前二）")
    return concepts


CSS = """
:root{--ink:#1f2937;--mut:#748095;--line:#e4e8ee;--bg:#f3f5f8}
*{box-sizing:border-box;margin:0;padding:0}
body{font:14px/1.6 -apple-system,"PingFang SC","Microsoft YaHei","Noto Sans SC",sans-serif;color:var(--ink);background:var(--bg);padding:20px}
h1{font-size:20px;margin-bottom:4px}
.sub{color:var(--mut);font-size:12px;margin-bottom:14px}
.stats{display:flex;flex-wrap:wrap;gap:10px;margin-bottom:16px}
.stat{background:#fff;border:1px solid var(--line);border-radius:10px;padding:8px 14px;min-width:110px}
.stat b{display:block;font-size:18px;color:#dc2626}
.stat span{font-size:11px;color:var(--mut)}
h2{font-size:15px;margin:18px 0 8px;color:#172033}
h2 em{font-style:normal;font-size:12px;color:var(--mut);margin-left:8px}
table{width:100%;border-collapse:collapse;background:#fff;border:1px solid var(--line);border-radius:10px;overflow:hidden}
th{background:#172033;color:#fff;font-size:12px;padding:8px;text-align:left;white-space:nowrap}
th.c1{width:30%}
th.c2{width:12%}
th.c3{width:58%}
td{border-top:1px solid var(--line);padding:8px;font-size:12px;vertical-align:top}
tr:nth-child(even) td{background:#fafbfd}
.anchor{font-weight:700}
.al{display:inline-flex;align-items:baseline;gap:12px;max-width:100%}
.rg{display:inline-block;background:#e8f1fb;color:#356b9a;border-radius:6px;padding:1px 8px;font-size:10.5px;font-weight:600;white-space:nowrap}
.ratio{font-size:11px;color:#c2410c;font-variant-numeric:tabular-nums;margin-top:3px;font-weight:400}
.ccs{display:flex;flex-wrap:wrap;gap:6px;margin-top:4px}
.cc{display:inline-block;background:#ffedd5;color:#c2410c;border-radius:6px;padding:2px 8px;font-size:10.5px;font-weight:400;white-space:nowrap}
.date{white-space:nowrap;color:#356b9a;font-weight:600}
.dr{display:inline-block;background:#fff1f2;color:#be123c;border:1px solid #fecdd3;border-radius:6px;padding:2px 8px;margin:3px 10px 3px 0;font-size:11.5px}
.dr.low{background:#eff6ff;color:#1d4ed8;border-color:#bfdbfe}
.dr.self{outline:2px solid #f59e0b}
.dr i{font-style:normal;font-size:10.5px;color:#9aa6b6;font-weight:400}
.dr .tb{display:inline-block;background:#dc2626;color:#fff;border-radius:4px;padding:0 5px;margin-left:5px;font-size:10px;font-weight:700;font-style:normal;white-space:nowrap}
table tr.sep td{background:#4472C4;height:9px;padding:0;border:none}
.push{background:#fff;border:1px solid var(--line);border-radius:10px;padding:10px 12px;margin-bottom:14px}
.push .ph{font-size:12.5px;font-weight:800;color:#172033;margin-bottom:7px}
.push .ph span{font-size:11px;font-weight:400;color:var(--mut);margin-left:8px}
.push .pl{display:flex;flex-wrap:wrap;gap:8px}
.push .pi{display:inline-flex;align-items:baseline;gap:6px;flex-wrap:wrap;background:#fff7ed;border:1px solid #ffedd5;border-radius:8px;padding:5px 9px;font-size:12px;max-width:100%}
.push .pi b{color:#c2410c;font-size:11px}
.push .pi .pn{font-weight:800;color:#1f2937}
.push .pi em{font-style:normal;font-weight:800;color:#c2410c;font-variant-numeric:tabular-nums}
.push .pi .plb{display:inline-block;background:#fee2e2;color:#b91c1c;border-radius:4px;padding:0 4px;font-size:10px;font-weight:700;white-space:nowrap}
.push .pi i{font-style:normal;font-size:10.5px;color:#9aa6b6}
.none{color:var(--mut)}
.foot{color:var(--mut);font-size:11px;margin-top:16px;line-height:1.8}
@media (max-width:640px){body{padding:10px}.stats{gap:6px}.stat{min-width:90px;padding:6px 10px}table{table-layout:fixed}th.c1{width:29%}th.c2{width:26%}th.c3{width:45%}td{overflow-wrap:anywhere}.date{white-space:normal}.dr{max-width:100%;white-space:normal;overflow-wrap:anywhere}.dr i{overflow-wrap:anywhere}}
"""

SECTION_ORDER = (3, 2, 1)   # 页面三组顺序：三板组 → 二板组 → 首板组（首板在最下面）
SEC_TITLE = {1: "首板组（今日首板票）", 2: "二板组（今日二板票）", 3: "三板组（今日三板票）"}
CN_NUM = "一二三"


def money(v):
    if v is None:
        return "—"
    v = float(v)
    if v >= 1e8:
        return f"{v/1e8:.2f} 亿"
    if v >= 1e4:
        return f"{v/1e4:.1f} 万"
    return f"{v:.0f}"


def anchor_cell(r, extras, concept_map):
    e = extras.get(r["code"]) or {}
    region = e.get("region") or ""
    # 名称左、地域右，两端对齐留出空隙，避免「野马电池浙江」粘在一起
    name_line = f'<div class="al"><span class="anchor">{r["name"]}</span>'
    name_line += f'<span class="rg">{region}</span></div>' if region else "</div>"
    parts = [name_line]
    if e.get("pct") is not None:
        parts.append(f'<div class="ratio">封单比 {e["pct"]:.2f}%'
                     f'（封单 {money(e.get("fund"))} / 成交 {money(e.get("amount"))}）</div>')
    tags = e.get("concepts") or concept_map.get(r["code"]) or []
    if tags:
        parts.append('<div class="ccs">' + "".join(f'<span class="cc">{t}</span>' for t in tags[:2]) + "</div>")
    return "".join(p for p in parts if p)


def dragon_cell(dragons, concept_map, region_map, today_lb):
    chips = []
    for g in dragons:
        cls = "dr" + (" low" if g["tier"] == "低" else "") + (" self" if g["self"] else "")
        mark = "（本股）" if g["self"] else ""
        tag = f'<b>{g["name"]}</b>{mark}·{g["tier"]}{g["board"]}板→{g["top"]}板'
        lb_now = today_lb.get(g["code"])
        if lb_now:
            tag += f'<span class="tb">今日{lb_now}板</span>'
        suffix = []
        if region_map.get(g["code"]):
            suffix.append(region_map[g["code"]])
        cc = concept_map.get(g["code"]) or []
        if cc:
            suffix.append("·".join(cc))
        if suffix:
            tag += f'<i>｜{"｜".join(suffix)}</i>'
        chips.append(f'<span class="{cls}">{tag}</span>')
    return "".join(chips)


def push_rank(sections):
    """被锚点股推最多的龙：同一只龙被多少只今日锚点股的历史同身位行列出来（按锚点股去重）。
    返回 [(rank, code, info)]，只取前 3 个名次（并列照列）。"""
    d = {}
    for n in (1, 2, 3):
        for r in sections.get(n) or []:
            for day in (r["days"] or []):
                for g in day["dragons"]:
                    it = d.setdefault(g["code"], {"name": g["name"], "anchors": set(), "top": 0, "label": ""})
                    it["anchors"].add(r["code"])
                    if g["top"] > it["top"]:
                        it["top"] = g["top"]
                        it["label"] = f'{g["tier"]}{g["board"]}板→{g["top"]}板'
    rows = sorted(d.items(), key=lambda kv: (-len(kv[1]["anchors"]), kv[1]["name"]))
    counts = sorted({len(v["anchors"]) for _, v in rows}, reverse=True)[:3]
    out = []
    for code, it in rows:
        n = len(it["anchors"])
        if n in counts:
            out.append((counts.index(n) + 1, code, it))
    return out


def render(date_dash, n_board, sections, stats, today_counts, extras, concept_map, region_map,
           today_lb):
    parts = ["<!doctype html><html lang=zh><head><meta charset=utf-8>",
             "<meta name=viewport content='width=device-width,initial-scale=1'>",
             f"<title>历史组合 · {date_dash}</title><style>{CSS}</style></head><body>",
             f"<h1>历史组合 · {date_dash}</h1>",
             '<div class="sub">今日首/二/三板票近两年同身位日 · 当天同身位或低一个身位走出 ≥5 连板的龙 · 锚点股含封单比与今日领涨概念</div>']
    cards = [(f"{today_counts}", "今日涨停（封至收盘）"),
             (f"{n_board[1]} / {n_board[2]} / {n_board[3]}", "首板 / 二板 / 三板"),
             (f"{stats['with_dragon']}", "有 ≥5 板龙的锚点股"),
             (f"{stats['no_dragon']}", "同身位到过但无龙"),
             (f"{stats['never']}", "近两年未到过同身位")]
    parts.append('<div class="stats">' + "".join(
        f'<div class="stat"><b>{a}</b><span>{b}</span></div>' for a, b in cards) + "</div>")
    push_items = []
    for rank, code, it in push_rank(sections):
        suffix = []
        if region_map.get(code):
            suffix.append(region_map[code])
        cc = concept_map.get(code) or []
        if cc:
            suffix.append("·".join(cc))
        lb_now = today_lb.get(code)
        now = f'<span class="plb">今日{lb_now}板</span>' if lb_now else ""
        push_items.append(
            f'<span class="pi"><b>第{rank}</b><span class="pn">{it["name"]}</span>'
            f'<span class="plb">{it["label"]}</span><em>{len(it["anchors"])} 只锚点股</em>{now}'
            + (f'<i>｜{"｜".join(suffix)}</i>' if suffix else "") + "</span>")
    parts.append('<div class="push"><div class="ph">被锚点股推最多的龙 · TOP3'
                 '<span>同一只龙被多少只今日锚点股的历史同身位行列出来（按锚点股去重，同一锚点多日列同一只龙只计 1）；按只数降序，并列照列</span></div>'
                 '<div class="pl">' + ("".join(push_items) or '<span class="none">无</span>') + "</div></div>")
    for idx, n in enumerate(SECTION_ORDER):
        rows = sections.get(n) or []
        parts.append(f'<h2>{CN_NUM[idx]}、{SEC_TITLE[n]}<em>锚点 {n_board[n]} 只 · 表格 {len(rows)} 行</em></h2>')
        parts.append('<table><tr><th class="c1">今日锚点股</th><th class="c2">历史同身位日</th>'
                     '<th class="c3">走出 ≥5 连板的龙（身位·当日板位→最高连板）</th></tr>')
        for ri, r in enumerate(rows):
            if ri > 0:
                parts.append('<tr class="sep"><td colspan="3"></td></tr>')
            cell = anchor_cell(r, extras, concept_map)
            if r["days"] is None:
                parts.append(f'<tr><td>{cell}</td>'
                             f'<td colspan="2" class="none">近两年未到过同身位（未在 {n} 板出现过）</td></tr>')
                continue
            if not r["days"]:
                parts.append(f'<tr><td>{cell}</td>'
                             f'<td colspan="2" class="none">近两年同身位 {r["hits"]} 次，'
                             f'均无走出 ≥5 连板的龙</td></tr>')
                continue
            span = len(r["days"])
            for i, day in enumerate(r["days"]):
                chips = dragon_cell(day["dragons"], concept_map, region_map, today_lb)
                td0 = (f'<td rowspan="{span}">{cell}</td>' if i == 0 else "")
                parts.append(f"<tr>{td0}<td class=date>{day['date']}</td><td>{chips}</td></tr>")
        parts.append("</table>")
    parts.append('<div class="foot">口径：今日锚点 = 东财涨停池封至收盘且 lbc∈1~3 的股票；'
                 f"历史同身位日 = {HISTORY_START} 起开盘啦历史池内该股 lb 同为今日板数的交易日；"
                 "同身位 = 当日同 N 板，低一个身位 = 当日 N-1 板（首板组仅同身位）；"
                 f"龙 = 从首板起连续涨停 ≥{MIN_DRAGON} 板（含首板当天），板数截至 {date_dash}，进行中的周期按已观察高度计；"
                 "封单比 = 收盘封单额 ÷ 全天成交额（与梯队看板同口径）；"
                 "领涨概念 = F10 所属概念板块按今日涨幅取前二（与梯队看板同口径，历史龙同口径补齐）；"
                 "地域 = 东财 F10 注册地省份（与梯队看板同口径）；"
                 "被锚点股推最多的龙 = 同一只龙被多少只今日锚点股的历史同身位行列出来（按锚点股去重，同一锚点多日列同一只龙只计 1），TOP3 按只数降序、并列照列；"
                 "北交所历史源未覆盖，不参与。历史结果不是对今天的预测，不构成投资建议。</div>")
    parts.append("</body></html>")
    return "".join(parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True, help="目标交易日 yyyyMMdd")
    ap.add_argument("--out", default=None,
                    help="主输出目录（默认：Windows 桌面/临时文件；macOS/Linux 复盘归档目录）")
    ap.add_argument("--root", default=None,
                    help="macOS/Linux 复盘根目录，默认 ~/Documents/A/大A/每日复盘")
    args = ap.parse_args()

    today_dash = dt.datetime.strptime(args.date, "%Y%m%d").strftime(TODAY_FMT)
    pool = load_today_pool(args.date)
    anchors = [(c, n, lb) for c, n, lb in pool
               if lb in (1, 2, 3) and not c.startswith(("4", "8", "92"))]
    n_board = {n: sum(1 for _, _, lb in anchors if lb == n) for n in (1, 2, 3)}
    today_counts = len(pool)
    today_lb = {c: lb for c, n, lb in pool}

    days, by_date, names = load_history()
    # 今日东财池并入连板链末端：进行中的周期可算到今日高度
    today_cell = {c: lb for c, n, lb in pool}
    days = [d for d in days if d < today_dash] + [today_dash]
    by_date[today_dash] = today_cell
    for c, n, lb in pool:
        names.setdefault(c, n)

    sections, stats = derive(anchors, days, by_date, names, today_dash)

    # 封单比（梯队看板同源）+ 领涨概念（锚点取梯队看板 tags，历史龙 F10 补齐）
    extras = load_anchor_extras()
    anchor_codes = {c for c, _, _ in anchors}
    dragon_codes = set()
    for n in (1, 2, 3):
        for r in sections[n]:
            for d in (r["days"] or []):
                for g in d["dragons"]:
                    dragon_codes.add(g["code"])
    fetch_codes = sorted(dragon_codes - anchor_codes)
    print(f"历史龙去重 {len(dragon_codes)} 只，其中不在今日池 {len(fetch_codes)} 只，补齐概念")
    concept_map = load_dragon_concepts(args.date, fetch_codes)
    region_map = load_dragon_regions(args.date, fetch_codes)
    # 锚点股与今日在池的龙：概念与地域直接用梯队看板数据（同口径）
    for c in (anchor_codes | dragon_codes):
        e = extras.get(c) or {}
        if e.get("concepts"):
            concept_map[c] = e["concepts"][:2]
        if e.get("region"):
            region_map[c] = e["region"]

    html = render(today_dash, n_board, sections, stats, today_counts, extras,
                  concept_map, region_map, today_lb)

    target = dt.datetime.strptime(args.date, "%Y%m%d")
    main_out = resolve_out_dir(args.out, args.root, target)
    os.makedirs(main_out, exist_ok=True)
    out_dir = os.path.join(PIPE, "output")
    os.makedirs(out_dir, exist_ok=True)
    fname = f"历史组合_{today_dash}.html"
    for path in (os.path.join(main_out, fname), os.path.join(out_dir, fname)):
        with io.open(path, "w", encoding="utf-8") as f:
            f.write(html)

    def sha(p):
        h = hashlib.sha256()
        with open(p, "rb") as f:
            h.update(f.read())
        return h.hexdigest()
    h1, h2 = sha(os.path.join(main_out, fname)), sha(os.path.join(out_dir, fname))
    print(f"主输出 {os.path.join(main_out, fname)}")
    print(f"留档 {os.path.join(out_dir, fname)}")
    print("SHA256", h1)
    print("hash 一致" if h1 == h2 else "hash 不一致 ✗")
    for n in SECTION_ORDER:
        rows = sections.get(n) or []
        dragons = sum(len(d["dragons"]) for r in rows for d in (r["days"] or []))
        print(f"{n}板组：锚点 {n_board[n]} 只，行 {len(rows)}，龙 {dragons} 条")
    pr = push_rank(sections)
    print("被锚点股推最多的龙 TOP3：" + ("；".join(
        f"第{rank} {it['name']}({code}) {len(it['anchors'])} 只锚点股 {it['label']}"
        for rank, code, it in pr) or "无"))


if __name__ == "__main__":
    main()
