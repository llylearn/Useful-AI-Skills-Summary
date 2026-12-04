# -*- coding: utf-8 -*-
"""从每日涨停池识别老龙周期与首板/二板指引关系。

只使用源数据 lb。周期从 lb=1 开始；下一交易日 lb 未严格等于前一日
lb+1 即断板，该下一交易日为断板日。龙头周期最高必须达到 5 连板。
"""
from collections import defaultdict

MIN_LEADER_BOARD = 5
FIRST_FIRST = "first_first_same_day"
SELF_SECOND_LEADER_FIRST = "self_second_leader_first"
SELF_FIRST_LEADER_SECOND = "self_first_leader_second"
SECOND_SAME_BREAK = "dragon_second_same_break"
SECOND_CATCH_UP = "dragon_second_catch_up"
RELATION_TEXT = {
    FIRST_FIRST: "本股首板 × 龙头首板（同日多龙）",
    SELF_SECOND_LEADER_FIRST: "本股二板 × 龙头首板",
    SELF_FIRST_LEADER_SECOND: "本股首板 × 龙头二板",
}


def find_cycles(daily):
    """daily: {YYYY-MM-DD: [{code,name,lb}, ...]}，返回含内部 entries 的周期。"""
    dates = sorted(daily)
    maps, market_max = {}, {}
    all_codes = set()
    for date in dates:
        row = {}
        for stock in daily[date]:
            code = str(stock.get("code") or "")
            if not code:
                continue
            try:
                lb = int(stock.get("lb") or 1)
            except (TypeError, ValueError):
                continue
            row[code] = {"code": code, "name": stock.get("name") or code, "lb": lb}
            all_codes.add(code)
        maps[date] = row
        if row:
            market_max[date] = max(s["lb"] for s in row.values())

    cycles = []
    for code in sorted(all_codes):
        active = None
        prev_index = prev_lb = None
        for index, date in enumerate(dates):
            stock = maps[date].get(code)
            lb = stock["lb"] if stock else None
            continues = bool(active is not None and stock is not None
                             and index == prev_index + 1 and lb == prev_lb + 1)
            if active is not None and not continues:
                active["break_date"] = date
                cycles.append(_finish(active))
                active = None
            if stock is not None:
                if active is None:
                    active = {
                        "code": code, "name": stock["name"],
                        "start_date": date if lb == 1 else None,
                        "observed_start": date, "entries": [], "break_date": None,
                    }
                active["entries"].append((date, lb))
                active["name"] = stock["name"] or active["name"]
            prev_index = index if stock is not None else None
            prev_lb = lb
        if active is not None:
            cycles.append(_finish(active))
    return cycles, market_max


def _finish(cycle):
    cycle["last_board_date"] = cycle["entries"][-1][0]
    cycle["max_lb"] = max(lb for _, lb in cycle["entries"])
    return cycle


def second_board_date(cycle):
    return next((d for d, lb in cycle["entries"] if lb == 2), None)


def public_cycle(cycle):
    """弹窗和 JSON 使用的可序列化周期；范围严格为首板日至断板日。"""
    return {
        "code": cycle["code"], "name": cycle["name"],
        "start_date": cycle["start_date"],
        "second_board_date": second_board_date(cycle),
        "last_board_date": cycle["last_board_date"],
        "break_date": cycle["break_date"], "max_lb": cycle["max_lb"],
        "lead_start": cycle["lead_dates"][0], "lead_end": cycle["lead_dates"][-1],
        "lead_days": len(cycle["lead_dates"]),
        "range": f'{cycle["start_date"]} 至 {cycle["break_date"]}',
    }


def guide_row(leader, relation, stock_date):
    row = public_cycle(leader)
    row.update({
        "relation": relation,
        "relation_text": RELATION_TEXT[relation],
        "stock_date": stock_date,
        "leader_date": leader["start_date"] if relation != SELF_FIRST_LEADER_SECOND else second_board_date(leader),
    })
    return row


def follower_span(cycle):
    return {
        "code": cycle["code"], "name": cycle["name"],
        "start_date": cycle["start_date"], "second_board_date": second_board_date(cycle),
        "last_board_date": cycle["last_board_date"], "break_date": cycle["break_date"],
        "max_lb": cycle["max_lb"],
        "range": f'{cycle["start_date"]} 至 {cycle["break_date"] or "至今"}',
    }


