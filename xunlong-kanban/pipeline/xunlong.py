#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""寻龙看板：主板非 ST、首板后横盘、首板前低波、单板守中位筛选 + 单文件 HTML。

默认窗口为目标日前最近 5 个完整交易周（约 23 个交易日，覆盖板后 6-23 日）。
候选来自开盘啦历史涨停池（仅主板 60/00、非 ST），日线来自新浪不复权接口。
板后横盘：≥5 日、箱体 ≤17%、收盘箱 ≤11%、均振 ≤4.5%、末端 ±10%。
启动：同一候选池与首板前条件，但今日涨停；板后无需至少 5 日（仍 ≤23 日）。
卡片与全量表按距中位价（现价 ÷ 中位价 − 1）升序。
输出：~/Documents/A/大A/每日复盘/<年>/<月>月/<日>/寻龙看板_<date>.html
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path

import requests

VERSION = "0.14.0"
HOME = Path.home()
DEFAULT_POOL = HOME / ".dsh/skills/lianban-duizhao/pipeline/kaipan_history.json"
DEFAULT_ROOT = HOME / "Documents/A/大A/每日复盘"
IS_WINDOWS = sys.platform.startswith("win")
# Windows 平铺到桌面/临时文件；macOS/Linux 走复盘归档目录；DESKTOP_DIR 可覆盖 Windows 目录
DEFAULT_DESKTOP = Path(
    os.environ.get("DESKTOP_DIR", str(HOME / "Desktop/临时文件"))
)
SINA_URL = (
    "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
    "CN_MarketData.getKLineData"
)
# 东方财富 F10 主要指标：最新定期报告的归母/扣非/营收/EPS 及同比
EM_F10_URL = "https://datacenter.eastmoney.com/securities/api/data/v1/get"
EM_CONCEPT_URL = "https://emweb.securities.eastmoney.com/PC_HSF10/CoreConception/PageAjax"
THS_CONCEPT_URL = "http://basic.10jqka.com.cn/{code}/concept.html"
DZH_CONCEPT_URL = (
    "http://mnews.gw.com.cn/wap/data/ipad/stock/{ex}/{last2}/{code}/f10/gntc.json"
)
CONCEPT_META = re.compile(r"昨日|涨停|连板|多板|破净|百元")
CONCEPT_ALIAS = {
    "华为鸿蒙": "鸿蒙", "DRG": "DRG/DIP", "阿里": "阿里巴巴",
    "操作系统": "国产操作系统", "央企改革": "央国企改革",
    "央企国企改革": "央国企改革", "AI应用(智能体)": "AI智能体",
}
SESSION = requests.Session()
SESSION.headers.update(
    {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36",
        "Referer": "https://finance.sina.com.cn/",
    }
)


def esc(value) -> str:
    return html.escape(str(value), quote=True)


def weekday_cn(d: date) -> str:
    return ["周一", "周二", "周三", "周四", "周五", "周六", "周日"][d.weekday()]


def limit_pct(code: str, name: str) -> float:
    st = "ST" in name.upper()
    if code.startswith(("300", "301", "688", "689")):
        return 20.0
    if code.startswith(("4", "8", "92")):
        return 30.0
    return 5.0 if st else 10.0


def sina_symbol(code: str) -> str:
    if code.startswith(("4", "8", "92")):
        return "bj" + code
    if code.startswith(("6", "9")):
        return "sh" + code
    return "sz" + code


def window_range(target: date, weeks: int = 2):
    """最近 N 个完整交易周的周一~周五。"""
    monday = target - timedelta(days=target.weekday())
    end = monday - timedelta(days=3)          # 上周五
    start = monday - timedelta(days=7 * weeks)  # 上上周一
    return start, end


def load_pool(path: Path):
    if not path.is_file():
        raise SystemExit("涨停池不存在：{}".format(path))
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not data:
        raise SystemExit("涨停池格式异常：{}".format(path))
    return data


def keep_stock(code: str, name: str, main_only: bool, exclude_st: bool) -> bool:
    if exclude_st and "ST" in name.upper():
        return False
    if main_only and not code.startswith(("60", "00")):
        return False
    return True


def prefilter(pool, codes_by_date, dates, start, end, target,
              main_only=True, exclude_st=True):
    win = [d for d in dates if start.isoformat() <= d <= end.isoformat()]
    if len(win) < 5:
        raise SystemExit(
            "窗口内涨停池交易日不足（{}~{}，仅 {} 天），请先更新 kaipan_history.json".format(
                start, end, len(win)
            )
        )
    per = {}
    for d in win:
        for s in pool[d].get("stocks", []):
            if not keep_stock(s["code"], s.get("name", ""), main_only, exclude_st):
                continue
            rec = per.setdefault(
                s["code"],
                {"name": s.get("name", ""), "reason": s.get("reason", ""), "boards": []},
            )
            if d not in rec["boards"]:
                rec["boards"].append(d)

    n_single = 0
    out = []
    for code, rec in per.items():
        if len(rec["boards"]) != 1:
            continue
        n_single += 1
        bd = rec["boards"][0]
        after = [d for d in dates if bd < d <= target.isoformat()]
        if any(code in codes_by_date[d] for d in after):
            continue
        i = dates.index(bd)
        prior = dates[max(0, i - 40):i]
        if any(code in codes_by_date[d] for d in prior):
            continue
        out.append(
            {"code": code, "name": rec["name"], "reason": rec["reason"], "bd": bd}
        )

    day_counts = Counter()
    for rec in per.values():
        for d in rec["boards"]:
            day_counts[d] += 1
    return out, win, n_single, len(per), day_counts


def launch_candidates(pool, codes_by_date, dates, start, end, target,
                      main_only=True, exclude_st=True):
    """启动候选：今日涨停，且窗口内只有一次首板、首板前 40 日无板、中间未再封板。"""
    today = target.isoformat()
    if today not in pool:
        return []
    win = [d for d in dates if start.isoformat() <= d <= end.isoformat()]
    out = []
    seen = set()
    for s in pool[today].get("stocks", []):
        code = s["code"]
        if code in seen or not keep_stock(code, s.get("name", ""), main_only, exclude_st):
            continue
        seen.add(code)
        boards = [d for d in win if code in codes_by_date.get(d, set())]
        if len(boards) != 1:
            continue
        bd = boards[0]
        between = [d for d in dates if bd < d < today]
        if any(code in codes_by_date[d] for d in between):
            continue
        i = dates.index(bd)
        prior = dates[max(0, i - 40):i]
        if any(code in codes_by_date[d] for d in prior):
            continue
        out.append(
            {"code": code, "name": s.get("name", ""),
             "reason": s.get("reason", ""), "bd": bd}
        )
    return out


def fetch_k(code: str):
    params = {"symbol": sina_symbol(code), "scale": 240, "ma": "no", "datalen": 300}
    for attempt in range(3):
        try:
            resp = SESSION.get(SINA_URL, params=params, timeout=15)
            text = (resp.text or "").strip()
            if text.startswith("["):
                arr = json.loads(text)
                if isinstance(arr, list) and len(arr) >= 20:
                    bars = []
                    for a in arr:
                        try:
                            bars.append(
                                {
                                    "d": a["day"],
                                    "o": float(a["open"]),
                                    "c": float(a["close"]),
                                    "h": float(a["high"]),
                                    "l": float(a["low"]),
                                    "v": float(a["volume"]),
                                }
                            )
                        except (KeyError, TypeError, ValueError):
                            continue
                    if len(bars) >= 20:
                        bars.sort(key=lambda x: x["d"])
                        return bars
        except Exception:
            pass
        time.sleep(0.5 + attempt * 0.5)
    return None


def is_board(x, prev, lp: float) -> bool:
    return (x["c"] / prev["c"] - 1) * 100 >= lp - 0.25 and abs(x["c"] - x["h"]) < 0.006


def em_secucode(code: str) -> str:
    if code.startswith(("6", "9")):
        return code + ".SH"
    if code.startswith(("4", "8", "92")):
        return code + ".BJ"
    return code + ".SZ"


def normalize_concept(name: str) -> str:
    s = str(name or "").strip().replace("（", "(").replace("）", ")")
    if s.endswith("概念") and len(s) > 2:
        s = s[:-2]
    return CONCEPT_ALIAS.get(s, s)


def fetch_em_concepts(code: str):
    """东财 F10 所属概念板块（IS_PRECISE=1，过滤元板块）。"""
    em_code = ("SH" if code[0] in "69" else "SZ") + code
    try:
        r = SESSION.get(
            EM_CONCEPT_URL,
            params={"code": em_code},
            timeout=15,
            headers={"Referer": "https://emweb.securities.eastmoney.com/"},
        )
        j = r.json()
    except Exception:
        return []
    out = []
    for b in j.get("ssbk") or []:
        if str(b.get("IS_PRECISE")) != "1":
            continue
        nm = str(b.get("BOARD_NAME") or "").strip()
        if nm and not CONCEPT_META.search(nm):
            out.append(nm)
    return out


def fetch_ths_concepts(code: str):
    """同花顺 F10 概念题材（概念页 gnName 列表）。"""
    try:
        r = SESSION.get(
            THS_CONCEPT_URL.format(code=code),
            headers={"Referer": "http://basic.10jqka.com.cn/"},
            timeout=15,
        )
        if r.status_code != 200:
            return []
        r.encoding = "gbk"
        return re.findall(r'class="gnName"[^>]*>\s*([^<]+?)\s*<', r.text)
    except Exception:
        return []


