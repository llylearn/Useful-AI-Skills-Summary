# -*- coding: utf-8 -*-
"""字母暗示 · 按当天上板股票名称的拼音首字母生成 26 字母 HTML 索引页。

口径(2026-12-02 定版):
1. 股票范围 = 当天封至收盘的涨停股;收盘未回封(炸板池)整页排除。
2. 名称中「科技」「股份」整词剔除。
3. 名称里的拉丁字母不参与统计(万科A 只算 k、w),但展示仍用全名。
4. 剩余汉字取拼音首字母,整串转换以保留多音字读音(厦门钨业 -> xmwy)。
5. 同一只股票里的重复字母只计一次(香飘飘 xpp -> p 只算一次)。
6. 地域取东财 f128 / 公司资料省份,缺失留空。
7. 列内先按连板天数分组(高板在上);
   同一板位内按封单比 = 收盘封单额 ÷ 全天成交额 降序。
8. 两字母组合**不区分先后**(sc 与 cs 同一列,按字母序命名),只命中一只的组合整列省略。
9. 点击个股弹窗展示:板位、封单额、成交额、封单比、首封时间、地域、行业、今日领涨概念(前二)。

数据来源:
- 封板时间线 events_<date>.json(本目录 / lianban-duizhao / seal-timeline),复用板位与收盘状态;
- 封单额 fund、成交额 amount 取东财涨停池/炸板池原始 JSON;
- 领涨概念:东财 F10「所属板块」中 IS_PRECISE=1 的概念板块,按板块当日涨幅取前二;
- 地域:东财 datacenter RPT_F10_BASIC_ORGINFO 的 PROVINCE。

用法:
  python letter_hint.py --date 20261201
  python letter_hint.py --date 20261201 --no-fetch
输出:
  ~/Documents/A/大A/每日复盘/<年>/<N>月/<日>/字母暗示_<YYYY-MM-DD>.html,
  并在本目录留档一份(双端 hash 一致)
"""
import argparse
import datetime as dt
import hashlib
import html
import json
import os
import shutil
import sys
import time
from collections import Counter
from pathlib import Path

import requests
from pypinyin import Style, lazy_pinyin

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent
DATA = BASE / "seal_excel_data"
SKILLS_ROOT = BASE.parent.parent                    # ~/.dsh/skills
LIANBAN = SKILLS_ROOT / "lianban-duizhao" / "pipeline"
SEAL_TIMELINE = SKILLS_ROOT / "seal-timeline" / "pipeline"
WINDOWS = os.name == "nt"
# Windows 直接放「桌面\临时文件」；其它系统沿用 每日复盘/<年>/<N>月/<日>/
DEFAULT_REVIEW_ROOT = (Path.home() / "Desktop" / "临时文件") if WINDOWS \
    else (Path.home() / "Documents" / "A" / "大A" / "每日复盘")
REVIEW_ROOT = Path(os.environ.get("REVIEW_DIR", str(DEFAULT_REVIEW_ROOT)))
LETTERS = "abcdefghijklmnopqrstuvwxyz"
DROP_WORDS = ("科技", "股份")
DC_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
EMWEB = "https://emweb.securities.eastmoney.com/PC_HSF10/CoreConception/PageAjax"
QUOTE = "https://push2.eastmoney.com/api/qt/stock/get"
UT = "7eea3edcaed734bea9cbfc24409ed989"

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Referer": "https://quote.eastmoney.com/",
})


def review_dir(date_iso):
    """Windows 平铺到 桌面/临时文件；其它系统为 每日复盘/<年>/<N>月/<日>/。"""
    if WINDOWS:
        return REVIEW_ROOT
    year, month, day = date_iso.split("-")
    return REVIEW_ROOT / year / f"{int(month)}月" / str(int(day))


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


def pairs_of(uniq):
    """任意两字母组合,**不区分先后**:jdzy -> dj/dz/dy/jz/jy/zy。

    组合按字母序归一并命名,sc 与 cs 视为同一列,避免同一对字母被拆成两列。
    """
    letters = sorted(set(uniq))
    out = []
    for i, a in enumerate(letters):
        for b in letters[i + 1:]:
            out.append(a + b)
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
    yield SEAL_TIMELINE / "seal_excel_data" / f"events_{date_compact}.json"


def pool_cache_paths(date_compact):
    yield DATA / f"pools_{date_compact}.json"
    yield LIANBAN / "seal_excel_data" / f"pools_{date_compact}.json"
    yield SEAL_TIMELINE / "seal_excel_data" / f"pools_{date_compact}.json"