def derive_dragon_seconds(cycles, leader_cycles, current_codes=None):
    """识别逐日只低龙头一个身位的龙二。

    本股首板必须等于龙头二板日；龙头二板至末板的每个交易日，本股 lb 均等于
    龙头 lb-1。终点二选一：与龙头同日断板，或在龙头断板日达到龙头最高板数。
    追平时允许本股周期仍在继续，其时间跨度显示为“至今”。
    """
    target_codes = set(current_codes) if current_codes is not None else None
    followers = defaultdict(list)
    for cycle in cycles:
        if not cycle["start_date"]:
            continue
        if target_codes is None or cycle["code"] in target_codes:
            followers[cycle["code"]].append(cycle)

    rows_by_code = defaultdict(list)
    for leader in leader_cycles:
        leader_second = second_board_date(leader)
        leader_height = leader["max_lb"]
        if not leader_second or leader_height < MIN_LEADER_BOARD:
            continue
        for code, candidates in followers.items():
            if code == leader["code"]:
                continue
            for follower in candidates:
                if follower["start_date"] != leader_second:
                    continue
                follower_entries = dict(follower["entries"])
                # 从龙头二板到末板，每天都必须严格低一个身位。
                if any(follower_entries.get(date) != lb - 1
                       for date, lb in leader["entries"] if lb >= 2):
                    continue
                match_type = None
                if (follower["break_date"] == leader["break_date"]
                        and follower["last_board_date"] == leader["last_board_date"]
                        and follower["max_lb"] == leader_height - 1):
                    match_type = SECOND_SAME_BREAK
                elif follower_entries.get(leader["break_date"]) == leader_height:
                    match_type = SECOND_CATCH_UP
                if not match_type:
                    continue
                rows_by_code[code].append({
                    "leader": public_cycle(leader), "follower": follower_span(follower),
                    "match_type": match_type,
                    "match_text": "同日断板" if match_type == SECOND_SAME_BREAK else "追平龙头高度",
                    "catch_up_date": leader["break_date"] if match_type == SECOND_CATCH_UP else None,
                    "leader_second_date": leader_second,
                })
    for rows in rows_by_code.values():
        rows.sort(key=lambda x: (x["leader"]["start_date"], x["leader"]["code"]), reverse=True)
    return dict(rows_by_code)


def derive_rivals(cycles, current_codes=None):
    """按共同首板周期计算已分胜负的对手。

    双方必须从同一个首板日开始，且各自周期最高都至少达到 2 板。
    先断板的一方判负；同日断板（含双方仍未断板）为平局，不计输赢。
    一方仍延续、另一方已经断板时，仍延续的一方判胜。每个共同首板
    周期计一次，因此同一个对手在不同周期重复交手会累计多次。
    """
    target_codes = set(current_codes) if current_codes is not None else None
    by_start = defaultdict(list)
    for cycle in cycles:
        if cycle["start_date"] and cycle["max_lb"] >= 2:
            by_start[cycle["start_date"]].append(cycle)

    rows_by_code = defaultdict(lambda: {"wins": [], "losses": []})
    for start_date, group in by_start.items():
        targets = [c for c in group if target_codes is None or c["code"] in target_codes]
        for own in targets:
            for opponent in group:
                if opponent["code"] == own["code"]:
                    continue
                own_break = own["break_date"]
                opponent_break = opponent["break_date"]
                if own_break == opponent_break:
                    continue
                if own_break is None:
                    result = "wins"
                elif opponent_break is None:
                    result = "losses"
                else:
                    result = "losses" if own_break < opponent_break else "wins"
                rows_by_code[own["code"]][result].append({
                    "code": opponent["code"], "name": opponent["name"],
                    "start_date": start_date,
                    "self_last_board_date": own["last_board_date"],
                    "self_break_date": own_break, "self_max_lb": own["max_lb"],
                    "opponent_last_board_date": opponent["last_board_date"],
                    "opponent_break_date": opponent_break,
                    "opponent_max_lb": opponent["max_lb"],
                })

    for stats in rows_by_code.values():
        for rows in stats.values():
            rows.sort(key=lambda x: (x["start_date"], x["code"]), reverse=True)
    return dict(rows_by_code)