def fetch_dzh_concepts(code: str):
    """大智慧概念板块（bkcode 993xxx/994xxx 为概念板块）。"""
    ex = "SH" if code[0] in "69" else "SZ"
    url = DZH_CONCEPT_URL.format(ex=ex, last2=code[-2:], code=code)
    try:
        r = SESSION.get(
            url,
            headers={"Referer": "http://mnews.dzh.com.cn/"},
            timeout=15,
        )
        if r.status_code != 200:
            return []
        bl = (r.json().get("data") or {}).get("bklist") or []
        return [
            b.get("bkname") for b in bl
            if str(b.get("bkcode", "")).startswith(("993", "994")) and b.get("bkname")
        ]
    except Exception:
        return []


def fetch_concepts(code: str):
    """东财 F10 + 同花顺概念题材 + 大智慧概念板块，合并归一化去重后的全部概念。"""
    names = fetch_em_concepts(code) + fetch_ths_concepts(code) + fetch_dzh_concepts(code)
    out, seen, seen_base = [], set(), set()
    for nm in names:
        norm = normalize_concept(nm)
        if not norm or CONCEPT_META.search(norm):
            continue
        base = re.sub(r"\(.*?\)$", "", norm)
        if norm in seen or norm in seen_base or (base != norm and base in seen):
            continue
        seen.add(norm)
        seen_base.add(base)
        out.append(norm)
    return out


def _yoy(cur, prev):
    if cur is None or prev in (None, 0):
        return None
    return (cur / prev - 1) * 100


def _parse_finance(rows):
    """rows 按报告期倒序；取最新一期，同比字段缺失时用上年同期手动算。"""
    latest = rows[0]
    rd = (latest.get("REPORT_DATE") or "")[:10]
    period = latest.get("REPORT_DATE_NAME") or rd
    prev = None
    if rd:
        try:
            prev_key = "{:04d}-{}".format(int(rd[:4]) - 1, rd[5:])
        except ValueError:
            prev_key = ""
        for row in rows[1:]:
            if (row.get("REPORT_DATE") or "")[:10] == prev_key:
                prev = row
                break

    def pick(cur_key, yoy_key):
        cur = latest.get(cur_key)
        yoy = latest.get(yoy_key)
        if yoy is None and prev is not None:
            yoy = _yoy(cur, prev.get(cur_key))
        return cur, yoy

    rev, rev_yoy = pick("TOTALOPERATEREVE", "TOTALOPERATEREVETZ")
    np_, np_yoy = pick("PARENTNETPROFIT", "PARENTNETPROFITTZ")
    npk, npk_yoy = pick("KCFJCXSYJLR", "KCFJCXSYJLRTZ")
    eps, eps_yoy = pick("EPSJB", "EPSJBTZ")
    return {
        "period": period,
        "rev": rev, "rev_yoy": rev_yoy,
        "np": np_, "np_yoy": np_yoy,
        "npk": npk, "npk_yoy": npk_yoy,
        "eps": eps, "eps_yoy": eps_yoy,
    }


def fetch_finance(code: str):
    """东财 F10 主要指标：最新一期归母/扣非/营收/EPS + 同比，失败返回 None。"""
    params = {
        "reportName": "RPT_F10_FINANCE_MAINFINADATA",
        "columns": (
            "SECUCODE,REPORT_DATE,REPORT_DATE_NAME,"
            "PARENTNETPROFIT,PARENTNETPROFITTZ,"
            "KCFJCXSYJLR,KCFJCXSYJLRTZ,"
            "TOTALOPERATEREVE,TOTALOPERATEREVETZ,EPSJB,EPSJBTZ"
        ),
        "filter": '(SECUCODE="{}")'.format(em_secucode(code)),
        "pageNumber": 1,
        "pageSize": 8,
        "sortTypes": -1,
        "sortColumns": "REPORT_DATE",
        "source": "HSF10",
        "client": "PC",
    }
    for attempt in range(2):
        try:
            resp = SESSION.get(
                EM_F10_URL,
                params=params,
                timeout=12,
                headers={"Referer": "https://data.eastmoney.com/"},
            )
            rows = ((resp.json() or {}).get("result") or {}).get("data") or []
            if rows:
                return _parse_finance(rows)
        except Exception:
            pass
        time.sleep(0.4 + attempt * 0.4)
    return None


def analyze(cand, bars, target: str, launch: bool = False):
    # 回补历史日期时，接口可能已包含目标日之后的 K 线；统一截断到目标日
    bars = [b for b in bars if b["d"] <= target]
    ds = [b["d"] for b in bars]
    if cand["bd"] not in ds or target not in ds:
        return None
    i = ds.index(cand["bd"])
    if i < 1:
        return None
    y, prev = bars[i], bars[i - 1]
    lp = limit_pct(cand["code"], cand["name"])
    yp = (y["c"] / prev["c"] - 1) * 100
    if not (yp >= lp - 0.25 and abs(y["c"] - y["h"]) < 0.006):
        return None

    w = bars[max(0, i - 40):i]
    if len(w) < 35:
        return None
    if any(is_board(w[j], w[j - 1], lp) for j in range(1, len(w))):
        return None

    if len(bars) < 120:
        return None
    post = bars[i + 1:]
    if not post or post[-1]["d"] != target:
        return None
    if launch:
        # 启动：今日必须涨停；首板后至昨日不得再封板
        if not is_board(post[-1], bars[-2], lp):
            return None
        consol = post[:-1]
        if any(is_board(x, bars[i + 1 + j], lp) for j, x in enumerate(consol)):
            return None
    else:
        if any(is_board(x, bars[i + j], lp) for j, x in enumerate(post)):
            return None
        consol = post

    midr = (y["o"] + y["c"]) / 2
    midb = (y["o"] + y["c"]) / 2
    midg = (prev["c"] + y["c"]) / 2
    cmin = min((x["c"] for x in consol), default=post[-1]["c"])
    lmin = min((x["o"] for x in consol), default=post[-1]["o"])
    hold_c = cmin >= midr - 1e-6
    hold_l = lmin >= midr - 1e-6
    if not hold_c:
        return None

    low = min(w, key=lambda x: x["l"])
    lowpos = len(w) - 1 - w.index(low)
    w20 = bars[max(0, i - 20):i]
    if len(w20) < 10:
        return None
    hi20 = max(x["h"] for x in w20)
    lo20 = min(x["l"] for x in w20)
    box20 = (hi20 / lo20 - 1) * 100

    def win_metrics(n):
        w = bars[max(0, i - n):i]
        if len(w) < n - 5:
            return None
        hi = max(x["h"] for x in w)
        lo = min(x["l"] for x in w)
        amps = []
        for j, x in enumerate(w):
            k = i - len(w) + j - 1
            if k < 0:
                continue
            prev_c = bars[k]["c"]
            if prev_c:
                amps.append((x["h"] - x["l"]) / prev_c * 100)
        return (hi / lo - 1) * 100, sum(amps) / len(amps)

    m40 = win_metrics(40)
    m60 = win_metrics(60)
    box40, amp40 = m40 if m40 else (None, None)
    box60, amp60 = m60 if m60 else (None, None)
    quiet = bool(
        m40
        and m60
        and box60 <= 50
        and box40 <= 35
        and amp40 <= 4.0
    )
    now = post[-1]
    if consol:
        pv = (sum(x["v"] for x in consol) / len(consol)) / y["v"] if y["v"] else 0
        maxc = max(x["c"] for x in consol)
    else:
        pv = 1.0
        maxc = now["c"]
    tchg = (now["c"] / bars[-2]["c"] - 1) * 100 if len(bars) >= 2 else 0.0

    if consol:
        post_hi = max(x["h"] for x in consol)
        post_lo = min(x["l"] for x in consol)
        post_box = (post_hi / post_lo - 1) * 100
        post_cbox = (maxc / cmin - 1) * 100
        post_amps = []
        for j, x in enumerate(consol):
            prev_c = bars[i + j]["c"]
            if prev_c:
                post_amps.append((x["h"] - x["l"]) / prev_c * 100)
        post_amp = sum(post_amps) / len(post_amps) if post_amps else 0.0
        post_end = (consol[-1]["c"] / y["c"] - 1) * 100
    else:
        post_box = post_cbox = post_amp = post_end = 0.0
    if launch:
        # 启动只取消“板后至少 5 天”的下限，横盘箱体/均振/末端与 23 天上限不变
        post_sideways = (
            len(post) <= 23
            and post_box <= 17
            and post_cbox <= 11
            and post_amp <= 4.5
            and abs(post_end) <= 10
        )
    else:
        post_sideways = (
            5 <= len(post) <= 23
            and post_box <= 17
            and post_cbox <= 11
            and post_amp <= 4.5
            and abs(post_end) <= 10
        )

    w250 = bars[-250:]
    hi250 = max(x["h"] for x in w250)
    lo250 = min(x["l"] for x in w250)
    pct250 = ((now["c"] - lo250) / (hi250 - lo250) * 100) if hi250 > lo250 else 0.0
    dd250 = (now["c"] / hi250 - 1) * 100

    return {
        "code": cand["code"],
        "name": cand["name"],
        "reason": cand["reason"],
        "bd": cand["bd"],
        "yp": yp,
        "lp": lp,
        "bo": y["o"],
        "bc": y["c"],
        "bh": y["h"],
        "bl": y["l"],
        "midr": midr,
        "midb": midb,
        "midg": midg,
        "cmin": cmin,
        "lmin": lmin,
        "hold_c": hold_c,
        "hold_l": hold_l,
        "hold_cb": cmin >= midb - 1e-6,
        "hold_cg": cmin >= midg - 1e-6,
        "now": now["c"],
        "tchg": tchg,
        "bear": now["c"] < now["o"],
        "tp": (now["c"] / y["c"] - 1) * 100,
        "dmid": (now["c"] / midr - 1) * 100,
        "dl": (now["o"] / midr - 1) * 100,
        "low": low["l"],
        "lowd": low["d"],
        "lowpos": lowpos,
        "dlow": (y["c"] / low["l"] - 1) * 100,
        "box20": box20,
        "box40": box40,
        "box60": box60,
        "amp40": amp40,
        "amp60": amp60,
        "quiet": quiet,
        "pv": pv,
        "mdd": ((consol[-1]["c"] if launch and consol else now["c"]) / maxc - 1) * 100,
        "days": len(post),
        "side_days": len(consol),
        "launch": launch,
        "post_box": post_box,
        "post_cbox": post_cbox,
        "post_amp": post_amp,
        "post_end": post_end,
        "post_sideways": post_sideways,
        "high250": hi250,
        "low250": lo250,
        "pct250": pct250,
        "dd250": dd250,
        "bars": bars,
    }


