# -*- coding: utf-8 -*-
"""今日梯队 + 2024 年以来老龙/指引关系 -> section_data.json。
文件名保留以免破坏现有本机流水线；不再渲染历史对照日，也不生成历史卡组。
"""
import json
import sys
from pathlib import Path

from leader_cycles import derive_leader_maps

sys.stdout.reconfigure(encoding="utf-8")

CUR_DATE = "2026-12-29"
HISTORY_START = "2024-01-01"
BASE = Path(__file__).resolve().parent


def is_bj(code):
    return code.startswith(("8", "4", "920"))


def seal_turnover_pct(amount, turnover_amount):
    try:
        if amount is None or turnover_amount is None:
            return None
        amount, turnover_amount = float(amount), float(turnover_amount)
        if amount < 0 or turnover_amount <= 0:
            return None
        return amount / turnover_amount * 100
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def load():
    hist = json.loads((BASE / "kaipan_history.json").read_text("utf-8"))
    cur = json.loads((BASE / "current_pool.json").read_text("utf-8"))
    return hist, cur


def enrich_rival_rows(rows, extra, current_lb):
    """给对手补当前地域、行业；若对手也在今日天梯，附今日实际板位。"""
    enriched = []
    for row in rows:
        item = dict(row)
        profile = extra.get(row["code"]) or {}
        item["industry"] = profile.get("industry", "")
        item["region"] = profile.get("region", "")
        item["current_lb"] = current_lb.get(row["code"])
        enriched.append(item)
    return enriched


def enrich_cycle_rows(rows, extra):
    """给指引周期行补所属地域与行业；无源数据留空，不推测。"""
    enriched = []
    for row in rows:
        item = dict(row)
        profile = extra.get(row["code"]) or {}
        item["industry"] = profile.get("industry", "")
        item["region"] = profile.get("region", "")
        enriched.append(item)
    return enriched