def load_pool_meta(date_compact, no_fetch=False):
    """原始涨停池/炸板池:封单额 fund、成交额 amount、行业 hybk、首封 fbt。"""
    raw = None
    for path in pool_cache_paths(date_compact):
        if path.exists():
            raw = json.loads(path.read_text("utf-8"))
            break
    if raw is None:
        if no_fetch:
            return {}
        raw = {"zt": fetch_pool("getTopicZTPool", date_compact),
               "zb": fetch_pool("getTopicZBPool", date_compact)}
        DATA.mkdir(parents=True, exist_ok=True)
        (DATA / f"pools_{date_compact}.json").write_text(
            json.dumps(raw, ensure_ascii=False), "utf-8")
    meta = {}
    for key in ("zt", "zb"):
        for item in raw.get(key) or []:
            meta[str(item["c"])] = item
    return meta


def load_stocks(date_compact, no_fetch=False):
    iso = f"{date_compact[:4]}-{date_compact[4:6]}-{date_compact[6:]}"
    meta = load_pool_meta(date_compact, no_fetch)
    for path in event_cache_paths(date_compact):
        if path.exists():
            ev = json.loads(path.read_text("utf-8"))
            stocks = [{"code": s["code"], "name": s["name"], "board": s["board"],
                       "closed": bool(s["closed"])} for s in ev["stocks"]]
            all_n = len(stocks)
            return (_enrich(stocks, meta),
                    f"复用封板时间线缓存 {path.name}(封至收盘 {sum(s['closed'] for s in stocks)} 只,"
                    f"未回封 {all_n - sum(s['closed'] for s in stocks)} 只)",
                    all_n - sum(s["closed"] for s in stocks))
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
    all_n = len(stocks)
    sealed_n = sum(s["closed"] for s in stocks)
    return (_enrich(stocks, meta),
            f"东财涨停池 {len(zt)} + 炸板池 {len(zb)}"
            f"(重叠 {len(set(x['c'] for x in zt) & set(x['c'] for x in zb))}),"
            f"封至收盘 {sealed_n} 只,未回封 {all_n - sealed_n} 只",
            all_n - sealed_n)


def _enrich(stocks, meta):
    for s in stocks:
        item = meta.get(s["code"]) or {}
        s["fund"] = float(item.get("fund") or 0)
        s["amount"] = float(item.get("amount") or 0)
        s["industry"] = item.get("hybk") or ""
        fbt = item.get("fbt")
        s["first"] = (f"{int(fbt):06d}"[:2] + ":" + f"{int(fbt):06d}"[2:4] + ":"
                      + f"{int(fbt):06d}"[4:]) if fbt else ""
        s["ratio"] = (s["fund"] / s["amount"] * 100) if (s["closed"] and s["amount"] > 0) else None
    return stocks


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
    regions = {}
    cache = DATA / f"regions_{date_compact}.json"
    if cache.exists():
        regions.update(json.loads(cache.read_text("utf-8")))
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


# ---------- 领涨概念 ----------
META = ("昨日", "涨停", "连板", "多板", "破净", "百元")


def emweb_code(code):
    """emweb F10 需要 SH/SZ 前缀(北交所不支持,调用方退回行业标签)。"""
    return ("SH" if code[0] in "69" else "SZ") + code


def concept_boards(code):
    """F10 所属板块中 IS_PRECISE=1 的即东财概念板块,返回 [(board_code, name)]。"""
    if code.startswith(("4", "8", "92")):
        return []
    for attempt in range(3):
        try:
            r = SESSION.get(EMWEB, params={"code": emweb_code(code)}, timeout=15)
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
        name = b.get("BOARD_NAME") or ""
        bc = str(b.get("BOARD_CODE") or "").strip()
        if name and bc and not any(k in name for k in META):
            out.append((bc, name))
    return out


def board_gains(board_codes, pause=0.28):
    """逐板块查 stock/get 的 f170(涨跌幅×100)。push2 被限流时返回空,调用方退回涨停家数。
    连续 4 个板块拿不到涨幅即判定接口不可用并提前退出，避免限流时逐板块空等。
    """
    gains, codes = {}, sorted(board_codes)
    miss = 0
    for i, bc in enumerate(codes):
        before = len(gains)
        for attempt in range(3):
            try:
                r = SESSION.get(QUOTE, params={"secid": f"90.BK{bc.zfill(4)}",
                                               "fields": "f12,f14,f170"}, timeout=6)
                r.raise_for_status()
                d = r.json().get("data") or {}
                if d.get("f170") is not None:
                    gains[bc] = d["f170"] / 100.0
                break
            except Exception:
                if attempt == 2:
                    break
                time.sleep(0.8 * (attempt + 1))
        miss = 0 if len(gains) > before else miss + 1
        if miss >= 4:
            print(f"  板块涨幅连续 {miss} 个失败,判定 push2 限流,改用涨停家数排序")
            break
        time.sleep(pause)
        if (i + 1) % 40 == 0:
            print(f"  板块涨幅 {i+1}/{len(codes)},成功 {len(gains)}")
    return gains