def is_quality(r, include_st: bool = False, require_quiet: bool = True) -> bool:
    if r.get("launch"):
        return False
    if not r["hold_c"] or r["lowpos"] > 14:
        return False
    if not include_st and "ST" in r["name"].upper():
        return False
    return (
        r["dlow"] <= 35
        and r["dmid"] <= 12
        and r["box20"] <= 40
        and r["pv"] <= 0.8
        and (not require_quiet or r["quiet"])
    )


def category(r) -> str:
    if r.get("launch"):
        return "start"
    if r["dmid"] < 1.0 or not r["hold_l"]:
        return "edge"
    if r["dmid"] <= 8.0:
        return "core"
    return "strong"


CAT_LABEL = {"core": "核心", "strong": "强势", "edge": "贴线", "start": "启动"}


def fmt_num(value, digits=2) -> str:
    return ("{:.%df}" % digits).format(value)


def fmt_pct(value, digits=1) -> str:
    return ("{:+.%df}%%" % digits).format(value)


def fmt_opt(value, digits=1, suffix="") -> str:
    if value is None:
        return "—"
    return ("{:.%df}%s" % (digits, suffix)).format(value)


def updown(value) -> str:
    return "up" if value >= 0 else "down"


def fmt_yi(value) -> str:
    """金额转亿/万，保留符号。"""
    if value is None:
        return "—"
    if abs(value) >= 1e8:
        return "{:.2f}亿".format(value / 1e8)
    if abs(value) >= 1e4:
        return "{:.2f}万".format(value / 1e4)
    return "{:.0f}".format(value)


def fin_html(fin) -> str:
    """弹窗「最新季度总结」：归母/扣非/营收/EPS，四指标均带同比。"""
    if not fin:
        return (
            '<div class="fin"><h3>最新季度总结</h3>'
            '<p class="fin-none">业绩数据暂未获取到（接口失败或尚未披露定期报告）</p></div>'
        )

    def item(label, value, yoy, money=True):
        if money:
            v = fmt_yi(value)
        else:
            v = "—" if value is None else "{:.2f}元".format(value)
        if yoy is None:
            e = '<em class="na">同比 —</em>'
        else:
            e = '<em class="{}">同比 {:+.1f}%</em>'.format(updown(yoy), yoy)
        return '<div class="fin-item"><span>{}</span><b>{}</b>{}</div>'.format(label, v, e)

    return (
        '<div class="fin"><h3>最新季度总结'
        '<span>{period} · 同比上年同期</span></h3>'
        '<div class="fin-grid">{a}{b}{c}{d}</div></div>'
    ).format(
        period=esc(fin["period"]),
        a=item("归母净利润", fin["np"], fin["np_yoy"]),
        b=item("扣非净利润", fin["npk"], fin["npk_yoy"]),
        c=item("营业总收入", fin["rev"], fin["rev_yoy"]),
        d=item("每股收益", fin["eps"], fin["eps_yoy"], money=False),
    )


def concepts_html(concepts) -> str:
    """弹窗「全部概念」：东财 F10 + 同花顺概念题材 + 大智慧概念板块合并去重。"""
    if not concepts:
        return (
            '<div class="concepts"><h3>全部概念</h3>'
            '<p class="concepts-none">暂未获取到概念数据</p></div>'
        )
    chips = "".join(
        '<span class="cchip">{}</span>'.format(esc(c)) for c in concepts
    )
    return (
        '<div class="concepts"><h3>全部概念'
        '<span>{} 个 · 东财 F10 + 同花顺 + 大智慧</span></h3>'
        '<div class="cchips">{}</div></div>'
    ).format(len(concepts), chips)


def spark_svg(bars, mid: float, bd: str) -> str:
    b = bars[-22:]
    w, h = 180.0, 50.0
    if len(b) < 2:
        return ""
    lo = min([x["l"] for x in b] + [mid])
    hi = max([x["h"] for x in b] + [mid])
    rng = hi - lo or 0.01
    pad = 5.0
    n = len(b)
    step = (w - 2 * pad) / (n - 1)

    def x_at(i):
        return pad + step * i

    def y_at(v):
        return pad + (hi - v) * (h - 2 * pad) / rng

    pts = " ".join(
        "{:.1f},{:.1f}".format(x_at(i), y_at(x["c"])) for i, x in enumerate(b)
    )
    area = "M {:.1f},{:.1f} ".format(x_at(0), h - pad) + " ".join(
        "L {:.1f},{:.1f}".format(x_at(i), y_at(x["c"])) for i, x in enumerate(b)
    ) + " L {:.1f},{:.1f} Z".format(x_at(n - 1), h - pad)
    mid_y = y_at(mid)
    dot = ""
    for i, x in enumerate(b):
        if x["d"] == bd:
            dot = (
                '<circle cx="{:.1f}" cy="{:.1f}" r="2.6" fill="#B45309" '
                'stroke="#fff" stroke-width="1.2"/>'
            ).format(x_at(i), y_at(x["c"]))
    return (
        '<svg class="spark" viewBox="0 0 {w} {h}" role="img" aria-label="近{n}日走势">'
        '<path d="{area}" fill="rgba(194,65,12,.08)"/>'
        '<line x1="{pad}" y1="{my:.1f}" x2="{xe:.1f}" y2="{my:.1f}" '
        'stroke="#94A3B8" stroke-width="1" stroke-dasharray="3 3"/>'
        '<polyline points="{pts}" fill="none" stroke="#C2410C" stroke-width="1.6" '
        'stroke-linejoin="round" stroke-linecap="round"/>{dot}</svg>'
    ).format(
        w=w, h=h, n=n, area=area, pad=pad, my=mid_y, xe=w - pad, pts=pts, dot=dot
    )