def main():
    hist, cur = load()
    current_codes = {s["code"] for s in cur["stocks"]}
    # 2024 年以前的数据即使保留在缓存里也不参与识别；当前日直接使用东财当前池
    daily = {
        date: payload["stocks"]
        for date, payload in hist.items()
        if HISTORY_START <= date < CUR_DATE and payload.get("stocks")
    }
    daily[CUR_DATE] = cur["stocks"]
    leader = derive_leader_maps(daily, current_codes)

    extra, concept_src = {}, ""
    extra_f = BASE / "stock_extra.json"
    if extra_f.exists():
        raw = json.loads(extra_f.read_text("utf-8"))
        if raw.get("_date", CUR_DATE) == CUR_DATE:
            extra = raw.get("targets", raw)
            concept_src = raw.get("_src", "")
    turnover = {}
    turnover_f = BASE / "turnover_amount.json"
    if turnover_f.exists():
        turnover = json.loads(turnover_f.read_text("utf-8")).get("dates", {})

    current_lb = {s["code"]: s["lb"] for s in cur["stocks"]}
    cur_cards = []
    for stock in sorted(cur["stocks"], key=lambda x: (-x["lb"], x["code"])):
        code = stock["code"]
        ex = extra.get(code) or {}
        turnover_amount = (turnover.get(CUR_DATE) or {}).get(code)
        old_cycles = leader["old_dragons"].get(code, [])
        guide_leaders = enrich_cycle_rows(leader["guides"].get(code, []), extra)
        dragon_seconds = leader["dragon_seconds"].get(code, [])
        rivals = leader["rivals"].get(code, {"wins": [], "losses": []})
        wins = enrich_rival_rows(rivals["wins"], extra, current_lb)
        losses = enrich_rival_rows(rivals["losses"], extra, current_lb)
        cur_cards.append({
            "code": code,
            "name": stock["name"],
            "lb": stock["lb"],
            "side": "cur",
            "industry": ex.get("industry", ""),
            "region": ex.get("region", ""),
            "turnover_amount": turnover_amount,
            "seal_turnover_pct": seal_turnover_pct(stock.get("order_amount"), turnover_amount),
            "first_time": stock.get("first_time") or "",
            "order_amount": stock.get("order_amount"),
            "zbc": stock.get("zbc"),
            "high_days": stock.get("high_days") or ("首板" if stock["lb"] == 1 else f'{stock["lb"]}连板'),
            "tags": (ex.get("concepts") or ex.get("concepts_all") or stock.get("tags") or [])[:2],
            "tag_src": "concept" if (ex.get("concepts") or ex.get("concepts_all")) else "industry",
            "concepts_all": (ex.get("concepts_all") or ex.get("concepts") or []),
            "old_dragon_cycles": old_cycles,
            "guide_leaders": guide_leaders,
            "dragon_second": dragon_seconds,
            "wins": wins, "losses": losses,
            "wins_n": len(wins), "losses_n": len(losses),
        })

    dates = sorted(daily)
    rival_profile_codes = sorted({
        row["code"] for card in cur_cards for kind in ("wins", "losses")
        for row in card[kind]
    })
    # 指引关联的龙头同样需要地域、行业，单独一份供资料脚本补齐
    guide_profile_codes = sorted({
        row["code"] for card in cur_cards for row in card["guide_leaders"]
    })
    out = {
        "cur_date": CUR_DATE,
        "cur_total": cur["total"],
        "cur_cards": cur_cards,
        # 保留空数组兼容概念与资料脚本的现有读取方式；页面上不生成历史对照组
        "his_cards": [],
        "scan": {
            "start": dates[0],
            "end": CUR_DATE,
            "history_end": max(d for d in dates if d < CUR_DATE),
            "days": len(dates),
        },
        "n_bj": sum(1 for s in cur["stocks"] if is_bj(s["code"])),
        "n_tag_fallback": sum(1 for c in cur_cards if c["tag_src"] == "industry"),
        "concept_src": concept_src,
        "max_lb": max(c["lb"] for c in cur_cards),
        "n_old_dragon": sum(bool(c["old_dragon_cycles"]) for c in cur_cards),
        "n_guide": sum(bool(c["guide_leaders"]) for c in cur_cards),
        "n_dragon_second": sum(bool(c["dragon_second"]) for c in cur_cards),
        "leader_cycle_count": leader["leader_cycle_count"],
        "cycle_count": leader["cycle_count"],
        "history_start": HISTORY_START,
        "min_leader_board": leader["min_leader_board"],
        "guide_rule": "first-first same-day>=2 OR cross-board distinct-leaders>=2",
        "rival_rule": "same first-board date; both max_lb>=2; earlier break loses; same-day break draws",
        "rival_profile_codes": rival_profile_codes,
        "guide_profile_codes": guide_profile_codes,
        "n_rival_stock": sum(bool(c["wins"] or c["losses"]) for c in cur_cards),
    }
    (BASE / "section_data.json").write_text(json.dumps(out, ensure_ascii=False), "utf-8")
    print(f'今日 {len(cur_cards)} 只 / 最高 {out["max_lb"]} 板 / 老龙 {out["n_old_dragon"]} / 指引 {out["n_guide"]} / 龙二 {out["n_dragon_second"]}')
    print(f'2024 年以来完整老龙周期 {out["leader_cycle_count"]} 个，历史对照组已移除')
    print(f'同首板输赢：{out["n_rival_stock"]} 只今日股有战绩，涉及 {len(rival_profile_codes)} 只对手')
    print(f'指引关联龙头 {len(guide_profile_codes)} 只，地域行业随资料脚本补齐')
    for card in cur_cards:
        if card["old_dragon_cycles"] or card["guide_leaders"] or card["dragon_second"]:
            print(card["name"],
                  f'老龙周期 {len(card["old_dragon_cycles"])}',
                  f'指引龙头 {len({x["code"] for x in card["guide_leaders"]})} 个',
                  f'龙二跟随 {len(card["dragon_second"])} 个')


if __name__ == "__main__":
    main()