def load_concepts(date_compact, stocks, no_fetch=False):
    """返回 (concepts, metric)。
    concepts = {code: [[概念名, 当日涨幅或 None, 今日同概念涨停家数], ...]};
    metric   = "gain"(按当日涨幅排) | "count"(涨幅接口限流,按涨停家数排)。
    缓存存下每只股的原始概念板块,涨幅接口恢复后重跑可直接升级,不用再抓 F10。
    """
    cache = DATA / f"concepts_{date_compact}.json"
    cached = {}
    if cache.exists():
        try:
            cached = json.loads(cache.read_text("utf-8"))
        except Exception:
            cached = {}
    boards_by_code = dict(cached.get("boards") or {})
    missing_codes = [s["code"] for s in stocks if s["code"] not in boards_by_code]
    if missing_codes and no_fetch:
        return cached.get("concepts") or {}, cached.get("metric", "count")
    if missing_codes:
        print(f"领涨概念:F10 补取 {len(missing_codes)} 只的所属概念板块")
        for i, code in enumerate(missing_codes, 1):
            boards = concept_boards(code)
            if boards:
                boards_by_code[code] = [[bc, name] for bc, name in boards]
            if i % 25 == 0:
                print(f"  已取 {i}/{len(missing_codes)} 只,命中 {len(boards_by_code)}")
            time.sleep(0.12)

    counts = Counter(bc for boards in boards_by_code.values() for bc, _ in boards)
    all_boards = set(counts) or set(cached.get("counts") or {})
    gains, metric = dict(cached.get("gains") or {}), cached.get("metric", "count")

    if not no_fetch and len(gains) < len(all_boards) * 0.5:
        probe_codes = sorted(all_boards)[:3]
        probe = board_gains(probe_codes, pause=0.5) if probe_codes else {}
        if len(probe) >= 2:
            metric = "gain"
            gains.update(probe)
            rest = sorted(all_boards - set(gains))
            print(f"板块涨幅可用,补齐其余 {len(rest)} 个概念板块")
            gains.update(board_gains(rest))
        else:
            metric = "count"
            gains = {}
            print("  板块涨幅接口受限,本次按「今日同概念涨停家数」排序")

    # 只要最终涨幅覆盖不全，就整页回退为家数排序；不混用部分涨幅和家数。
    if metric == "gain" and len(gains) < len(all_boards):
        n_gain = len(gains)
        metric = "count"
        gains = {}
        print(f"  板块涨幅仅覆盖 {n_gain}/{len(all_boards)},整页改按涨停家数排序")
    if metric == "count":
        gains = {}

    concepts = {}
    for code, boards in boards_by_code.items():
        if metric == "gain":
            ranked = sorted(boards, key=lambda x: (-gains.get(x[0], -999), -counts.get(x[0], 0)))
        else:
            ranked = sorted(boards, key=lambda x: (-counts.get(x[0], 0), x[1]))
        concepts[code] = [[name, round(gains[bc], 2) if metric == "gain" and bc in gains else None,
                           counts.get(bc, 0)] for bc, name in ranked[:2]]
    if not concepts and cached.get("concepts"):
        concepts = cached["concepts"]

    DATA.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"date": f"{date_compact[:4]}-{date_compact[4:6]}-{date_compact[6:]}",
                                 "metric": metric, "gains": gains, "counts": counts,
                                 "boards": boards_by_code, "concepts": concepts},
                                ensure_ascii=False), "utf-8")
    print(f"  概念命中 {len(concepts)}/{len(stocks)} 只,排序口径 {metric}")
    return concepts, metric