def candle_svg(bars, mid: float, bd: str, lowd: str, lowprice: float) -> str:
    b = bars[-30:]
    if len(b) < 2:
        return ""
    dates = [x["d"] for x in b]
    lows = [x["l"] for x in b] + [mid]
    highs = [x["h"] for x in b] + [mid]
    if lowd in dates:
        lows.append(lowprice)
    lo, hi = min(lows), max(highs)
    rng = hi - lo or 0.01
    width, height = 680.0, 250.0
    pl, pr, pt, pb = 48.0, 12.0, 20.0, 26.0
    iw, ih = width - pl - pr, height - pt - pb
    n = len(b)
    step = iw / n

    def x_at(i):
        return pl + step * i + step / 2

    def y_at(v):
        return pt + (hi - v) * ih / rng

    grid = ""
    for k in range(5):
        v = lo + rng * k / 4
        y = y_at(v)
        grid += (
            '<line x1="{:.1f}" y1="{:.1f}" x2="{:.1f}" y2="{:.1f}" '
            'stroke="#EEF2F7" stroke-width="1"/>'
        ).format(pl, y, width - pr, y)
        grid += (
            '<text x="{:.1f}" y="{:.1f}" text-anchor="end" font-size="9" '
            'fill="#94A3B8">{:.2f}</text>'
        ).format(pl - 6, y + 3, v)

    body_w = max(2.2, step * 0.55)
    candles = ""
    for i, x in enumerate(b):
        color = "#D93F3F" if x["c"] >= x["o"] else "#2E8B57"
        xc = x_at(i)
        candles += (
            '<line x1="{:.1f}" y1="{:.1f}" x2="{:.1f}" y2="{:.1f}" '
            'stroke="{}" stroke-width="1"/>'
        ).format(xc, y_at(x["h"]), xc, y_at(x["l"]), color)
        y1 = y_at(max(x["o"], x["c"]))
        y2 = y_at(min(x["o"], x["c"]))
        candles += (
            '<rect x="{:.1f}" y="{:.1f}" width="{:.1f}" height="{:.1f}" fill="{}"/>'
        ).format(xc - body_w / 2, y1, body_w, max(1.0, y2 - y1), color)

    my = y_at(mid)
    mid_line = (
        '<line x1="{:.1f}" y1="{:.1f}" x2="{:.1f}" y2="{:.1f}" '
        'stroke="#64748B" stroke-width="1" stroke-dasharray="4 4"/>'
    ).format(pl, my, width - pr, my)
    label_txt = "中位 {:.2f}".format(mid)
    label_w = 10 + len(label_txt) * 6.8
    label_y = max(pt + 12, min(my - 4, height - pb - 2))
    mid_label = (
        '<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="13" rx="3" '
        'fill="#fff" opacity=".88"/>'
        '<text x="{tx:.1f}" y="{ty:.1f}" font-size="9.5" fill="#64748B">{txt}</text>'
    ).format(
        x=pl + 4,
        y=label_y - 10,
        w=label_w,
        tx=pl + 8,
        ty=label_y,
        txt=label_txt,
    )

    board_band = ""
    if bd in dates:
        bi = dates.index(bd)
        bx = pl + step * bi
        board_band = (
            '<rect x="{:.1f}" y="{:.1f}" width="{:.1f}" height="{:.1f}" '
            'fill="rgba(180,83,9,.07)"/>'
        ).format(bx, pt, step, ih)
        board_band += (
            '<text x="{:.1f}" y="{:.1f}" text-anchor="middle" font-size="9.5" '
            'fill="#B45309">涨停</text>'
        ).format(bx + step / 2, pt - 7)

    low_mark = ""
    if lowd in dates:
        li = dates.index(lowd)
        lx, ly = x_at(li), y_at(lowprice)
        low_mark = (
            '<circle cx="{:.1f}" cy="{:.1f}" r="3" fill="#2E8B57" '
            'stroke="#fff" stroke-width="1.2"/>'
        ).format(lx, ly)
        low_mark += (
            '<text x="{:.1f}" y="{:.1f}" text-anchor="middle" font-size="9" '
            'fill="#2E8B57">40日低 {:.2f}</text>'
        ).format(lx, ly + 13, lowprice)

    xlabels = (
        '<text x="{:.1f}" y="{:.1f}" font-size="9" fill="#94A3B8">{}</text>'
        '<text x="{:.1f}" y="{:.1f}" text-anchor="end" font-size="9" '
        'fill="#94A3B8">{}</text>'
    ).format(pl, height - 7, b[0]["d"][5:], width - pr, height - 7, b[-1]["d"][5:])
    legend = (
        '<text x="{:.1f}" y="12" font-size="9.5" fill="#94A3B8">'
        "红涨 绿跌 · 虚线=中位价 · 阴影=涨停日</text>"
    ).format(pl)

    return (
        '<svg viewBox="0 0 680 250" role="img" aria-label="近{0}日K线">'
        "{1}{2}{3}{4}{5}{6}{7}{8}</svg>"
    ).format(n, grid, board_band, candles, mid_line, mid_label, low_mark, xlabels, legend)


def card_html(r) -> str:
    cat = r["cat"]
    label = CAT_LABEL[cat]
    q = bool(r.get("quality"))
    qcls = "launch" if r.get("launch") else ("quality" if q else "watch")
    star = '<i class="qstar" title="低波+质量双达标">★</i>' if q else ""
    return """
<article class="card {qcls}" data-cat="{cat}" data-code="{code}" tabindex="0">
  <div class="card-top">
    <div class="nm"><b>{name}</b><span>{code}</span>{star}</div>
    <span class="badge {cat}">{label}</span>
  </div>
  <div class="px"><b>{now:.2f}</b><span class="{cls}">{tchg}</span></div>
  {spark}
  <div class="mini">
    <div><span>中位价</span><b>{midr:.2f}</b></div>
    <div><span>距中位</span><b class="{dcls}">{dmid}</b></div>
    <div><span>40日低</span><b>{low:.2f}</b></div>
    <div><span>60日箱</span><b>{box60}</b></div>
    <div><span>40日振</span><b>{amp40}</b></div>
    <div><span>20日箱</span><b>{box20:.1f}%</b></div>
    <div><span>量比</span><b>{pv:.2f}</b></div>
    <div><span>板后</span><b>{days}天</b></div>
    <div><span>板后箱</span><b>{post_box:.1f}%</b></div>
    <div><span>板后振</span><b>{post_amp:.2f}%</b></div>
    <div><span>250分位</span><b>{pct250:.0f}%</b></div>
    <div><span>距年高</span><b class="down">{dd250}</b></div>
  </div>
</article>""".format(
        qcls=qcls,
        cat=cat,
        code=esc(r["code"]),
        name=esc(r["name"]),
        label=label,
        star=star,
        now=r["now"],
        cls=updown(r["tchg"]),
        tchg=fmt_pct(r["tchg"], 2),
        spark=spark_svg(r["bars"], r["midr"], r["bd"]),
        midr=r["midr"],
        dcls=updown(r["dmid"]),
        dmid=fmt_pct(r["dmid"], 1),
        low=r["low"],
        box60=fmt_opt(r.get("box60"), 1, "%"),
        amp40=fmt_opt(r.get("amp40"), 2, "%"),
        box20=r["box20"],
        pv=r["pv"],
        days=r["days"],
        post_box=r["post_box"],
        post_amp=r["post_amp"],
        pct250=r["pct250"],
        dd250=fmt_pct(r["dd250"], 1),
    )


def modal_html(r) -> str:
    cat = r["cat"]
    label = CAT_LABEL[cat]
    is_start = bool(r.get("launch"))

    def ok(flag):
        return "ok" if flag else "warn"

    if is_start:
        cond_first = '<li class="ok">窗口内首板 1 次（{}），今日涨停启动</li>'.format(r["bd"])
        cond_no_more = '<li class="ok">首板后至昨日未再封板，今日涨停启动</li>'
        cond_today = '<li class="ok">今日涨停（启动）</li>'
        sideways_txt = (
            "首板后至昨日横盘：{} 日（无需至少 5 天），箱 {:.1f}%、收盘箱 {:.1f}%、"
            "均振 {:.2f}%、末端 {}"
        ).format(
            r["side_days"], r["post_box"], r["post_cbox"], r["post_amp"],
            fmt_pct(r["post_end"], 1),
        )
        qlabel = "启动 · 低波" if r.get("quiet") else "启动观察"
        start_tag = '<span class="tag qtag">今日涨停启动</span>'
    else:
        cond_first = '<li class="ok">窗口内仅 1 次涨停（{}）</li>'.format(r["bd"])
        cond_no_more = '<li class="ok">涨停后未再封板</li>'
        cond_today = '<li class="ok">今日{}（可涨可跌）</li>'.format("阴线" if r["bear"] else "阳线")
        sideways_txt = (
            "首板后横盘：{} 日，箱 {:.1f}%、收盘箱 {:.1f}%、均振 {:.2f}%、末端 {}"
        ).format(
            r["days"], r["post_box"], r["post_cbox"], r["post_amp"],
            fmt_pct(r["post_end"], 1),
        )
        qlabel = "★ 低波+质量" if r.get("quality") else "低波观察"
        start_tag = ""

    return """
<template id="m-{code}">
  <button class="close" aria-label="关闭">×</button>
  <div class="dlg-head">
    <h2>{name} <small>{code}</small></h2>
    <div class="tags">
      <span class="badge {cat}">{label}</span>
      <span class="tag {qtag}">{qlabel}</span>
      <span class="tag">涨停 {bd}</span>
      <span class="tag">板后 {days} 天</span>{start_tag}
      <span class="tag">{reason}</span>
    </div>
  </div>
  <div class="chart">{chart}</div>
  <div class="metrics">
    <div><span>涨停日收盘</span><b>{bc:.2f}</b></div>
    <div><span>涨停中位价</span><b>{midr:.2f}</b></div>
    <div><span>板后最低收盘</span><b>{cmin:.2f}</b></div>
    <div><span>板后最低开盘</span><b>{lmin:.2f}</b></div>
    <div><span>今日收盘</span><b>{now:.2f}</b></div>
    <div><span>今日涨跌</span><b class="{tcls}">{tchg}</b></div>
    <div><span>距中位价</span><b class="{dcls}">{dmid}</b></div>
    <div><span>40 日最低</span><b>{low:.2f}</b></div>
    <div><span>涨停收盘距低</span><b class="up">{dlow}</b></div>
    <div><span>20 日箱体</span><b>{box20:.1f}%</b></div>
    <div><span>板后箱体</span><b>{post_box:.1f}%</b></div>
    <div><span>板后收盘箱</span><b>{post_cbox:.1f}%</b></div>
    <div><span>板后均振</span><b>{post_amp:.2f}%</b></div>
    <div><span>期末距板收</span><b class="{ecls}">{post_end}</b></div>
    <div><span>250 日分位</span><b>{pct250:.0f}%</b></div>
    <div><span>距 250 日高</span><b class="down">{dd250}</b></div>
    <div><span>首板前 60 日箱</span><b>{box60}</b></div>
    <div><span>首板前 40 日箱</span><b>{box40}</b></div>
    <div><span>首板前 40 日均振</span><b>{amp40}</b></div>
    <div><span>首板前 60 日均振</span><b>{amp60}</b></div>
    <div><span>板后均量/首板量</span><b>{pv:.2f}</b></div>
    <div><span>板后最大回撤</span><b class="down">{mdd}</b></div>
  </div>
  {concepts}
  {fin}
  <div class="crit">
    <h3>条件核对</h3>
    <ul>
      {cond_first}
      {cond_no_more}
      <li class="ok">收盘从未跌破中位价（板后最低收盘 {cmin:.2f}）</li>
      <li class="{lflag}">{ltxt}（板后最低开盘 {lmin:.2f}）</li>
      <li class="ok">涨停前 40 个交易日无板</li>
      <li class="ok">40 日低点在板前 15 个交易日内（{lowd}，{lowdays} 个交易日前）</li>
      <li class="{pflag}">{sideways_txt}</li>
      <li class="{pflag2}">历史低位：250 日分位 {pct250:.0f}%（阈值 ≤{price_pct:g}%）</li>
      <li class="{qflag}">首板前长期低波：60 日箱 {box60}、40 日箱 {box40}、40 日均振 {amp40}</li>
      {cond_today}
    </ul>
  </div>
  <p class="tip">中位价 {midr:.2f}（涨停日开盘 + 收盘）是失效位：收盘或开盘跌破即形态不成立，盘中最高/最低不参与判断。数据为公开行情整理，不构成投资建议。</p>
</template>""".format(
        code=esc(r["code"]),
        name=esc(r["name"]),
        cat=cat,
        label=label,
        bd=r["bd"],
        days=r["days"],
        reason=esc(r["reason"] or "—"),
        chart=candle_svg(r["bars"], r["midr"], r["bd"], r["lowd"], r["low"]),
        bc=r["bc"],
        midr=r["midr"],
        cmin=r["cmin"],
        lmin=r["lmin"],
        now=r["now"],
        tcls=updown(r["tchg"]),
        tchg=fmt_pct(r["tchg"], 2),
        dcls=updown(r["dmid"]),
        dmid=fmt_pct(r["dmid"], 1),
        low=r["low"],
        dlow=fmt_pct(r["dlow"], 1),
        box20=r["box20"],
        post_box=r["post_box"],
        post_cbox=r["post_cbox"],
        post_amp=r["post_amp"],
        post_end=fmt_pct(r["post_end"], 1),
        ecls=updown(r["post_end"]),
        pflag=ok(r["post_sideways"]),
        pct250=r["pct250"],
        dd250=fmt_pct(r["dd250"], 1),
        price_pct=r.get("price_pct", 30),
        pflag2=ok(r["pct250"] <= r.get("price_pct", 30)),
        box60=fmt_opt(r.get("box60"), 1, "%"),
        box40=fmt_opt(r.get("box40"), 1, "%"),
        amp40=fmt_opt(r.get("amp40"), 2, "%"),
        amp60=fmt_opt(r.get("amp60"), 2, "%"),
        qtag="qtag" if (r.get("quality") or (is_start and r.get("quiet"))) else "",
        qlabel=qlabel,
        start_tag=start_tag,
        cond_first=cond_first,
        cond_no_more=cond_no_more,
        cond_today=cond_today,
        sideways_txt=sideways_txt,
        qflag=ok(r.get("quiet")),
        pv=r["pv"],
        mdd=fmt_pct(r["mdd"], 1),
        lflag=ok(r["hold_l"]),
        ltxt="开盘未破中位价" if r["hold_l"] else "开盘曾破中位价",
        concepts=concepts_html(r.get("concepts")),
        fin=fin_html(r.get("fin")),
        lowd=r["lowd"],
        lowdays=r["lowpos"] + 1,
    )