def derive_leader_maps(daily, current_codes=None):
    """返回老龙、指引映射。

    老龙：最高至少 5 板的已断板完整周期中，至少一天 lb 为当日最高（并列也算）。
    指引满足任一规则：
    1. 同一个首板日与至少 2 个不同老龙共同首板，不跨日累计；
    2. 本股二板日与老龙首板日相同，累计至少 2 个不同老龙；
    3. 本股首板日与老龙二板日相同，累计至少 2 个不同老龙。
    三种关系均排除自身，弹窗只保留达到阈值的关系类型及其关联周期。
    """
    target_codes = set(current_codes) if current_codes is not None else None
    cycles, market_max = find_cycles(daily)
    leader_cycles = []
    for cycle in cycles:
        if (not cycle["start_date"] or not cycle["break_date"]
                or cycle["max_lb"] < MIN_LEADER_BOARD):
            continue
        lead_dates = [d for d, lb in cycle["entries"] if market_max.get(d) == lb]
        if lead_dates:
            cycle["lead_dates"] = lead_dates
            leader_cycles.append(cycle)

    old_dragons = defaultdict(list)
    own_cycles = defaultdict(list)
    for cycle in cycles:
        if target_codes is not None and cycle["code"] not in target_codes:
            continue
        if cycle["start_date"]:
            own_cycles[cycle["code"]].append(cycle)
    for cycle in leader_cycles:
        if target_codes is None or cycle["code"] in target_codes:
            old_dragons[cycle["code"]].append(public_cycle(cycle))

    leaders_by_start = defaultdict(list)
    leaders_by_second = defaultdict(list)
    for leader in leader_cycles:
        leaders_by_start[leader["start_date"]].append(leader)
        second = second_board_date(leader)
        if second:
            leaders_by_second[second].append(leader)

    candidates = own_cycles.keys() if target_codes is None else target_codes
    guides = {}
    for code in candidates:
        first_first, self_second, self_first = [], [], []
        own_starts = {c["start_date"] for c in own_cycles.get(code, [])}

        for start_date in own_starts:
            same_day = [x for x in leaders_by_start.get(start_date, []) if x["code"] != code]
            if len({x["code"] for x in same_day}) >= 2:
                first_first.extend(guide_row(x, FIRST_FIRST, start_date) for x in same_day)

        for own in own_cycles.get(code, []):
            for own_date, lb in own["entries"]:
                if lb != 2:
                    continue
                for leader in leaders_by_start.get(own_date, []):
                    if leader["code"] != code:
                        self_second.append(guide_row(leader, SELF_SECOND_LEADER_FIRST, own_date))

        for start_date in own_starts:
            for leader in leaders_by_second.get(start_date, []):
                if leader["code"] != code:
                    self_first.append(guide_row(leader, SELF_FIRST_LEADER_SECOND, start_date))

        rows = list(first_first)
        # “多次”跨板位关系按不同老龙累计；不足 2 个时整类不展示。
        if len({x["code"] for x in self_second}) >= 2:
            rows.extend(self_second)
        if len({x["code"] for x in self_first}) >= 2:
            rows.extend(self_first)
        if rows:
            unique = {}
            for row in rows:
                key = (row["relation"], row["code"], row["start_date"], row["stock_date"])
                unique[key] = row
            rows = sorted(unique.values(),
                          key=lambda x: (x["stock_date"], x["start_date"], x["code"]), reverse=True)
            guides[code] = rows

    for rows in old_dragons.values():
        rows.sort(key=lambda x: x["start_date"], reverse=True)
    return {
        "old_dragons": dict(old_dragons), "guides": guides,
        "dragon_seconds": derive_dragon_seconds(cycles, leader_cycles, target_codes),
        "rivals": derive_rivals(cycles, target_codes),
        "leader_cycle_count": len(leader_cycles), "cycle_count": len(cycles),
        "min_leader_board": MIN_LEADER_BOARD,
    }