# ---------- HTML ----------
CSS = """
*{box-sizing:border-box}
body{margin:0;background:#F3F5F8;color:#1F2937;
  font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei","Noto Sans SC",sans-serif;
  -webkit-font-smoothing:antialiased}
header{padding:26px 26px 14px}
h1{margin:0 0 6px;font-size:24px;letter-spacing:.4px}
h1 span{font-size:14px;font-weight:500;color:#6B7280;margin-left:8px}
.sub{font-size:12.5px;color:#6B7280;line-height:1.7}
.sub b{color:#1F2937;font-weight:700}
.legend{display:flex;flex-wrap:wrap;gap:14px;margin-top:10px;font-size:11.5px;color:#6B7280}
.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:4px;vertical-align:-1px}
.dot{background:#92D050}
.board{display:grid;grid-template-columns:repeat(auto-fit,minmax(118px,1fr));
  gap:9px;padding:8px 26px 30px;align-items:start}
.col{background:#fff;border:1px solid #E4E8EE;border-radius:10px;overflow:hidden;
  box-shadow:0 1px 2px rgba(16,24,40,.04)}
.letter{background:#E8F1FB;color:#1F2937;font-weight:800;font-size:15px;
  text-align:center;padding:5px 0 4px;letter-spacing:1px}
.cnt{text-align:center;font-size:10.5px;color:#8494A8;padding:2px 0 5px;
  border-bottom:1px solid #EFF2F6}
.grp{padding:0 6px}
.glabel{display:flex;justify-content:space-between;align-items:center;
  font-size:10px;font-weight:700;color:#2563EB;padding:7px 2px 3px;
  border-bottom:1px dashed #DBE6F5;margin-bottom:2px}
.glabel em{font-style:normal;color:#93A3B8;font-weight:600}
.grp.first .glabel{color:#B45309}
.grp.sealed .glabel{background:#DC2626;color:#FFF;padding:5px 6px;
  border-bottom:0;border-radius:4px;margin:4px 0 3px}
.grp.sealed .glabel em{color:#FFF}
.it{display:flex;flex-direction:column;gap:1px;padding:4px 5px;border-radius:6px;
  cursor:pointer;transition:background .12s}
.it:hover{background:#F0F6FF}
.it:focus{outline:2px solid #BFD7FF;outline-offset:-2px}
.it .l1{display:flex;justify-content:space-between;align-items:baseline;gap:4px}
.it .nm{font-size:12px;font-weight:700;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.it .rg{font-size:9.5px;color:#9AA6B6;white-space:nowrap}
.it .l2{display:flex;justify-content:space-between;align-items:baseline;gap:4px}
.it .rg2{font-size:9.5px;color:#9AA6B6;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.it .rt{font-size:10px;font-weight:700;color:#C2410C;font-variant-numeric:tabular-nums;white-space:nowrap}
.it .hs{font-size:9.5px;font-weight:700;color:#475569;background:#EEF2F7;border:1px solid #DCE4EE;
  border-radius:4px;padding:0 3px;font-variant-numeric:tabular-nums;white-space:nowrap;flex:none}
.top5{margin:10px 26px 0;background:#fff;border:1px solid #E4E8EE;border-radius:10px;padding:10px 12px;
  box-shadow:0 1px 2px rgba(16,24,40,.04)}
.t5t{font-size:12px;font-weight:800;color:#1F2937;margin-bottom:7px}
.t5t span{font-size:11px;font-weight:500;color:#8494A8;margin-left:8px}
.t5l{display:flex;flex-wrap:wrap;gap:7px}
.t5i{display:inline-flex;align-items:baseline;gap:5px;background:#FFF7ED;border:1px solid #FFE0C5;
  border-radius:8px;padding:4px 9px;cursor:pointer;font-size:12px}
.t5i:hover{background:#FFF1E2}
.t5i b{color:#C2410C;font-size:11px}
.t5i .t5n{font-weight:800;color:#1F2937}
.t5i em{font-style:normal;font-weight:800;color:#C2410C;font-variant-numeric:tabular-nums}
.t5i i{font-style:normal;font-size:10px;color:#9AA6B6}
.head-row{display:flex;align-items:flex-start;justify-content:space-between;gap:16px}
.head-row h1{margin:0}
.dead-toggle{flex:none;border:1px solid #CBD5E1;background:#fff;color:#334155;border-radius:8px;
  padding:8px 12px;font-size:12px;font-weight:700;cursor:pointer;white-space:nowrap}
.dead-toggle:hover{background:#F1F5F9;border-color:#94A3B8}
.dead-toggle[aria-pressed="true"]{background:#DC2626;border-color:#DC2626;color:#fff}
.it.dead{display:none}
.dead-group{display:none}
body.show-dead .dead-group{display:block}
body.show-dead .it.dead{display:flex}
.sep{display:none}
body.show-dead .sep{display:block}
.col.dead-only{display:none}
body.show-dead .col.dead-only{display:block}
.it.dead .nm{color:#9AA6B6;font-weight:600}
.it.dead .rt{color:#B6BFCC}
.sep{height:6px;background:#92D050;margin:4px 0 0}
.sep+.grp .glabel{color:#4D7C0F;border-bottom-color:#DDEBC4}

footer{padding:4px 26px 40px;font-size:11px;color:#93A3B8;line-height:1.8}
.mask{position:fixed;inset:0;background:rgba(15,23,42,.42);backdrop-filter:blur(2px);
  display:none;align-items:center;justify-content:center;padding:20px;z-index:20}
.mask.on{display:flex}
.dlg{background:#fff;border-radius:14px;width:min(560px,94vw);max-height:86vh;overflow:auto;
  padding:22px 24px 20px;box-shadow:0 24px 60px rgba(15,23,42,.28);position:relative}
.dlg .x{position:absolute;right:12px;top:10px;border:0;background:transparent;font-size:22px;
  line-height:1;color:#9AA6B6;cursor:pointer;padding:4px 8px;border-radius:8px}
.dlg .x:hover{background:#F1F5F9;color:#334155}
.dlg h2{margin:0 28px 2px 0;font-size:20px}
.dlg h2 small{font-size:12px;color:#8494A8;font-weight:500;margin-left:8px;letter-spacing:.5px}
.tags{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0 14px}
.tag{font-size:11px;padding:2px 8px;border-radius:999px;background:#EEF4FF;color:#2563EB;font-weight:700}
.tag.g{background:#EAF7E2;color:#4D7C0F}
.tag.w{background:#F1F5F9;color:#64748B}
.kv{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px 18px;font-size:12.5px;
  border-top:1px solid #EFF2F6;padding-top:12px}
.kv div{display:flex;justify-content:space-between;gap:10px;padding:2px 0}
.kv span{color:#8494A8}
.kv b{font-variant-numeric:tabular-nums}
.sec{margin-top:14px;font-size:12px;color:#8494A8}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:7px}
.chip{font-size:12px;font-weight:700;padding:4px 10px;border-radius:8px;
  background:#FFF3E8;color:#C2410C;border:1px solid #FFE0C5}
.chip i{font-style:normal;font-size:10.5px;color:#9A3412;margin-left:4px;font-weight:600}
.chip.down{background:#EEF7EC;color:#3F6212;border-color:#DCEBCF}
.chip.down i{color:#4D7C0F}
.chip.none{background:#F8FAFC;color:#94A3B8;border-color:#E8EDF3;font-weight:600}
.chip.none2{background:#F4F7FB;color:#475569;border-color:#DFE7F1;font-weight:700}
.chip.none2 i{color:#8494A8}
@media(max-width:640px){
  header{padding:18px 14px 10px}.head-row{align-items:center;gap:8px}.head-row h1{font-size:20px}.dead-toggle{padding:7px 9px;font-size:11px}.board{padding:6px 12px 22px;gap:7px}
  .top5{margin:8px 12px 0}.dlg{padding:18px 16px 16px}.kv{grid-template-columns:1fr}
}
"""