def table_row(r) -> str:
    q = bool(r.get("quality"))
    quiet = bool(r.get("quiet"))
    cat = r.get("cat", "")
    return """
<tr class="{qcls}" data-code="{code_raw}" data-text="{text}">
  <td>{code}</td><td>{name}</td><td>{reason}</td><td>{bd}</td><td>{days}</td>
  <td>{post_box:.1f}%</td><td>{post_amp:.2f}%</td><td class="{ecls}">{post_end}</td>
  <td>{pct250:.0f}%</td><td class="down">{dd250}</td>
  <td>{midr:.2f}</td><td>{now:.2f}</td>
  <td class="{dcls}">{dmid}</td>
  <td>{low:.2f}</td><td class="up">{dlow}</td>
  <td>{box20:.1f}%</td>
  <td>{box60}</td><td>{box40}</td><td>{amp40}</td>
  <td class="{qflag2}">{qmark2}</td>
  <td>{pv:.2f}</td>
  <td>{cat}</td><td class="{qflag}">{qmark}</td>
</tr>""".format(
        qcls="q" if q else ("w" if quiet else ""),
        text=esc(r["code"] + " " + r["name"] + " " + (r["reason"] or "")),
        code=esc(r["code"]),
        code_raw=esc(r["code"]),
        name=esc(r["name"]),
        reason=esc(r["reason"] or ""),
        bd=r["bd"],
        days=r["days"],
        post_box=r["post_box"],
        post_amp=r["post_amp"],
        post_end=fmt_pct(r["post_end"], 1),
        ecls=updown(r["post_end"]),
        pct250=r["pct250"],
        dd250=fmt_pct(r["dd250"], 1),
        midr=r["midr"],
        now=r["now"],
        dcls=updown(r["dmid"]),
        dmid=fmt_pct(r["dmid"], 1),
        low=r["low"],
        dlow=fmt_pct(r["dlow"], 1),
        box20=r["box20"],
        box60=fmt_opt(r.get("box60"), 1, "%"),
        box40=fmt_opt(r.get("box40"), 1, "%"),
        amp40=fmt_opt(r.get("amp40"), 2, "%"),
        qflag2="yes" if quiet else "",
        qmark2="✓" if quiet else "",
        pv=r["pv"],
        cat=CAT_LABEL.get(cat, ""),
        qflag="yes" if q else "",
        qmark="★" if q else "",
    )


