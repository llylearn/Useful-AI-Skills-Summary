# -*- coding: utf-8 -*-
"""组装单文件 梯队看板_<DATE>.html；只渲染今日梯队及老龙/指引信息。"""
import hashlib
import html
import json
import os
import shutil
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent
WINDOWS = os.name == "nt"
DESKTOP = Path(os.environ.get("DESKTOP_DIR", str(Path.home() / "Desktop" / "临时文件"))).expanduser()
REVIEW_ROOT = Path(os.environ.get("REVIEW_DIR", str(Path.home() / "Documents" / "A" / "大A" / "每日复盘"))).expanduser()


def output_dir_for(date_iso):
    """Windows 平铺到桌面/临时文件；macOS/Linux 归档到 每日复盘/<年>/<N>月/<日>/。"""
    if WINDOWS:
        return DESKTOP
    year, month, day = date_iso.split("-")
    return REVIEW_ROOT / year / f"{int(month)}月" / str(int(day))


def esc(value):
    return html.escape(str(value), quote=True)


def fmt_amt(value):
    if value is None or value == "":
        return "—"
    try:
        value = float(value)
    except (TypeError, ValueError):
        return "—"
    if abs(value) >= 1e8:
        return f"{value / 1e8:.2f}亿"
    if abs(value) >= 1e4:
        return f"{value / 1e4:.0f}万"
    return f"{value:.0f}元"


def fmt_pct(value):
    if value is None or value == "":
        return "—"
    try:
        return f"{float(value):.2f}%"
    except (TypeError, ValueError):
        return "—"


def seal_lines(card):
    return [
        f'封单 {fmt_amt(card.get("order_amount"))}',
        f'成交 {fmt_amt(card.get("turnover_amount"))}',
        f'封单/成交 {fmt_pct(card.get("seal_turnover_pct"))}',
    ]


def board_text(number):
    return "首板" if int(number) <= 1 else f"{number}板"


def card_html(card):
    old_cycles = card.get("old_dragon_cycles") or []
    guides = card.get("guide_leaders") or []
    seconds = card.get("dragon_second") or []
    wins = card.get("wins") or []
    losses = card.get("losses") or []
    classes = ["c-card"]
    if old_cycles:
        classes.append("old-dragon")
    if guides:
        classes.append("guide")
    if seconds:
        classes.append("dragon-second")
    special = ""
    if old_cycles:
        special += (f'<span class="tag tag-old-dragon" title="2024年起曾领跑且最高至少5板；'
                    f'{len(old_cycles)} 个完整老龙周期">老龙</span>')
    if guides:
        n_leaders = len({x["code"] for x in guides})
        special += (f'<span class="tag tag-guide" title="首板/二板关系关联 {n_leaders} 个不同老龙">指引</span>')
    if seconds:
        special += (f'<span class="tag tag-dragon-second" title="逐日低一个身位并同日断板或追平；'
                    f'{len(seconds)} 段跟随周期">龙二</span>')
    # 老龙、指引、龙二始终共用同一行；无标签也保留空行，保证全部卡片尺寸一致。
    special = f'<div class="leader-tags">{special}</div>'
    rival_summary = (
        f'<div class="rival-summary" title="同日首板且双方至少二板，先断板者输；同日断板不计输赢">'
        f'<span class="wl-win">赢 {len(wins)} 次</span><span class="wl-loss">输 {len(losses)} 次</span></div>'
    )
    region = (f'<span class="card-region"><span class="region tag tag-region">{esc(card["region"])}</span></span>'
              if card.get("region") else "")
    concepts = "".join(f'<span class="tag tag-concept">{esc(t)}</span>' for t in card["tags"][:2])
    seal = "".join(f'<span class="seal-line">{esc(line)}</span>' for line in seal_lines(card))
    key = f'cur_{card["code"]}'
    return (
        f'<article class="{" ".join(classes)}" data-key="{key}" data-lb="{card["lb"]}" '
        f'data-old-dragon="{int(bool(old_cycles))}" data-guide="{int(bool(guides))}" '
        f'tabindex="0" role="button" aria-label="{esc(card["name"])} {board_text(card["lb"])}">'
        f'<div class="card-head"><h3 class="name stock-name">{esc(card["name"])}</h3>{region}</div>'
        f'{special}{rival_summary}<div class="seal">{seal}</div><div class="tags">{concepts}</div></article>'
    )