JS = """
(function(){
  var raw = document.getElementById('payload').textContent;
  var data = JSON.parse(raw);
  var mask = document.getElementById('mask');
  var dlg = document.getElementById('dlg');
  var deadToggle = document.getElementById('dead-toggle');
  deadToggle.addEventListener('click', function(){
    var shown = document.body.classList.toggle('show-dead');
    deadToggle.setAttribute('aria-pressed', shown ? 'true' : 'false');
    deadToggle.textContent = shown ? '隐藏炸板股' : '展示炸板股';
  });
  function esc(s){ var d=document.createElement('div'); d.textContent=s; return d.innerHTML; }
  function money(v){
    if(!v) return '—';
    if(v >= 1e8) return (v/1e8).toFixed(2)+' 亿';
    if(v >= 1e4) return (v/1e4).toFixed(1)+' 万';
    return v.toFixed(0)+' 元';
  }
  function open(code){
    var d = data[code]; if(!d) return;
    var tags = '<span class="tag">'+ (d.closed ? (d.board===1?'首板':d.board+'板') : '未回封') +'</span>';
    if(!d.closed) tags += '<span class="tag w">今日冲击 '+ d.board +' 板</span>';
    if(d.industry) tags += '<span class="tag w">'+ esc(d.industry) +'</span>';
    var chips = '';
    if(d.concepts && d.concepts.length){
      chips = d.concepts.map(function(c){
        if(c[1] === null || c[1] === undefined){
          return '<span class="chip none2">'+ esc(c[0]) +'<i>'+ c[2] +' 家涨停</i></span>';
        }
        var up = c[1] >= 0;
        return '<span class="chip'+(up?'':' down')+'">'+ esc(c[0]) +
               '<i>'+(up?'+':'')+c[1].toFixed(2)+'%</i></span>';
      }).join('');
    } else {
      chips = '<span class="chip none">无概念数据（北交所或接口降级）</span>';
    }
    dlg.innerHTML =
      '<button class="x" aria-label="关闭">×</button>'+
      '<h2>'+ esc(d.name) +'<small>'+ esc(code) +'</small></h2>'+
      '<div class="tags">'+ tags +'</div>'+
      '<div class="kv">'+
        '<div><span>收盘状态</span><b>'+ (d.closed?'封至收盘':'未回封') +'</b></div>'+
        '<div><span>连板天数</span><b>'+ (d.closed? d.board : 0) +'</b></div>'+
        '<div><span>首次封板</span><b>'+ (d.first || '—') +'</b></div>'+
        '<div><span>地域</span><b>'+ (d.region || '—') +'</b></div>'+
        '<div><span>收盘封单额</span><b>'+ money(d.fund) +'</b></div>'+
        '<div><span>全天成交额</span><b>'+ money(d.amount) +'</b></div>'+
        '<div><span>封单比</span><b>'+ (d.ratio==null? '—' : d.ratio.toFixed(2)+'%') +'</b></div>'+
        '<div><span>行业</span><b>'+ (d.industry || '—') +'</b></div>'+
        '<div><span>暗示数</span><b>'+ (d.hints==null? '—' : d.hints) +'</b></div>'+
        '<div><span>命中列数</span><b>'+ ((d.hits||[]).length) +'</b></div>'+
      '</div>'+
      '<div class="sec">命中列（列名·该列股票只数；暗示数 = 各列只数之和）</div>'+
      '<div class="chips">'+ ((d.hits||[]).map(function(h){ return '<span class="chip none2">'+ esc(h[0]) +'<i>'+ h[1] +' 只</i></span>'; }).join('') || '<span class="chip none">无</span>') +'</div>'+
      '<div class="sec">今日领涨概念</div><div class="chips">'+ chips +'</div>';
    mask.classList.add('on');
    dlg.querySelector('.x').onclick = close;
  }
  function close(){ mask.classList.remove('on'); }
  mask.addEventListener('click', function(e){ if(e.target === mask) close(); });
  document.addEventListener('keydown', function(e){ if(e.key === 'Escape') close(); });
  document.querySelectorAll('.it,.t5i').forEach(function(el){
    el.addEventListener('click', function(){ open(el.dataset.k); });
    el.addEventListener('keydown', function(e){
      if(e.key === 'Enter' || e.key === ' '){ e.preventDefault(); open(el.dataset.k); }
    });
  });
})();
"""