CSS = r"""
:root{--bg:#F3F5F8;--card:#fff;--ink:#1F2937;--muted:#6B7280;--line:#E4E8EE;
--red:#C2410C;--red2:#D93F3F;--green:#2E8B57;--gold:#B45309;--blue:#2563EB}
*{box-sizing:border-box}
html,body{margin:0;padding:0}
body{background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei","Noto Sans SC",sans-serif;-webkit-font-smoothing:antialiased}
.wrap{max-width:1320px;margin:0 auto;padding:0 24px}
.hero{background:linear-gradient(180deg,#fff 0%,#F8FAFC 100%);border-bottom:1px solid var(--line);padding:30px 0 22px}
.eyebrow{font-size:11px;letter-spacing:2.5px;font-weight:800;color:var(--gold)}
h1{margin:5px 0 6px;font-size:32px;letter-spacing:1px}
h1 span{font-size:14px;font-weight:500;color:var(--muted);margin-left:10px;letter-spacing:0}
.sub{font-size:13px;color:var(--muted);line-height:1.75;max-width:940px}
.sub b{color:var(--ink)}
.stats{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px;margin-top:18px}
.stats.six{grid-template-columns:repeat(6,minmax(0,1fr))}
.stat{background:#fff;border:1px solid var(--line);border-radius:12px;padding:11px 14px 10px;position:relative;overflow:hidden}
.stat:before{content:"";position:absolute;left:0;top:0;bottom:0;width:3px;background:var(--gold)}
.stat:nth-child(2):before{background:#D97706}
.stat:nth-child(3):before{background:var(--blue)}
.stat:nth-child(4):before{background:var(--red2)}
.stat:nth-child(5):before{background:var(--green)}
.stat b{display:block;font-size:24px;line-height:1.15;font-variant-numeric:tabular-nums}
.stat span{font-size:11px;color:var(--muted)}
.note{margin-top:12px;font-size:11.5px;color:#92400E;background:#FFFBEB;border:1px solid #FDE68A;border-radius:9px;padding:8px 11px;line-height:1.65}
.note.quiet{color:#1E40AF;background:#EFF6FF;border-color:#BFDBFE;margin-top:8px}
.toolbar{display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:18px 0 12px}
.fbtn{border:1px solid var(--line);background:#fff;color:#475569;font-size:12px;font-weight:700;padding:7px 13px;border-radius:999px;cursor:pointer;transition:.15s}
.fbtn:hover{border-color:#CBD5E1;background:#F8FAFC}
.fbtn.on{background:#1F2937;border-color:#1F2937;color:#fff}
.fbtn .n{font-weight:500;opacity:.65;margin-left:4px}
.legend{margin-left:auto;font-size:11px;color:#94A3B8;display:flex;gap:12px;align-items:center}
.legend i{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:4px;vertical-align:-1px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(212px,1fr));gap:12px;padding-bottom:34px}
.card{background:#fff;border:1px solid var(--line);border-radius:14px;padding:13px 14px 11px;cursor:pointer;transition:transform .15s,box-shadow .15s,border-color .15s;outline:none}
.card.quality{border-top:3px solid var(--gold)}
.card.watch{border-top:3px solid #E2E8F0}
.card.launch{border-top:3px solid #7C3AED}
.qstar{color:var(--gold);font-style:normal;margin-left:4px;font-size:11px}
.card:hover,.card:focus{transform:translateY(-2px);box-shadow:0 10px 24px rgba(15,23,42,.08);border-color:#CBD5E1}
.card-top{display:flex;justify-content:space-between;align-items:flex-start;gap:8px}
.nm b{font-size:15px;letter-spacing:.2px}
.nm span{font-size:10.5px;color:#9AA6B6;margin-left:5px;font-variant-numeric:tabular-nums}
.badge{font-size:10px;font-weight:800;padding:2px 7px;border-radius:999px;white-space:nowrap}
.badge.core{background:#FEF3C7;color:#92400E}
.badge.strong{background:#DBEAFE;color:#1D4ED8}
.badge.edge{background:#FEE2E2;color:#B91C1C}
.badge.start{background:#EDE9FE;color:#6D28D9}
.px{display:flex;align-items:baseline;gap:9px;margin:7px 0 1px}
.px b{font-size:21px;letter-spacing:.2px;font-variant-numeric:tabular-nums}
.px span{font-size:12px;font-weight:800}
.spark{width:100%;height:48px;display:block;margin:1px 0 3px}
.mini{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:4px 14px;border-top:1px solid #F1F4F8;padding-top:8px}
.mini div{display:flex;justify-content:space-between;gap:3px;font-size:10.5px;min-width:0}
.mini span{color:#94A3B8;white-space:nowrap}
.mini b{font-variant-numeric:tabular-nums;white-space:nowrap}
.up{color:var(--red2)}
.down{color:var(--green)}
.full{display:none;padding-bottom:34px}
.full.show{display:block}
.full-head{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin:4px 0 10px}
.full-head h2{margin:0;font-size:18px}
.full-head h2 span{font-size:12px;color:var(--muted);font-weight:500;margin-left:6px}
#q{flex:1;min-width:220px;max-width:360px;border:1px solid var(--line);border-radius:9px;padding:8px 12px;font-size:12px;background:#fff;outline:none}
#q:focus{border-color:#93C5FD;box-shadow:0 0 0 3px rgba(37,99,235,.08)}
.table-wrap{overflow:auto;background:#fff;border:1px solid var(--line);border-radius:12px;max-height:72vh}
table{border-collapse:collapse;width:100%;font-size:12px;min-width:1420px}
th{position:sticky;top:0;z-index:2;background:#F8FAFC;color:#64748B;font-size:10.5px;font-weight:800;letter-spacing:.3px;text-align:right;padding:9px 10px;border-bottom:1px solid var(--line);white-space:nowrap}
td{padding:7px 10px;border-bottom:1px solid #F1F4F8;text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
th:nth-child(1),th:nth-child(2),th:nth-child(3),td:nth-child(1),td:nth-child(2),td:nth-child(3){text-align:left}
tbody tr{cursor:pointer}
tbody tr:hover{background:#F8FAFC}
tbody tr.q{background:#FFFBEB}
tbody tr.q:hover{background:#FEF3C7}
tbody tr.w{background:#F8FAFC}
tbody tr.w:hover{background:#F1F5F9}
.yes{color:var(--gold);font-weight:800}
footer{border-top:1px solid var(--line);padding:20px 0 48px;font-size:11.5px;color:#94A3B8;line-height:1.9}
footer b{color:#64748B}
.mask{position:fixed;inset:0;background:rgba(15,23,42,.45);backdrop-filter:blur(2px);display:none;align-items:center;justify-content:center;padding:18px;z-index:50}
.mask.on{display:flex}
.dlg{background:#fff;border-radius:16px;width:min(780px,96vw);max-height:90vh;overflow:auto;padding:22px 24px 18px;position:relative;box-shadow:0 30px 80px rgba(15,23,42,.3)}
.close{position:absolute;right:13px;top:10px;border:0;background:transparent;font-size:24px;line-height:1;color:#94A3B8;cursor:pointer;padding:4px 8px;border-radius:8px}
.close:hover{background:#F1F5F9;color:#334155}
.dlg-head h2{margin:0 30px 4px 0;font-size:21px}
.dlg-head h2 small{font-size:12px;color:#94A3B8;font-weight:500;margin-left:7px;font-variant-numeric:tabular-nums}
.tags{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0 12px}
.tag{font-size:10.5px;padding:2px 8px;border-radius:999px;background:#F1F5F9;color:#64748B;font-weight:700}
.tag.qtag{background:#FEF3C7;color:#92400E}
.chart{margin:4px 0 12px}
.chart svg{width:100%;height:auto;display:block}
.metrics{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px 16px;border-top:1px solid #EFF2F6;padding-top:12px}
.metrics div{display:flex;justify-content:space-between;gap:8px;font-size:12px;padding:2px 0}
.metrics span{color:#94A3B8}
.metrics b{font-variant-numeric:tabular-nums}
.crit{margin-top:14px;border-top:1px solid #EFF2F6;padding-top:12px}
.fin{margin-top:14px;border-top:1px solid #EFF2F6;padding-top:12px}
.fin h3{margin:0 0 8px;font-size:12px;color:#64748B;letter-spacing:.4px}
.fin h3 span{font-weight:500;color:#94A3B8;margin-left:6px;font-size:10.5px;letter-spacing:0}
.fin-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px}
.fin-item{background:#F8FAFC;border:1px solid #EFF2F6;border-radius:10px;padding:9px 11px}
.fin-item span{display:block;font-size:10.5px;color:#94A3B8}
.fin-item b{display:block;font-size:15px;margin:3px 0 2px;font-variant-numeric:tabular-nums}
.fin-item em{font-style:normal;font-size:11px;font-weight:800}
.fin-item em.up{color:var(--red2)}
.fin-item em.down{color:var(--green)}
.fin-item em.na{color:#94A3B8;font-weight:500}
.fin-none{margin:0;font-size:11.5px;color:#94A3B8;line-height:1.7}
.concepts{margin-top:14px;border-top:1px solid #EFF2F6;padding-top:12px}
.concepts h3{margin:0 0 8px;font-size:12px;color:#64748B;letter-spacing:.4px}
.concepts h3 span{font-weight:500;color:#94A3B8;margin-left:6px;font-size:10.5px;letter-spacing:0}
.cchips{display:flex;flex-wrap:wrap;gap:6px}
.cchip{font-size:11px;padding:2px 8px;border-radius:999px;background:#F1F5F9;color:#475569;line-height:1.6}
.concepts-none{margin:0;font-size:11.5px;color:#94A3B8;line-height:1.7}
.crit h3{margin:0 0 6px;font-size:12px;color:#64748B;letter-spacing:.4px}
.crit ul{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:4px 18px;font-size:12px}
.crit li{position:relative;padding-left:18px;line-height:1.6}
.crit li:before{content:"✓";position:absolute;left:0;top:0;color:var(--green);font-weight:800}
.crit li.warn:before{content:"!";color:#D97706}
.tip{margin:12px 0 0;font-size:11px;color:#94A3B8;line-height:1.7}
@media(max-width:900px){.stats,.stats.six{grid-template-columns:repeat(2,minmax(0,1fr))}.grid{grid-template-columns:repeat(auto-fill,minmax(180px,1fr))}.metrics{grid-template-columns:repeat(2,minmax(0,1fr))}.crit ul{grid-template-columns:1fr}.fin-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:560px){.wrap{padding:0 14px}h1{font-size:26px}.grid{grid-template-columns:1fr 1fr;gap:8px}.card{padding:10px 11px}.mini{grid-template-columns:1fr 1fr}.legend{display:none}}
"""

JS = r"""
(function(){
  var mask=document.getElementById('mask'),dlg=document.getElementById('dlg');
  function closeDlg(){mask.classList.remove('on');document.body.style.overflow='';dlg.innerHTML='';}
  document.querySelectorAll('.card').forEach(function(c){
    c.addEventListener('click',function(){openModal(c.dataset.code);});
  });
  function openModal(code){
    var t=document.getElementById('m-'+code);
    if(!t)return;
    dlg.innerHTML='';
    dlg.appendChild(t.content.cloneNode(true));
    mask.classList.add('on');document.body.style.overflow='hidden';
  }
  document.getElementById('tbody').addEventListener('click',function(e){
    var tr=e.target.closest('tr[data-code]');
    if(tr)openModal(tr.dataset.code);
  });
  dlg.addEventListener('click',function(e){if(e.target.closest('.close'))closeDlg();});
  mask.addEventListener('click',function(e){if(e.target===mask)closeDlg();});
  document.addEventListener('keydown',function(e){if(e.key==='Escape')closeDlg();});
  document.querySelectorAll('.fbtn').forEach(function(b){
    b.addEventListener('click',function(){
      var f=b.dataset.f;
      document.querySelectorAll('.fbtn').forEach(function(x){x.classList.toggle('on',x===b);});
      var full=document.getElementById('full'),grid=document.getElementById('grid');
      if(f==='full'){full.classList.add('show');grid.style.display='none';return;}
      full.classList.remove('show');grid.style.display='grid';
      document.querySelectorAll('.card').forEach(function(c){
        c.style.display=(f==='all'||c.dataset.cat===f)?'':'none';
      });
    });
  });
  var q=document.getElementById('q');
  if(q){q.addEventListener('input',function(){
    var v=q.value.trim().toLowerCase();
    document.querySelectorAll('#tbody tr').forEach(function(tr){
      tr.style.display=tr.dataset.text.toLowerCase().indexOf(v)>=0?'':'none';
    });
  });}
})();
"""