def build_ladder(data):
    cards = data["cur_cards"]
    total = len(cards)
    max_lb = max(c["lb"] for c in cards)
    n_lianban = sum(c["lb"] > 1 for c in cards)
    n_first = total - n_lianban
    n_old = sum(bool(c.get("old_dragon_cycles")) for c in cards)
    n_guide = sum(bool(c.get("guide_leaders")) for c in cards)
    hero = "".join([
        f'<div class="stat up"><b>{total}</b><span>今日涨停</span></div>',
        f'<div class="stat lb"><b>{n_lianban}</b><span>连板晋级</span></div>',
        f'<div class="stat top"><b>{max_lb}</b><span>最高连板</span></div>',
        f'<div class="stat dragon"><b>{n_old}</b><span>老龙</span></div>',
        f'<div class="stat guide"><b>{n_guide}</b><span>指引</span></div>',
    ])
    by_board = {}
    for card in cards:
        by_board.setdefault(card["lb"], []).append(card)
    rows = []
    for board in sorted(by_board, reverse=True):
        group = by_board[board]
        cards_html = "".join(card_html(c) for c in group)
        rows.append(f'''
      <section class="ladder-row" data-board="{board}" data-count="{len(group)}">
        <div class="board-rail"><b>{board_text(board)}</b><span>{len(group)} 只</span></div>
        <div class="c-cards">{cards_html}</div>
      </section>''')
    section = f'''
<section id="view-ladder">
  <div class="l-head">
    <div class="l-kicker">今日梯队 <span>·</span> {data["cur_date"]}</div>
    <h2 class="l-title">连板天梯 <b>{max_lb}</b> 板 <span>{total} 只涨停 · {n_first} 只首板</span></h2>
    <p class="l-sub">仅展示今日封至收盘股票，按连板高度降序排列。老龙与指引从 2024 年以来的完整首板—断板周期识别；点击卡片查看周期及同首板输赢对手。</p>
  </div>
  <div class="legend">
    <span><i class="legend-old">老龙</i>最高至少 5 板且断板前曾领涨</span>
    <span><i class="legend-guide">指引</i>首板/二板多次关联老龙</span>
    <span><i class="legend-second">龙二</i>逐日低一身位并同日断板或追平</span>
    <span><i class="legend-rival">输赢</i>同日首板、双方至少二板，先断板者输</span>
  </div>
  <div class="ladder-list">{"".join(rows)}</div>
</section>'''
    return section, hero