def fmt_pct(ratio):
    return "—" if ratio is None else f"{ratio:.1f}%"


def build_column(ch, items, hint=None):
    """一列:按板位分组,组内按封单比降序;连板标题红底白字,未回封段用绿条隔开。"""
    hint = hint or {}
    sealed = [r for r in items if r["closed"]]
    dead = [r for r in items if not r["closed"]]
    groups = {}
    for r in sealed:
        groups.setdefault(r["board"], []).append(r)
    col_class = "col dead-only" if dead and not sealed else "col"
    parts = [f'<section class="{col_class}" id="col-{ch}">',
             f'<div class="letter">{ch}</div>',
             f'<div class="cnt">封板 {len(sealed)} · 炸板 {len(dead)}</div>']
    for board in sorted(groups, reverse=True):
        rows = sorted(groups[board], key=lambda r: (-(r["ratio"] or 0), r["name"]))
        label = "首板" if board == 1 else f"{board}板"
        cls = "grp sealed first" if board == 1 else "grp sealed"
        parts.append(f'<div class="{cls}"><div class="glabel">{label}<em>{len(rows)}</em></div>')
        for r in rows:
            parts.append(_item_html(r, hint.get(r["code"])))
        parts.append("</div>")
    if dead and sealed:
        parts.append('<div class="sep"></div>')
    if dead:
        parts.append(f'<div class="grp dead-group"><div class="glabel">未回封<em>{len(dead)}</em></div>')
        for r in sorted(dead, key=lambda r: (-r["board"], r["name"])):
            parts.append(_item_html(r, hint.get(r["code"])))
        parts.append("</div>")
    parts.append("</section>")
    return "".join(parts)


def _item_html(r, hint_val=None):
    region = html.escape(r["region"] or "")
    name = html.escape(r["name"])
    ratio = fmt_pct(r["ratio"])
    line2 = f'<span class="rg2">{region or "—"}</span><span class="rt">{ratio}</span>'
    cls = "it dead" if not r["closed"] else "it"
    hs = f'<span class="hs" title="暗示数：命中各列股票只数之和">{hint_val}</span>' if hint_val is not None else ""
    return (f'<div class="{cls}" data-k="{r["code"]}" tabindex="0" role="button">'
            f'<div class="l1"><span class="nm">{name}</span>{hs}</div>'
            f'<div class="l2">{line2}</div></div>')