def build_html(meta, hard, cards, starters, out_path: Path):
    n_cards = len(cards)
    cards_html = "\n".join(card_html(r) for r in cards)
    modals = "\n".join(modal_html(r) for r in hard + starters)
    rows = "\n".join(table_row(r) for r in hard)
    counts = Counter(r["cat"] for r in cards)

    post_extra = (
        "首板后<b>横盘</b>（5-23 日、板后箱≤17%、收盘箱≤11%、均振≤4.5%、末端±10%）为硬条件；"
    )
    post_footer = (
        '<p><b>板后横盘</b>：首板后 5～23 个交易日（上限 = 样例最大横盘 21 日 + 2）；'
        '箱体 ≤17%、收盘箱 ≤11%、日均振幅 ≤4.5%、期末（现价）相对首板收盘 ±10%。'
        '参考：深中华A 7/23→8/19：19 日 / 13.3% / 8.6% / 3.63% / +3.3%；'
        '国芳集团 7/29→8/27：21 日 / 16.5% / 10.08% / 3.87% / -1.94%。</p>'
    )
    price_pct_txt = "{:g}".format(meta["price_pct"])
    price_extra = (
        "现价处于自身 <b>250 日区间下 {}%</b>（参考常山 14%、深中华 19%、国芳 24%）为硬条件；"
    ).format(price_pct_txt)
    price_footer = (
        '<p><b>历史低位</b>：现价分位 =（现价 − 250 日低）÷（250 日高 − 250 日低），'
        '要求 ≤{}%；参考常山北明 14%、深中华A 19%、国芳集团 24%（九阳股份 59% '
        '属高位低波，不作低价样本）。--price-pct 可调。</p>'
    ).format(price_pct_txt)
    if meta["n_q"]:
        quality_note = '质量名单 <b>{}/{}</b> 来自该日'.format(meta["top_in_q"], meta["n_q"])
    else:
        quality_note = '质量名单 <b>0</b> 只' 

    base_stats = (
        '<div class="stat"><b>{}</b><span>窗口涨停（{}，去重）</span></div>'.format(
            meta["n_window"], meta["universe"]
        )
        + '<div class="stat"><b>{}</b><span>仅 1 次涨停</span></div>'.format(meta["n_single"])
        + '<div class="stat"><b>{}</b><span>之后无板 + 40 日无板</span></div>'.format(meta["n_pre"])
        + '<div class="stat"><b>{}</b><span>守中位 + 板后横盘 + 历史低位 + 15 日内低点</span></div>'.format(meta["n_hard"])
    )
    if meta["require_quiet"]:
        stats_class = "stats six"
        stats = base_stats + (
            '<div class="stat"><b>{}</b><span>首板前低波</span></div>'.format(meta["n_quiet"])
            + '<div class="stat"><b>{}</b><span>低波 + 质量</span></div>'.format(meta["n_q"])
        )
        quiet_note = (
            '<div class="note quiet">首板前长期低波：60 日箱体 ≤50%、40 日箱体 ≤35%、'
            '40 日均振幅 ≤4.0%；低波 <b>{}</b> 只，其中 <b>{}</b> 只同时通过质量过滤（★）。</div>'
        ).format(meta["n_quiet"], meta["n_q"])
        quiet_legend = (
            '<span><i style="background:#B45309"></i>★ 低波+质量</span>'
            '<span><i style="background:#E2E8F0"></i>灰顶=低波观察</span>'
            '<span><i style="background:#7C3AED"></i>紫顶=启动</span>'
        )
        quiet_footer = (
            '<p><b>低波过滤</b>：首板前 60 日箱体 ≤50%、40 日箱体 ≤35%、'
            '40 日均振幅 ≤4.0%（参考常山北明、九阳股份首板前形态）。</p>'
        )
        sub_extra = "首板前<b>长期低波</b>（60 日箱≤50%、40 日箱≤35%、40 日均振≤4.0%）为一票否决；"
    else:
        stats_class = "stats"
        stats = base_stats + '<div class="stat"><b>{}</b><span>质量入围</span></div>'.format(meta["n_q"])
        quiet_note = quiet_legend = quiet_footer = sub_extra = ""

    launch_note = (
        '；今日<b>启动</b> <b>{}</b> 只（今日涨停，无需板后至少 5 日震荡）'.format(
            meta["n_start"]
        )
    )

    doc = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>寻龙看板 · {date}</title>
<style>{css}</style>
</head>
<body>
<header class="hero">
  <div class="wrap">
    <div class="eyebrow">A股 · {universe} · 单板守中位 · 二波候选</div>
    <h1>寻龙看板<span>{date}（{weekday}）</span></h1>
    <p class="sub">候选池：<b>{pool_text}</b>。{post_extra}{price_extra}{sub_extra}最近 {weeks} 个完整交易周内<b>只涨停一次</b>、之后<b>未再封板</b>、收盘和开盘<b>从未跌破涨停中位价</b>的低位单板股。中位价 =（涨停日开盘 + 收盘）÷ 2；<b>40 日无板</b>、<b>15 日内见低点</b>、缩量横盘为附加过滤。</p>
    <div class="{stats_class}">{stats}</div>
    <div class="note">窗口 <b>{wstart} ~ {wend}</b>；<b>{top_day}</b> 单日 <b>{top_count}</b> 只{universe}涨停，{quality_note}{launch_note}。普涨日样本天然偏多，需结合板块、量能与大盘二次筛选。</div>
    {quiet_note}
  </div>
</header>
<main class="wrap">
  <div class="toolbar">
    <button class="fbtn on" data-f="all">全部<span class="n">{n_cards}</span></button>
    <button class="fbtn" data-f="core">核心<span class="n">{n_core}</span></button>
    <button class="fbtn" data-f="strong">强势<span class="n">{n_strong}</span></button>
    <button class="fbtn" data-f="edge">贴线<span class="n">{n_edge}</span></button>
    <button class="fbtn" data-f="start">启动<span class="n">{n_start}</span></button>
    <button class="fbtn" data-f="full">全量硬条件<span class="n">{n_hard}</span></button>
    <div class="legend">{quiet_legend}<span><i style="background:#C2410C"></i>收盘线</span><span><i style="background:#94A3B8"></i>中位价</span><span>按距中位升序</span><span>点卡片或全量表行看详情</span></div>
  </div>
  <section class="grid" id="grid">{cards}</section>
  <section class="full" id="full">
    <div class="full-head">
      <h2>全量硬条件名单 <span>{n_hard} 只 · 收盘未破中位价 + 首板后横盘 + 现价250日分位 ≤{price_pct_txt}% + 40 日低点在 15 日内 · 按距中位价升序</span></h2>
      <input id="q" placeholder="搜索代码 / 名称 / 题材">
    </div>
    <div class="table-wrap">
      <table>
        <thead><tr><th>代码</th><th>名称</th><th>题材</th><th>涨停日</th><th>板后</th><th>板后箱</th><th>板后振</th><th>末端</th><th>250分位</th><th>距年高</th><th>中位价</th><th>现价</th><th>距中位</th><th>40日低</th><th>距低</th><th>20箱</th><th>60箱</th><th>40箱</th><th>40振</th><th>低波</th><th>量比</th><th>分类</th><th>入围</th></tr></thead>
        <tbody id="tbody">{rows}</tbody>
      </table>
    </div>
  </section>