def build_footer(data):
    cs = str(data.get("concept_src") or "")
    if cs.startswith("emweb"):
        concept_note = "东财 F10 所属概念 + 板块当日涨幅同源取数（push2 clist 限流兜底）"
    elif cs.startswith("kpl"):
        concept_note = "开盘啦当日所属概念前二（东财限流兜底，未按涨幅排序）"
    elif cs.startswith("hybk"):
        concept_note = "东财涨停池行业兜底（非领涨概念）"
    else:
        concept_note = "东财概念板块按当日涨幅取前二"
    fallback = (f'；{data["n_tag_fallback"]} 只无东财概念，退回涨停池行业标签'
                if data.get("n_tag_fallback") else "")
    return (
        f'<b>今日范围</b>：东方财富 {data["cur_date"]} 收盘涨停池，共 {data["cur_total"]} 只；'
        f'仅保留今日梯队，不含收盘未回封股票。卡片概念标签取 {concept_note}前二{fallback}；'
        f'弹窗「领涨概念」为东财 F10 所属概念 + 同花顺概念题材 + 大智慧概念板块合并去重后的全量（前二与卡片同口径，其余按今日同概念涨停家数降序，涨幅接口可用时东财概念按当日板块涨幅降序）；'
        f'行业只在弹窗展示，地域、封单额、成交额与封单/成交占比沿用原口径，占比固定两位小数。<br>'
        f'<b>老龙</b>：扫描 {data["scan"]["start"]} 至 {data["cur_date"]}，2024 年以前忽略；'
        f'完整周期从源数据 lb=1 的首板开始，下一交易日 lb 未严格递增 1 即断板，下一交易日为断板日。'
        f'周期最高必须至少 5 连板，且断板前至少一天达到当日全市场最高连板（并列最高也算）才标老龙；'
        f'当前尚未断板的周期不提前标记。弹窗范围为首板日至断板日，并附实际领跑日期与最高板数。<br>'
        f'<b>指引</b>：满足任一规则即标记：①同一首板日至少 2 个不同老龙，不跨日累计；'
        f'②本股二板日与老龙首板日相同，累计至少 2 个不同老龙；③本股首板日与老龙二板日相同，累计至少 2 个不同老龙。'
        f'弹窗标明关系类型、关系日、龙头名称及首板—断板周期。<br>'
        f'<b>龙二</b>：本股首板对应龙头二板，随后逐日严格低一个身位；终点须与龙头同日断板，'
        f'或在龙头断板日追平其最高板数。弹窗给出跟随方式、龙头名称、双方首板—断板跨度及追平日期。<br>'
        f'<b>输赢对手</b>：双方同一交易日首板，且各自周期都至少走到二板；先断板者判输，后断板或仍延续者判赢，'
        f'同日断板为平局不计输赢。每个共同首板周期计一次，同一对手跨周期交手会累计次数；弹窗按对手归组，'
        f'列出名称、地域、行业及交手周期，对手也在今日天梯时标明今日实际板位。'
        f'历史池来自开盘啦，当前日来自东财；北交所历史源未覆盖，不参与老龙/指引/龙二及输赢识别（当前北交所 {data["n_bj"]} 只）。<br>'
        f'本页仅为公开行情数据整理，不构成投资建议。'
    )


def main():
    data = json.loads((BASE / "section_data.json").read_text("utf-8"))
    date = data["cur_date"]
    y, m, day = date.split("-")
    date_cn = f"{int(y)}年{int(m)}月{int(day)}日"
    template = (BASE / "template.html").read_text("utf-8")
    ladder, hero = build_ladder(data)
    detail = {}
    for card in data["cur_cards"]:
        detail[f'cur_{card["code"]}'] = {
            "name": card["name"], "code": card["code"], "lb": card["lb"], "date": date,
            "industry": card.get("industry", ""), "region": card.get("region", ""),
            "first_time": card["first_time"], "order_amount": card["order_amount"],
            "turnover_amount": card.get("turnover_amount"),
            "seal_turnover_pct": card.get("seal_turnover_pct"),
            "zbc": "" if card["zbc"] is None else card["zbc"],
            "high_days": card["high_days"], "tags": card["tags"],
            "concepts_all": card.get("concepts_all") or [],
            "seal_lines": seal_lines(card),
            "old_dragon_cycles": card.get("old_dragon_cycles") or [],
            "guide_leaders": card.get("guide_leaders") or [],
            "dragon_second": card.get("dragon_second") or [],
            "wins": card.get("wins") or [], "losses": card.get("losses") or [],
            "wins_n": card.get("wins_n", len(card.get("wins") or [])),
            "losses_n": card.get("losses_n", len(card.get("losses") or [])),
        }
    replacements = {
        "@@CUR_DATE@@": date, "@@DATE_CN@@": date_cn,
        "@@CUR_TOTAL@@": str(data["cur_total"]), "@@HERO_STATS@@": hero,
        "@@LADDER@@": ladder, "@@FOOTER@@": build_footer(data),
        "@@DETAIL@@": json.dumps(detail, ensure_ascii=False).replace("</", "<\\/"),
    }
    output = template
    for key, value in replacements.items():
        output = output.replace(key, value)
    local = BASE / f"梯队看板_{date}.html"
    local.write_text(output, "utf-8")
    out_dir = output_dir_for(date)
    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / local.name
    shutil.copy2(local, dest)
    digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    assert digest(local) == digest(dest), "归档 hash 不一致"
    print(f"输出 {local}  {digest(local)[:16]}")
    print(f"主输出 {dest}  {digest(dest)[:16]}")
    print("hash 一致 ✓")


if __name__ == "__main__":
    main()