def build_html(date_iso, rows, concepts, metric, ts, excluded=0):
    letter_buckets = {ch: [] for ch in LETTERS}
    pair_buckets = {}
    for r in rows:
        for ch in r["uniq"]:
            if ch in letter_buckets:
                letter_buckets[ch].append(r)
        for p in r.get("pairs") or ():
            pair_buckets.setdefault(p, []).append(r)
    letter_cols = [ch for ch in LETTERS if letter_buckets[ch]]
    # 组合列只保留覆盖 >=2 只的:只命中一只的组合(如 ym=野马电池)视为噪音,整列不显示
    pair_kept = {p: v for p, v in pair_buckets.items() if len(v) >= 2}
    pair_cols = sorted(pair_kept, key=lambda p: (-len(pair_kept[p]), p))
    n_cols = len(letter_cols) + len(pair_cols)
    sealed_n = sum(r["closed"] for r in rows)
    max_board = max((r["board"] for r in rows if r["closed"]), default=0)
    weekday = "一二三四五六日"[dt.date.fromisoformat(date_iso).weekday()]
    # 暗示数：该股命中的每一列（单字母列 + 保留的两字母组合列）按「该列股票只数」计，求和
    col_sizes = {}
    for ch in letter_cols:
        col_sizes[ch] = len(letter_buckets[ch])
    for p in pair_cols:
        col_sizes[p] = len(pair_buckets[p])
    hits = {}
    hint = {}
    for r in rows:
        hs = [c for c in r["uniq"] if c in col_sizes] + [p for p in (r.get("pairs") or ()) if p in col_sizes]
        hits[r["code"]] = [[c, col_sizes[c]] for c in hs]
        hint[r["code"]] = sum(col_sizes[c] for c in hs)
    ranked = sorted(rows, key=lambda r: (-hint[r["code"]], r["name"]))
    top5 = ranked[:5]
    if len(ranked) > 5:
        cut = hint[ranked[4]["code"]]
        top5 += [r for r in ranked[5:] if hint[r["code"]] == cut]
    top5_html = "".join(
        f'<span class="t5i" data-k="{r["code"]}" tabindex="0" role="button"><b>{i + 1}</b>'
        f'<span class="t5n">{html.escape(r["name"])}</span><em>{hint[r["code"]]}</em>'
        f'<i>{len(hits[r["code"]])} 列</i></span>'
        for i, r in enumerate(top5))

    concept_note = ("按当日涨幅取前二" if metric == "gain"
                    else "涨幅接口限流，本次按今日同概念涨停家数取前二")
    payload = {}
    for r in rows:
        payload[r["code"]] = {
            "name": r["name"], "region": r["region"], "board": r["board"],
            "closed": r["closed"], "first": r["first"], "fund": r["fund"],
            "amount": r["amount"], "ratio": r["ratio"], "industry": r["industry"],
            "concepts": concepts.get(r["code"], []),
            "hints": hint[r["code"]], "hits": hits[r["code"]],
        }
    columns = ("".join(build_column(ch, letter_buckets[ch], hint) for ch in letter_cols)
               + "".join(build_column(p, pair_buckets[p], hint) for p in pair_cols))
    payload_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>字母暗示 · {date_iso}</title>
<style>{CSS}</style>
</head>
<body>
<header>
  <div class="head-row"><h1>字母暗示<span>{date_iso}（周{weekday}）</span></h1>
     <button id="dead-toggle" class="dead-toggle" type="button" aria-pressed="false">展示炸板股</button></div>
  <div class="sub">
    封至收盘 <b>{sealed_n}</b> 只 · 炸板未回封 <b>{excluded}</b> 只（默认隐藏） · 最高 <b>{max_board}</b> 板
  </div>
  <div class="sub">前段为单字母列（a–z，空列已省略）；后段为「任意两字母组合」列（<b>不区分先后</b>，如 吉大正元 jdzy → dj/dy/dz/jy/jz/yz），按覆盖只数从多到少；空列省略，**只命中一只股票的组合也省略**。列内先按连板天数分组（高板在上），组内按<b>封单比</b>（收盘封单额 ÷ 全天成交额）从大到小；点击个股看今日领涨概念。炸板股默认隐藏，可用右上角按钮展示或收起。</div>
  <div class="legend"><span>默认显示封至收盘个股</span><span>炸板股按今日冲击板位分组</span><span>组合按字母序命名（sc 与 cs 合并为一列）</span><span>封单比单位 %</span><span>共 {n_cols} 列（字母 {len(letter_cols)} · 组合 {len(pair_cols)}）</span></div>
  <div class="sub">个股名旁数字为<b>暗示数</b>：该股命中的每一列（单字母列 + 组合列）按「该列股票只数」计，求和；列只数 = 该列封板 + 炸板股票数（含该股自身）。暗示数越大，表示其名字字母把越多的股票串在同一组暗示里。</div>
</header>
<div class="top5"><div class="t5t">暗示数 TOP5（并列照列）<span>按各列股票只数之和排序，不是命中列数</span></div>
<div class="t5l">{top5_html}</div></div>
<main class="board">{columns}</main>
<footer>
  数据：东财涨停池封至收盘 {sealed_n} 只 + 炸板池未回封 {excluded} 只（默认隐藏）、F10 所属概念板块（{concept_note}）、datacenter 省份。<br>
  封单比 = 收盘封单额 ÷ 全天成交额 × 100，缺数据记 —。暗示数 = 该股命中的各列（单字母列 + 保留的两字母组合列）股票只数之和（列只数含封板 + 炸板，含该股自身），不是命中列数。生成时间 {ts}。
