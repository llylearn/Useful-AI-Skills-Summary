# -*- coding: utf-8 -*-
"""梯队看板 Python 验收：今日卡、标签、周期、封单换算及历史组移除。"""
import html
import json
import math
import re
import sys
from pathlib import Path

from build import seal_lines
from leader_cycles import (FIRST_FIRST, SECOND_CATCH_UP, SECOND_SAME_BREAK,
                           SELF_FIRST_LEADER_SECOND, SELF_SECOND_LEADER_FIRST)

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent


def main():
    data = json.loads((BASE / "section_data.json").read_text("utf-8"))
    cards = data["cur_cards"]
    page = (BASE / f'梯队看板_{data["cur_date"]}.html').read_text("utf-8")
    extra = json.loads((BASE / "stock_extra.json").read_text("utf-8"))
    assert not data.get("his_cards"), "不应再有历史对照卡组"
    assert "<title>梯队看板 ·" in page and "<h1>梯队看板</h1>" in page
    assert 'id="view-ladder"' in page and 'id="view-compare"' not in page
    assert "今日对照" not in page and "共同涨停" not in page
    assert 'class="c-cell his"' not in page and 'id="cCollapseBtn"' not in page
    assert 'class="c-rg-row"' not in page, "地域不得再独占一行"

    n_cards = len(cards)
    assert page.count('<article class="c-card') == n_cards, "卡片数不等于今日涨停数"
    boards = {c["lb"] for c in cards}
    assert page.count('<section class="ladder-row"') == len(boards), "板数分区不完整"
    assert page.count('<div class="stat ') == 5, "hero 统计卡应为 5 张"
    assert page.count('<div class="leader-tags">') == n_cards, "每张卡都必须保留老龙/指引标签行，包括空行"
    assert page.count('<div class="rival-summary"') == n_cards, "每张卡都必须在龙头标签下一行显示输赢次数"
    assert page.count('class="wl-win"') == n_cards and page.count('class="wl-loss"') == n_cards
    assert page.count('class="rival-group wins"') == 1 and page.count('class="rival-group losses"') == 1
    current_lb = {c["code"]: c["lb"] for c in cards}

    old_expected = [c for c in cards if c.get("old_dragon_cycles")]
    guide_expected = [c for c in cards if c.get("guide_leaders")]
    second_expected = [c for c in cards if c.get("dragon_second")]
    assert page.count('class="tag tag-old-dragon"') == len(old_expected), "老龙 tag 数不符"
    assert page.count('class="tag tag-guide"') == len(guide_expected), "指引 tag 数不符"
    assert page.count('class="tag tag-dragon-second"') == len(second_expected), "龙二 tag 数不符"
    assert data["n_old_dragon"] == len(old_expected)
    assert data["n_guide"] == len(guide_expected)
    assert data["n_dragon_second"] == len(second_expected)

    match = re.search(r"const DETAIL = (.*?);\n", page, re.S)
    assert match, "缺少弹窗 DETAIL"
    detail = json.loads(match.group(1))
    assert len(detail) == n_cards

    for card in cards:
        key = f'cur_{card["code"]}'
        assert key in detail, f'{card["name"]} 缺弹窗数据'
        modal = detail[key]
        old = card.get("old_dragon_cycles") or []
        guides = card.get("guide_leaders") or []
        seconds = card.get("dragon_second") or []
        wins = card.get("wins") or []
        losses = card.get("losses") or []
        assert modal["old_dragon_cycles"] == old
        assert modal["guide_leaders"] == guides
        assert modal["dragon_second"] == seconds
        assert modal["wins"] == wins and modal["losses"] == losses
        assert card["wins_n"] == len(wins) == modal["wins_n"]
        assert card["losses_n"] == len(losses) == modal["losses_n"]
        concepts_all = card.get("concepts_all") or []
        assert modal.get("concepts_all") == concepts_all, f'{card["name"]} 弹窗全量概念与 section_data 不一致'
        em_concepts = set((extra.get("targets", {}).get(card["code"]) or {}).get("concepts") or [])
        assert em_concepts <= set(concepts_all), f'{card["name"]} 东财概念未全部并入全量概念'
        if concepts_all:
            assert set(card["tags"][:2]) <= set(concepts_all), f'{card["name"]} 前二概念不在全量概念内'
        else:
            assert card.get("tag_src") == "industry", f'{card["name"]} 无全量概念时应为行业兜底'
        assert len(concepts_all) == len(set(concepts_all)), f'{card["name"]} 全量概念有重复'
        assert all(isinstance(t, str) and t for t in concepts_all), f'{card["name"]} 全量概念含空值'
        summary = (f'<div class="rival-summary" title="同日首板且双方至少二板，先断板者输；同日断板不计输赢">'
                   f'<span class="wl-win">赢 {len(wins)} 次</span>'
                   f'<span class="wl-loss">输 {len(losses)} 次</span></div>')
        assert summary in page, f'{card["name"]} 输赢次数缺失或不符'
        for kind, rows in (("wins", wins), ("losses", losses)):
            seen = set()
            for row in rows:
                assert row["code"] != card["code"] and row["name"]
                assert row["start_date"] >= "2024-01-01"
                assert row["self_max_lb"] >= 2 and row["opponent_max_lb"] >= 2
                assert "region" in row and "industry" in row, f'{card["name"]} 对手缺地域/行业字段'
                assert row["current_lb"] == current_lb.get(row["code"]), f'{card["name"]} 对手今日板位不符'
                own_break, opp_break = row["self_break_date"], row["opponent_break_date"]
                assert own_break != opp_break, "同日断板或双方未断板必须按平局排除"
                if kind == "wins":
                    assert ((own_break is None and opp_break is not None)
                            or (own_break is not None and opp_break is not None and own_break > opp_break)), "赢必须是对手先断板"
                else:
                    assert ((opp_break is None and own_break is not None)
                            or (own_break is not None and opp_break is not None and own_break < opp_break)), "输必须是本股先断板"
                pair = (row["start_date"], row["code"])
                assert pair not in seen, "同一共同首板周期不能重复计同一结果"
                seen.add(pair)
        for period in old:
            assert period["start_date"] >= "2024-01-01", "老龙周期不得使用 2024 年前数据"
            assert period["break_date"] > period["start_date"], "断板日必须晚于首板日"
            assert period["last_board_date"] < period["break_date"]
            assert period["lead_start"] >= period["start_date"]
            assert period["lead_end"] <= period["last_board_date"]
            assert period["max_lb"] >= 5 and period["lead_days"] >= 1, "龙头必须至少 5 连板"
        leader_codes = {p["code"] for p in guides}
        if guides:
            first_first = [p for p in guides if p["relation"] == FIRST_FIRST]
            self_second = [p for p in guides if p["relation"] == SELF_SECOND_LEADER_FIRST]
            self_first = [p for p in guides if p["relation"] == SELF_FIRST_LEADER_SECOND]
            qualified_types = []
            if first_first:
                by_start = {}
                for period in first_first:
                    by_start.setdefault(period["start_date"], set()).add(period["code"])
                qualified_dates = {date for date, codes in by_start.items() if len(codes) >= 2}
                assert qualified_dates, "首板×首板必须同一天至少两个不同龙头"
                assert all(p["start_date"] in qualified_dates for p in first_first)
                qualified_types.append(FIRST_FIRST)
            for relation, rows in ((SELF_SECOND_LEADER_FIRST, self_second),
                                   (SELF_FIRST_LEADER_SECOND, self_first)):
                if rows:
                    assert len({p["code"] for p in rows}) >= 2, f'{relation} 必须累计至少两个不同龙头'
                    qualified_types.append(relation)
            assert qualified_types, f'{card["name"]} 没有符合阈值的指引关系'
            assert card["code"] not in leader_codes, "指引不能关联自己"
        for period in guides:
            assert period["start_date"] >= "2024-01-01"
            assert period["break_date"] > period["start_date"]
            assert period["max_lb"] >= 5, "指引关联的龙头也必须至少 5 连板"
            assert period["name"] and period["range"] and period["relation_text"]
            assert "region" in period and "industry" in period, f'{card["name"]} 指引龙头缺地域/行业字段'
            if period["relation"] == SELF_SECOND_LEADER_FIRST:
                assert period["stock_date"] == period["start_date"] == period["leader_date"]
            elif period["relation"] == SELF_FIRST_LEADER_SECOND:
                assert period["stock_date"] == period["second_board_date"] == period["leader_date"]
            else:
                assert period["stock_date"] == period["start_date"] == period["leader_date"]
        for relation in seconds:
            leader, follower = relation["leader"], relation["follower"]
            assert leader["max_lb"] >= 5 and leader["code"] != follower["code"]
            assert follower["start_date"] == relation["leader_second_date"] == leader["second_board_date"]
            assert follower["name"] == card["name"]
            if relation["match_type"] == SECOND_SAME_BREAK:
                assert follower["break_date"] == leader["break_date"]
                assert follower["last_board_date"] == leader["last_board_date"]
                assert follower["max_lb"] == leader["max_lb"] - 1
            else:
                assert relation["match_type"] == SECOND_CATCH_UP
                assert relation["catch_up_date"] == leader["break_date"]
                assert follower["max_lb"] >= leader["max_lb"]
            assert leader["start_date"] and leader["break_date"] and follower["range"]

        if card.get("region"):
            text = html.escape(str(card["region"]), quote=True)
            name = html.escape(str(card["name"]), quote=True)
            expected_head = (f'<div class="card-head"><h3 class="name stock-name">{name}</h3>'
                             f'<span class="card-region"><span class="region tag tag-region">{text}</span></span></div>')
            assert expected_head in page, f'{card["name"]} 地域未放入名称行右侧容器'
        for tag in card["tags"][:2]:
            text = html.escape(str(tag), quote=True)
            assert f'<span class="tag tag-concept">{text}</span>' in page
        amount, turnover, pct = card.get("order_amount"), card.get("turnover_amount"), card.get("seal_turnover_pct")
        if amount is None or turnover is None:
            assert pct is None
        else:
            expected = float(amount) / float(turnover) * 100
            assert pct is not None and math.isclose(pct, expected, rel_tol=1e-12)
            assert re.search(r"\d+\.\d{2}%$", seal_lines(card)[2])
        for line in seal_lines(card):
            assert f'<span class="seal-line">{html.escape(line, quote=True)}</span>' in page

    if data["cur_date"] == "2026-12-04":
        wx = next(c for c in cards if c["name"] == "万向德农")
        assert any(r["leader"]["name"] == "海鸥住工" for r in wx["dragon_second"]), "万向德农应标记海鸥住工龙二关系"
    anchor = next((c for c in cards if c["code"] == "002368"), None)
    if anchor:
        assert {"网约车", "无人驾驶"} <= set(anchor.get("concepts_all") or []), \
            "太极股份全量概念缺 网约车/无人驾驶"
    assert page.count('class="seal"') == n_cards
    assert page.count('id="m-concept-block"') == 1 and 'id="m-concepts"' in page, "弹窗缺少全量领涨概念区块"
    assert 'id="m-concept-block" hidden' in page, "弹窗领涨概念区块应默认隐藏"
    assert sum(len(c.get("concepts_all") or []) for c in cards) >= sum(len(c["tags"]) for c in cards)
    assert page.count('class="seal-line"') == n_cards * 3
    assert 'class="tag tag-industry"' not in page, "行业只应在弹窗，不应进入卡片"
    assert extra.get("_date") == data["cur_date"], "概念/地域缓存日期不是今日"
    print("Python 层自检全部通过 ✓")
    print(json.dumps({
        "date": data["cur_date"], "cards": n_cards, "boards": len(boards),
        "old_dragon": len(old_expected), "guide": len(guide_expected),
        "dragon_second": len(second_expected),
        "rival_stocks": sum(bool(c.get("wins") or c.get("losses")) for c in cards),
        "wins": sum(len(c.get("wins") or []) for c in cards),
        "losses": sum(len(c.get("losses") or []) for c in cards),
        "rival_opponents": len(data.get("rival_profile_codes") or []),
        "rival_profile_ok": sum(bool(r.get("region") and r.get("industry")) for c in cards for k in ("wins", "losses") for r in c.get(k) or []),
        "rival_current_links": sum(r.get("current_lb") is not None for c in cards for k in ("wins", "losses") for r in c.get(k) or []),
        "guide_leaders": len(data.get("guide_profile_codes") or []),
        "guide_profile_ok": sum(bool(p.get("region") and p.get("industry")) for c in cards for p in c["guide_leaders"]),
        "guide_links_total": sum(len(c["guide_leaders"]) for c in cards),
        "old_cycles": sum(len(c["old_dragon_cycles"]) for c in cards),
        "guide_links": sum(len(c["guide_leaders"]) for c in cards),
        "guide_first_first": sum(any(p["relation"] == FIRST_FIRST for p in c["guide_leaders"]) for c in cards),
        "guide_self_second": sum(any(p["relation"] == SELF_SECOND_LEADER_FIRST for p in c["guide_leaders"]) for c in cards),
        "guide_self_first": sum(any(p["relation"] == SELF_FIRST_LEADER_SECOND for p in c["guide_leaders"]) for c in cards),
        "turnover_ok": sum(c.get("turnover_amount") is not None for c in cards),
        "pct_ok": sum(c.get("seal_turnover_pct") is not None for c in cards),
        "leader_cycle_count": data["leader_cycle_count"],
        "extra_src": extra.get("_src"),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