</main>
<div class="mask" id="mask"><div class="dlg" id="dlg"></div></div>
{modals}
<footer><div class="wrap">
<p><b>口径</b>：窗口 {wstart} ~ {wend}（{weeks} 个完整交易周）；涨停中位价 =（涨停日开盘 + 收盘）÷ 2；“没有跌破”按<b>收盘价和开盘价</b>，盘中最低/最高不再参与判断；“没有再涨停”按收盘涨停计；40 日无板与 15 日低点均以涨停日前 40 个交易日为窗口。</p>
{post_footer}
{price_footer}
<p><b>候选池</b>：{pool_text}。质量过滤：距 40 日低 ≤35%、现价距中位 ≤12%（低于 1% 归贴线）、20 日箱体 ≤40%、板后均量 ≤ 首板量 0.8 倍。分档：距中位 &lt;1% 或开盘破线为贴线，1%～8% 为核心，&gt;8% 为强势。</p>
<p><b>启动</b>：与寻龙看板同一候选池和首板前条件（窗口内仅 1 次首板、40 日无板、低波、历史低位、15 日内低点、守中位），但要求<b>今日涨停</b>；首板后至昨日的横盘可不足 5 日（仍要求总板后 ≤23 日，箱体/收盘箱/均振/末端在上限内），单列为「启动」。</p>
{quiet_footer}
<p><b>数据</b>：开盘啦历史涨停池 + 新浪不复权日线，截至 {date} 收盘；弹窗「最新季度总结」来自东方财富 F10 主要指标（最新一期定期报告，同比上年同期）。候选 {n_cand} 只，日线失败 {n_fail} 只。本页仅为公开行情形态整理，不构成投资建议。</p>
</div></footer>
<script>{js}</script>
</body>
</html>""".format(
        date=meta["date"],
        weekday=meta["weekday"],
        universe=meta["universe"],
        pool_text=meta["pool_text"],
        weeks=meta["weeks"],
        css=CSS,
        js=JS,
        n_window=meta["n_window"],
        n_single=meta["n_single"],
        n_pre=meta["n_pre"],
        n_hard=meta["n_hard"],
        n_q=meta["n_q"],
        wstart=meta["window_start"],
        wend=meta["window_end"],
        top_day=meta["top_day"][5:],
        top_count=meta["top_count"],
        top_in_q=meta["top_in_q"],
        n_core=counts.get("core", 0),
        n_strong=counts.get("strong", 0),
        n_edge=counts.get("edge", 0),
        n_start=meta["n_start"],
        n_cards=n_cards,
        stats=stats,
        stats_class=stats_class,
        quiet_note=quiet_note,
        quiet_legend=quiet_legend,
        quiet_footer=quiet_footer,
        sub_extra=sub_extra,
        post_extra=post_extra,
        price_extra=price_extra,
        post_footer=post_footer,
        price_footer=price_footer,
        price_pct_txt=price_pct_txt,
        quality_note=quality_note,
        launch_note=launch_note,
        cards=cards_html,
        rows=rows,
        modals=modals,
        n_cand=meta["n_cand"],
        n_fail=meta["n_fail"],
    )
    out_path.write_text(doc, encoding="utf-8")


def parse_args():
    p = argparse.ArgumentParser(description="寻龙看板：主板非 ST、首板前低波、单板守中位筛选 + HTML")
    p.add_argument("--version", action="version", version="寻龙看板 " + VERSION)
    p.add_argument("--date", default=date.today().isoformat(), help="目标交易日 YYYY-MM-DD")
    p.add_argument("--weeks", type=int, default=5, help="窗口周数，默认 5（覆盖板后 6-23 日）")
    p.add_argument("--window-start", default="", help="手动覆盖窗口起点")
    p.add_argument("--window-end", default="", help="手动覆盖窗口终点")
    p.add_argument("--root", default=str(DEFAULT_ROOT), help="复盘根目录")
    p.add_argument("--out-dir", default="", help="直接指定输出目录")
    p.add_argument("--pool", default=str(DEFAULT_POOL), help="开盘啦历史池路径")
    p.add_argument("--all-boards", action="store_true", help="包含创业板/科创板/北交所（默认仅主板 60/00）")
    p.add_argument("--include-st", action="store_true", help="保留 ST（默认排除）")
    p.add_argument("--no-quiet", action="store_true", help="关闭首板前长期低波过滤（默认开启）")
    p.add_argument("--price-pct", type=float, default=30.0, help="现价在自身250日区间的分位上限，默认 30")
    p.add_argument("--jobs", type=int, default=4, help="并发抓取数，默认 4")
    p.add_argument("--top", type=int, default=60, help="卡片最多展示数，默认 60")
    return p.parse_args()


def main():
    args = parse_args()
    target = date.fromisoformat(args.date)
    start, end = window_range(target, max(1, args.weeks))
    if args.window_start:
        start = date.fromisoformat(args.window_start)
    if args.window_end:
        end = date.fromisoformat(args.window_end)
    if start > end:
        raise SystemExit("窗口起点晚于终点")

    pool = load_pool(Path(args.pool).expanduser())
    dates = sorted(pool)
    codes_by_date = {
        d: {s["code"] for s in pool[d].get("stocks", [])} for d in dates
    }

    cands, win, n_single, n_window, day_counts = prefilter(
        pool,
        codes_by_date,
        dates,
        start,
        end,
        target,
        main_only=not args.all_boards,
        exclude_st=not args.include_st,
    )
    if not day_counts:
        raise SystemExit("窗口内没有符合板块/ST 条件的涨停股")
    top_day = max(day_counts, key=day_counts.get)
    top_count = day_counts[top_day]

    print(
        "窗口 {}~{}：涨停 {} 只（去重），仅 1 次涨停 {} 只，预筛候选 {} 只".format(
            start, end, n_window, n_single, len(cands)
        )
    )

    launch_cands = launch_candidates(
        pool,
        codes_by_date,
        dates,
        start,
        end,
        target,
        main_only=not args.all_boards,
        exclude_st=not args.include_st,
    )

    results = []
    fail = 0
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
        futs = {ex.submit(fetch_k, c["code"]): c for c in cands}
        for f in futs:
            c = futs[f]
            bars = f.result()
            if not bars:
                fail += 1
                continue
            r = analyze(c, bars, target.isoformat())
            if r:
                results.append(r)

    launch_results = []
    fail_start = 0
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
        futs = {ex.submit(fetch_k, c["code"]): c for c in launch_cands}
        for f in futs:
            c = futs[f]
            bars = f.result()
            if not bars:
                fail_start += 1
                continue
            r = analyze(c, bars, target.isoformat(), launch=True)
            if r:
                launch_results.append(r)

    require_quiet = not args.no_quiet
    for r in results:
        r["price_pct"] = args.price_pct
    for r in launch_results:
        r["price_pct"] = args.price_pct
    hard = [r for r in results if r["hold_c"] and r["lowpos"] <= 14 and r["post_sideways"] and r["pct250"] <= args.price_pct]
    quality = [r for r in hard if is_quality(r, args.include_st, require_quiet)]
    quiet_list = [r for r in hard if r.get("quiet")]
    for r in hard:
        r["quality"] = r in quality
        r["cat"] = category(r)

    start_hard = [
        r for r in launch_results
        if r["hold_c"] and r["lowpos"] <= 14 and r["post_sideways"]
        and r["pct250"] <= args.price_pct
    ]
    for r in start_hard:
        r["quality"] = False
        r["cat"] = "start"
    start_cards = [r for r in start_hard if not require_quiet or r.get("quiet")]

    quality.sort(key=lambda r: (r["dmid"], -r["days"], r["code"]))
    quiet_list.sort(key=lambda r: (r["dmid"], -r["days"], r["code"]))
    hard.sort(key=lambda r: (r["dmid"], r["code"]))
    start_cards.sort(key=lambda r: (r["dmid"], r["code"]))
    cards = quality + [r for r in quiet_list if not r["quality"]] if require_quiet else quality
    cards += start_cards
    cards.sort(key=lambda r: (r["dmid"], r["code"]))
    cards = cards[: args.top]

    if not args.all_boards and not args.include_st:
        universe, pool_text = "主板非ST", "主板（60/00）、非 ST"
    elif not args.all_boards:
        universe, pool_text = "主板", "主板（60/00）"
    elif not args.include_st:
        universe, pool_text = "非ST", "全 A、非 ST"
    else:
        universe, pool_text = "全A", "全 A"

    meta = {
        "date": target.isoformat(),
        "weekday": weekday_cn(target),
        "window_start": start.isoformat(),
        "window_end": end.isoformat(),
        "n_window": n_window,
        "n_single": n_single,
        "n_pre": len(cands),
        "n_hard": len(hard),
        "n_q": len(quality),
        "top_day": top_day,
        "top_count": top_count,
        "top_in_q": sum(1 for r in quality if r["bd"] == top_day),
        "universe": universe,
        "pool_text": pool_text,
        "n_quiet": len(quiet_list),
        "require_quiet": require_quiet,
        "price_pct": args.price_pct,
        "weeks": args.weeks,
        "n_cand": len(cands),
        "n_fail": fail,
        "n_start": sum(1 for r in cards if r["cat"] == "start"),
        "n_start_hard": len(start_hard),
        "n_fail_start": fail_start,
    }

    if args.out_dir:
        out_dir = Path(args.out_dir).expanduser()
    elif IS_WINDOWS:
        out_dir = DEFAULT_DESKTOP
    else:
        root = Path(args.root).expanduser()
        out_dir = root / str(target.year) / "{}月".format(target.month) / str(target.day)
    out_dir.mkdir(parents=True, exist_ok=True)
    html_path = out_dir / "寻龙看板_{}.html".format(target.isoformat())

    modal_rows = hard + start_cards
    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as ex:
        futs = {ex.submit(fetch_finance, r["code"]): r for r in modal_rows}
        for f in futs:
            futs[f]["fin"] = f.result()
        # 弹窗「全部概念」：东财 F10 + 同花顺概念题材 + 大智慧概念板块
        futs = {ex.submit(fetch_concepts, r["code"]): r for r in modal_rows}
        for f in futs:
            futs[f]["concepts"] = f.result()
    n_fin = sum(1 for r in hard if r.get("fin"))
    n_fin_start = sum(1 for r in start_cards if r.get("fin"))
    n_con = sum(1 for r in modal_rows if r.get("concepts"))
    n_concepts = sum(len(r.get("concepts") or []) for r in modal_rows)
    build_html(meta, hard, cards, start_cards, html_path)

    print("硬条件（含板后横盘）{} 只，首板前低波 {} 只，质量入围 {} 只（核心 {} / 强势 {} / 贴线 {}）；启动卡片 {} 只（硬条件 {} 只）".format(
        len(hard), len(quiet_list), len(quality),
        sum(1 for r in quality if r["cat"] == "core"),
        sum(1 for r in quality if r["cat"] == "strong"),
        sum(1 for r in quality if r["cat"] == "edge"),
        len(start_cards),
        len(start_hard),
    ))
    print("HTML:", html_path)
    print("最新季度业绩（归母/扣非/营收/EPS + 同比）：全量硬条件 {}/{} 只抓取成功".format(n_fin, len(hard)))
    print("最新季度业绩：启动卡片 {}/{} 只抓取成功".format(n_fin_start, len(start_cards)))
    print("全部概念（东财 F10 + 同花顺 + 大智慧）：{}/{} 只抓取成功，共 {} 个概念标签".format(
        n_con, len(modal_rows), n_concepts
    ))
    if fail:
        print("提示：{} 只候选日线抓取失败（北交所或停牌），已跳过".format(fail))
    if fail_start:
        print("提示：{} 只启动候选日线抓取失败，已跳过".format(fail_start))


if __name__ == "__main__":
    main()