</footer>
<div class="mask" id="mask"><div class="dlg" id="dlg" role="dialog" aria-modal="true"></div></div>
<script id="payload" type="application/json">{payload_json}</script>
<script>{JS}</script>
</body>
</html>
"""


def sha16(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=dt.date.today().strftime("%Y%m%d"))
    ap.add_argument("--out", default=None, help="主输出目录；默认 Windows 为 桌面/临时文件，其它系统为 每日复盘/<年>/<N>月/<日>/")
    ap.add_argument("--no-fetch", action="store_true")
    args = ap.parse_args()

    d = resolve_trading_date(args.date, args.no_fetch)
    iso = f"{d[:4]}-{d[4:6]}-{d[6:]}"
    stocks, scope, excluded = load_stocks(d, args.no_fetch)
    regions = load_regions(d, stocks, args.no_fetch)
    concepts, metric = load_concepts(d, stocks, args.no_fetch)

    rows = []
    for s in stocks:
        cleaned = clean_name(s["name"])
        letters = to_letters(cleaned)
        uniq = uniq_letters(letters)
        rows.append({
            "code": s["code"], "name": display_name(s["name"]),
            "letters": letters, "uniq": uniq, "pairs": pairs_of(uniq),
            "region": regions.get(s["code"], ""), "board": s["board"],
            "closed": bool(s["closed"]), "fund": s["fund"], "amount": s["amount"],
            "ratio": s["ratio"], "industry": s["industry"], "first": s["first"],
            "cur_board": s["board"] if s["closed"] else 0,
        })
    rows.sort(key=lambda r: (-r["cur_board"], -(r["ratio"] or 0), r["name"]))

    empty = [r["name"] for r in rows if not r["uniq"]]
    total = sum(len(r["uniq"]) for r in rows)
    pair_total = sum(len(r["pairs"]) for r in rows)
    n_letter_cols = len({ch for r in rows for ch in r["uniq"]})
    pair_hits = {p for r in rows for p in r["pairs"]}
    n_pair_cols = len([p for p in pair_hits if sum(1 for r in rows if p in r["pairs"]) >= 2])
    ts = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    page = build_html(iso, rows, concepts, metric, ts, excluded)

    out_dir = (Path(args.out).expanduser() if args.out else review_dir(iso)).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"字母暗示_{iso}.html"
    local = BASE / name
    local.write_text(page, "utf-8")
    dest = out_dir / name
    shutil.copy2(local, dest)

    print(scope)
    print(f"字母为空 {len(empty)} 只 {empty[:5]}")
    print(f"「股票-字母」格 {total} 个,平均 {total / len(rows):.2f} 个/只;字母列 {n_letter_cols}")
    print(f"「股票-组合」格 {pair_total} 个(去重后列 {n_pair_cols} 个,单只组合已省略)")
    print(f"总列数 {n_letter_cols + n_pair_cols}(空列与单只组合已省略)")
    # 暗示数 TOP5（列只数之和，含封板+炸板）
    col_sizes = {ch: sum(1 for r in rows if ch in r["uniq"])
                 for ch in {ch for r in rows for ch in r["uniq"]}}
    pair_sizes = {}
    for p in {p for r in rows for p in r["pairs"]}:
        n = sum(1 for r in rows if p in r["pairs"])
        if n >= 2:
            pair_sizes[p] = n
    hint_of = {r["code"]: sum(col_sizes[c] for c in r["uniq"] if c in col_sizes)
               + sum(pair_sizes[p] for p in r["pairs"] if p in pair_sizes) for r in rows}
    ranked = sorted(rows, key=lambda r: (-hint_of[r["code"]], r["name"]))
    top5 = ranked[:5]
    if len(ranked) > 5:
        cut = hint_of[ranked[4]["code"]]
        top5 += [r for r in ranked[5:] if hint_of[r["code"]] == cut]
    print("暗示数 TOP5（并列照列）：" + "、".join(f"{r['name']}({r['code']}) {hint_of[r['code']]}" for r in top5))
    print(f"概念命中 {sum(1 for r in rows if concepts.get(r['code']))}/{len(rows)} 只")
    print(f"输出 {local}  {sha16(local)}")
    print(f"主输出 {dest}  {sha16(dest)}")
    assert sha16(local) == sha16(dest), "双端 hash 不一致"
    print("hash 一致 ✓")


if __name__ == "__main__":
    main()
