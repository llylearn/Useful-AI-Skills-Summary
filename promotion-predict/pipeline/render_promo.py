#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""晋级推测——把推测数据 JSON 渲染为单文件 HTML。

版式固定为：先给结果（#results）→ 再分析个股（#stocks）→ 最后总结/推测思路（#summary）。
只使用 Python 标准库；输出可离线打开、无外部资源依赖、1440/390 无横向溢出。
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
PIPELINE_DIR = Path(__file__).resolve().parent
DEFAULT_OUT = Path(os.environ.get("DESKTOP_DIR", str(Path.home() / "Desktop" / "临时文件")))

REQUIRED_TOP = [
    "target_date", "data_date", "generated_at", "headline", "one_line",
    "ladder", "results", "stocks", "calendar", "market", "outer_weights", "reasoning",
    "scoring", "verify", "risks", "sources", "disclaimer",
]
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def esc(value):
    return html.escape("" if value is None else str(value), quote=True)


def rich(value):
    """转义后保留换行。"""
    return esc(value).replace("\n", "<br>")


def die(message):
    print("ERROR: " + message, file=sys.stderr)
    raise SystemExit(1)


def validate(data):
    if not isinstance(data, dict):
        die("推测数据必须是 JSON 对象")
    missing = [k for k in REQUIRED_TOP if k not in data]
    if missing:
        die("缺少字段：" + ", ".join(missing))
    for key in ("target_date", "data_date"):
        if not DATE_RE.match(str(data[key])):
            die("{} 必须是 YYYY-MM-DD".format(key))
    if data["target_date"] <= data["data_date"]:
        die("target_date 必须晚于 data_date")
    if not re.search(r"\d{1,2}:\d{2}", str(data["generated_at"])):
        die("generated_at 必须包含具体时间（HH:MM）")
    if not re.search(r"盘前|盘中|盘后|早盘|尾盘|晚间|收盘|午后|午间", str(data["generated_at"])):
        die("generated_at 必须标注时段（盘前/盘中/盘后等）")
    if not isinstance(data["ladder"], dict):
        die("ladder 必须是对象")
    results = data["results"]
    if not isinstance(results, dict):
        die("results 必须是对象")
    for key in ("core", "secondary"):
        if not isinstance(results.get(key), list) or not results[key]:
            die("results.{} 必须是非空数组".format(key))
    if not isinstance(results.get("avoid", []), list):
        die("results.avoid 必须是数组")
    for key in ("core", "secondary", "avoid"):
        for item in results.get(key, []):
            for field in ("name", "code", "reason"):
                if not item.get(field):
                    die("results.{} 缺少 {}：{}".format(key, field, item))
    if not isinstance(data["stocks"], list) or not data["stocks"]:
        die("stocks 必须是非空数组")
    for stock in data["stocks"]:
        for field in ("group", "name", "code", "prob", "verdict", "logic", "risks"):
            if field not in stock:
                die("stocks 项缺少字段 {}：{}".format(field, stock.get("name")))
        if not isinstance(stock["logic"], list) or not stock["logic"]:
            die("stock.logic 必须是非空数组：" + str(stock.get("name")))
    if not isinstance(data["calendar"], list) or not data["calendar"]:
        die("calendar 必须是非空数组")
    for item in data["calendar"]:
        for field in ("market", "date", "status", "note"):
            if not item.get(field):
                die("calendar 项缺少 {}：{}".format(field, item))
    market = data["market"]
    if not isinstance(market, dict):
        die("market 必须是对象")
    for key in ("us", "jpkr", "herding", "liquidity"):
        block = market.get(key)
        if not isinstance(block, dict):
            die("market.{} 必须是对象".format(key))
        for field in ("date", "headline", "points", "implication"):
            if not block.get(field):
                die("market.{} 缺少 {}".format(key, field))
        if not isinstance(block["points"], list):
            die("market.{}.points 必须是数组".format(key))
    weights = data["outer_weights"]
    if not isinstance(weights, dict):
        die("outer_weights 必须是对象：us / kr / jp / note")
    for key in ("us", "kr", "jp"):
        val = weights.get(key)
        if isinstance(val, bool) or not isinstance(val, int) or val <= 0:
            die("outer_weights.{} 必须是正整数".format(key))
    if not (weights["us"] > weights["kr"] > weights["jp"]):
        die("outer_weights 必须满足 美股 > 韩国 > 日本（默认 5 > 3 > 2，日本最低）")
    if (weights["us"], weights["kr"], weights["jp"]) != (5, 3, 2) and not str(weights.get("note", "")).strip():
        die("调整默认外盘权重 5:3:2 时必须在 outer_weights.note 写明理由")
    if not isinstance(data["reasoning"], list) or not data["reasoning"]:
        die("reasoning 必须是非空数组")
    for step in data["reasoning"]:
        for field in ("step", "title", "points"):
            if not step.get(field):
                die("reasoning 项缺少 {}：{}".format(field, step.get("title")))
        if not isinstance(step["points"], list):
            die("reasoning.{} points 必须是数组".format(step.get("step")))
    if not isinstance(data["scoring"], list) or not data["scoring"]:
        die("scoring 必须是非空数组")
    for row in data["scoring"]:
        for field in ("dim", "weight", "desc"):
            if not row.get(field):
                die("scoring 项缺少 {}：{}".format(field, row))
    for key in ("verify", "risks", "sources"):
        if not isinstance(data[key], list) or not data[key]:
            die("{} 必须是非空数组".format(key))
    for src in data["sources"]:
        if not src.get("title") or not src.get("url"):
            die("sources 项缺少 title/url")
    if "不构成投资建议" not in str(data["disclaimer"]):
        die("disclaimer 必须包含“不构成投资建议”")


def prob_width(prob):
    nums = re.findall(r"\d+", str(prob))
    if not nums:
        return 0
    return max(0, min(100, max(int(n) for n in nums)))


def ul(items, cls=""):
    lis = "".join("<li>{}</li>".format(rich(x)) for x in items)
    return '<ul class="{}">{}</ul>'.format(cls, lis)


def metric_grid(metrics):
    if not metrics:
        return ""
    cells = "".join(
        '<div class="metric"><span>{}</span><b>{}</b></div>'.format(esc(m.get("k", "")), rich(m.get("v", "")))
        for m in metrics
    )
    return '<div class="metrics">{}</div>'.format(cells)


def pick_cards(items, cls):
    cards = []
    for it in items:
        prob = it.get("prob", "")
        board = it.get("board", "")
        if not board and it.get("from") and it.get("to"):
            board = "{} → {}".format(it["from"], it["to"])
        bar = ""
        if prob:
            width = prob_width(prob)
            bar = (
                '<div class="prob-row"><span class="prob-label">主观概率</span>'
                '<div class="bar"><i style="width:{}%"></i></div>'
                '<b>{}</b></div>'.format(width, esc(prob))
            )
        board_html = '<span class="badge board">{}</span>'.format(esc(board)) if board else ""
        cards.append(
            '<article class="pick-card {cls}">'
            '<div class="pick-head"><div class="pick-name">{name}<small>{code}</small></div>'
            '{board}{prob}</div>'
            '{bar}<p class="pick-reason">{reason}</p></article>'.format(
                cls=cls, name=esc(it["name"]), code=esc(it["code"]), board=board_html,
                prob='<span class="badge prob">{}</span>'.format(esc(prob)) if prob else "",
                bar=bar, reason=rich(it["reason"]),
            )
        )
    return '<div class="pick-grid">' + "".join(cards) + "</div>"


def stock_card(stock):
    verdict = str(stock.get("verdict", ""))
    tier_cls = "tier-core"
    if "次" in verdict or "条件" in verdict:
        tier_cls = "tier-secondary"
    elif "回避" in verdict or "观察" in verdict:
        tier_cls = "tier-avoid"
    elif "黑马" in verdict or "游资" in verdict:
        tier_cls = "tier-watch"
    board = stock.get("board", "")
    if not board and stock.get("from_board") and stock.get("to_board"):
        board = "{}板 → {}板".format(stock["from_board"], stock["to_board"])
    prob = str(stock.get("prob", ""))
    bar = ""
    if prob:
        bar = (
            '<div class="prob-row"><span class="prob-label">主观概率</span>'
            '<div class="bar"><i style="width:{}%"></i></div>'
            '<b>{}</b></div>'.format(prob_width(prob), esc(prob))
        )
    verdict_badge = '<span class="badge verdict">{}</span>'.format(esc(verdict)) if verdict else ""
    concept = ""
    if stock.get("concept"):
        concept = '<div class="concept">领涨/核心概念：{}</div>'.format(rich(stock["concept"]))
    verify = ""
    if stock.get("verify"):
        verify = '<div class="verify"><b>开盘验证：</b>{}</div>'.format(rich(stock["verify"]))
    return (
        '<article class="stock-card {tier}">'
        '<div class="sc-head"><div class="sc-title"><h4>{name}<small>{code}</small></h4>{concept}</div>'
        '<div class="sc-badges"><span class="badge board">{board}</span>{verdict}</div></div>'
        '{bar}{metrics}'
        '<div class="two-col">'
        '<div class="panel why"><h5>为什么看晋级</h5>{logic}</div>'
        '<div class="panel risk"><h5>风险 / 反证</h5>{risks}</div>'
        '</div>{verify}</article>'
    ).format(
        tier=tier_cls, name=esc(stock["name"]), code=esc(stock["code"]), concept=concept,
        board=esc(board), verdict=verdict_badge, bar=bar,
        metrics=metric_grid(stock.get("metrics", [])),
        logic=ul(stock["logic"], "logic-list"),
        risks=ul(stock.get("risks", []), "risk-list"),
        verify=verify,
    )


def render(data):
    target = data["target_date"]
    target_wd = data.get("target_weekday", "")
    data_date = data["data_date"]
    data_wd = data.get("data_weekday", "")
    ladder = data["ladder"]
    results = data["results"]

    stat_chips = "".join(
        '<span class="chip"><b>{}</b>{}</span>'.format(esc(s.get("value", "")), esc(s.get("label", "")))
        for s in ladder.get("stats", [])
    )

    # 结果区
    result_blocks = [
        '<div class="sub-head"><h3>核心晋级</h3><span>第一梯队 · 最看好</span></div>',
        pick_cards(results["core"], "core"),
        '<div class="sub-head"><h3>条件晋级</h3><span>需竞价/盘口确认，不满足则降级</span></div>',
        pick_cards(results["secondary"], "secondary"),
    ]
    if results.get("avoid"):
        result_blocks += [
            '<div class="sub-head"><h3>回避 / 低概率</h3><span>封板质量、外围或逻辑有明显硬伤</span></div>',
            pick_cards(results["avoid"], "avoid"),
        ]

    # 个股分析：按出现顺序分组
    groups = []
    for stock in data["stocks"]:
        g = str(stock.get("group", "其他"))
        if not groups or groups[-1][0] != g:
            groups.append((g, []))
        groups[-1][1].append(stock)
    stock_blocks = []
    for g, stocks in groups:
        cards = "".join(stock_card(s) for s in stocks)
        stock_blocks.append(
            '<div class="stock-group"><div class="sub-head"><h3>{}</h3><span>{} 只</span></div>{}</div>'.format(
                esc(g), len(stocks), cards
            )
        )
    watch = data.get("watchlist", [])
    watch_html = ""
    if watch:
        rows = "".join(
            '<li><b>{}</b><code>{}</code><span>{}</span></li>'.format(esc(w.get("name")), esc(w.get("code")), rich(w.get("note")))
            for w in watch
        )
        watch_html = (
            '<div class="sub-head"><h3>其他首板观察</h3><span>仅在竞价强、板块延续时小仓观察</span></div>'
            '<ul class="watch-list">{}</ul>'.format(rows)
        )

    # 总结区：外围日历、市场与抱团、推测思路、打分表、验证、风险、来源
    calendar_rows = "".join(
        "<tr><td><b>{}</b></td><td>{}</td><td>{}</td><td>{}</td></tr>".format(
            esc(c["market"]), esc(c["date"]), esc(c["status"]), rich(c["note"])
        )
        for c in data["calendar"]
    )
    market = data["market"]
    outer = data["outer_weights"]
    outer_note = str(outer.get("note") or
                     "美股最高、日本最低；A 股次日题材炒作常模仿外盘热门板块与走势，信号冲突时按权重取舍。")

    def market_card(title, key, cls, weight_badge=""):
        block = market[key]
        pts = ul(block.get("points", []), "market-points")
        badge = '<span class="mc-weight">{}</span>'.format(esc(weight_badge)) if weight_badge else ""
        return (
            '<article class="market-card {cls}"><div class="mc-top"><h4>{title}</h4>'
            '{badge}<span class="mc-date">{date}</span></div><div class="mc-headline">{headline}</div>'
            '{pts}<div class="implication"><b>映射到 A 股：</b>{imp}</div></article>'
        ).format(
            title=esc(title), cls=cls, badge=badge, date=esc(block["date"]), headline=esc(block["headline"]),
            pts=pts, imp=rich(block["implication"]),
        )

    steps = "".join(
        '<article class="step"><div class="step-no">{no}</div><div class="step-body">'
        '<h4>{title}</h4>{points}</div></article>'.format(
            no=esc(step["step"]), title=esc(step["title"]), points=ul(step["points"], "step-points")
        )
        for step in data["reasoning"]
    )
    scoring_rows = "".join(
        "<tr><td><b>{}</b></td><td class=\"weight\">{}</td><td>{}</td></tr>".format(
            esc(r["dim"]), esc(r["weight"]), rich(r["desc"])
        )
        for r in data["scoring"]
    )
    verify_items = "".join("<li>{}</li>".format(rich(x)) for x in data["verify"])
    risk_items = "".join("<li>{}</li>".format(rich(x)) for x in data["risks"])
    source_items = "".join(
        '<li><a href="{url}" target="_blank" rel="noopener noreferrer">{title}</a></li>'.format(
            url=esc(s["url"]), title=esc(s["title"])
        )
        for s in data["sources"]
    )

    title = "晋级推测 · {}{}".format(target, "（{}）".format(target_wd) if target_wd else "")
    head = "".join(
        '<meta name="{}" content="{}">'.format(k, esc(v))
        for k, v in (
            ("description", data["headline"]),
            ("data-date", data_date),
            ("target-date", target),
        )
    )
    return """<!DOCTYPE html>
<html lang="zh-CN">
<head>
{head}
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>
:root{{--bg:#F3F5F8;--card:#FFFFFF;--ink:#1F2937;--mut:#6B7280;--line:#E4E8EE;--soft:#F8FAFC;
  --blue:#2563EB;--blue-bg:#EFF6FF;--blue-line:#BFDBFE;--red:#DC2626;--red-bg:#FEF2F2;--red-line:#FECACA;
  --amber:#B45309;--amber-bg:#FFFBEB;--amber-line:#FDE68A;--slate:#475569;--slate-bg:#F1F5F9;--slate-line:#E2E8F0;
  --green:#047857;--green-bg:#ECFDF5;--green-line:#A7F3D0;}}
*{{box-sizing:border-box}}
html{{scroll-behavior:smooth}}
body{{margin:0;background:var(--bg);color:var(--ink);
  font:14px/1.7 -apple-system,"PingFang SC","Microsoft YaHei","Noto Sans SC",sans-serif;
  -webkit-font-smoothing:antialiased}}
a{{color:var(--blue);text-decoration:none}}
a:hover{{text-decoration:underline}}
h2,h3,h4,h5{{margin:0}}
.wrap{{max-width:1280px;margin:0 auto;padding:22px 22px 40px}}
.hero{{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:26px 28px;margin-bottom:16px;
  box-shadow:0 2px 10px rgba(16,24,40,.04)}}
.eyebrow{{font-size:12px;color:var(--blue);font-weight:800;letter-spacing:.6px;margin-bottom:6px}}
.hero h1{{font-size:28px;letter-spacing:.3px;margin:0 0 8px}}
.hero h1 span{{font-size:15px;font-weight:600;color:var(--mut);margin-left:10px}}
.sub{{color:var(--mut);font-size:12.5px;line-height:1.8;margin:0 0 8px}}
.sub b{{color:var(--ink)}}
.headline{{font-size:16px;font-weight:800;color:#172033;margin:10px 0 12px;line-height:1.6}}
.one-line{{background:var(--blue-bg);border:1px solid var(--blue-line);color:#1E3A8A;border-radius:12px;
  padding:12px 14px;font-size:13px;line-height:1.8;margin:10px 0 0}}
.one-line b{{color:#1D4ED8}}
.chips{{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0 2px}}
.chip{{background:var(--soft);border:1px solid var(--line);border-radius:999px;padding:4px 11px;font-size:11.5px;color:var(--mut)}}
.chip b{{color:var(--ink);font-size:12px;margin-right:5px}}
.toc{{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}}
.toc a{{background:#172033;color:#fff;border-radius:8px;padding:6px 12px;font-size:12px;font-weight:700}}
.toc a:hover{{background:#334155;text-decoration:none}}
.toc a.ghost{{background:var(--card);color:#334155;border:1px solid var(--line)}}
.toc a.ghost:hover{{background:var(--soft)}}
section{{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:22px 24px;margin:14px 0;
  box-shadow:0 2px 10px rgba(16,24,40,.03)}}
section>h2{{font-size:20px;letter-spacing:.2px;display:flex;flex-wrap:wrap;align-items:baseline;gap:8px;margin-bottom:4px}}
section>h2 em{{font-style:normal;font-size:12px;color:var(--mut);font-weight:500}}
.section-lead{{color:var(--mut);font-size:12.5px;line-height:1.8;margin:6px 0 14px}}
.sub-head{{display:flex;flex-wrap:wrap;align-items:baseline;gap:8px;margin:18px 0 9px}}
.sub-head h3{{font-size:15px}}
.sub-head span{{font-size:11.5px;color:var(--mut)}}
.pick-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:10px}}
.pick-card{{border:1px solid var(--line);border-left:4px solid var(--line);border-radius:12px;padding:12px 13px;background:var(--card);min-width:0}}
.pick-card.core{{border-left-color:var(--red);background:linear-gradient(180deg,#FFF7F7,#FFFFFF 58%)}}
.pick-card.secondary{{border-left-color:var(--blue);background:linear-gradient(180deg,#F5F9FF,#FFFFFF 58%)}}
.pick-card.avoid{{border-left-color:#94A3B8;background:var(--soft)}}
.pick-head{{display:flex;flex-wrap:wrap;align-items:center;gap:6px}}
.pick-name{{font-size:15px;font-weight:800;margin-right:auto;line-height:1.4}}
.pick-name small{{font-size:11px;color:var(--mut);font-weight:500;margin-left:6px}}
.pick-reason{{margin:8px 0 0;font-size:12.5px;line-height:1.75;color:#374151}}
.badge{{display:inline-flex;align-items:center;border-radius:999px;padding:2px 9px;font-size:11px;font-weight:700;white-space:nowrap}}
.badge.board{{background:#172033;color:#fff}}
.badge.prob{{background:var(--red-bg);color:var(--red);border:1px solid var(--red-line)}}
.pick-card.secondary .badge.prob{{background:var(--blue-bg);color:var(--blue);border-color:var(--blue-line)}}
.pick-card.avoid .badge.prob{{background:var(--slate-bg);color:var(--slate);border-color:var(--slate-line)}}
.badge.verdict{{background:var(--amber-bg);color:var(--amber);border:1px solid var(--amber-line)}}
.bar{{height:7px;border-radius:999px;background:#EEF2F7;overflow:hidden;flex:1;min-width:60px}}
.bar i{{display:block;height:100%;border-radius:999px;background:linear-gradient(90deg,#F97316,#DC2626)}}
.prob-row{{display:flex;align-items:center;gap:8px;margin:10px 0 2px;font-size:11.5px;color:var(--mut)}}
.prob-row b{{color:var(--red);font-size:13px;min-width:44px;text-align:right}}
.prob-label{{white-space:nowrap}}
.stock-group{{margin-top:6px}}
.stock-card{{border:1px solid var(--line);border-radius:14px;padding:16px 18px;margin:10px 0;background:var(--card);min-width:0}}
.stock-card.tier-core{{border-top:3px solid var(--red)}}
.stock-card.tier-secondary{{border-top:3px solid var(--blue)}}
.stock-card.tier-avoid{{border-top:3px solid #94A3B8;background:var(--soft)}}
.stock-card.tier-watch{{border-top:3px solid #D97706}}
.sc-head{{display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px;align-items:flex-start}}
.sc-title{{min-width:0}}
.sc-title h4{{font-size:17px;letter-spacing:.2px}}
.sc-title h4 small{{font-size:12px;color:var(--mut);font-weight:500;margin-left:7px}}
.concept{{font-size:11.5px;color:var(--mut);margin-top:3px;line-height:1.6}}
.sc-badges{{display:flex;flex-wrap:wrap;gap:6px;justify-content:flex-end}}
.metrics{{display:grid;grid-template-columns:repeat(auto-fit,minmax(108px,1fr));gap:7px;margin:12px 0 4px}}
.metric{{background:var(--soft);border:1px solid var(--line);border-radius:9px;padding:7px 9px;min-width:0}}
.metric span{{display:block;font-size:10.5px;color:var(--mut);line-height:1.5}}
.metric b{{display:block;font-size:12.5px;color:#111827;line-height:1.5;overflow-wrap:anywhere}}
.two-col{{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:10px;margin-top:11px}}
.panel{{border:1px solid var(--line);border-radius:11px;padding:10px 12px;min-width:0}}
.panel h5{{font-size:12px;letter-spacing:.3px;margin-bottom:5px}}
.panel.why{{background:#F8FAFF;border-color:#DBE6F5}}
.panel.why h5{{color:#1D4ED8}}
.panel.risk{{background:#FFFBFB;border-color:#F3DEDE}}
.panel.risk h5{{color:#B91C1C}}
.panel ul{{margin:0;padding-left:17px}}
.panel li{{font-size:12.5px;line-height:1.75;margin:2px 0;overflow-wrap:anywhere}}
.verify{{margin-top:10px;background:#F0FDF4;border:1px solid #BBF7D0;border-radius:10px;padding:9px 11px;font-size:12.5px;line-height:1.75;color:#14532D;overflow-wrap:anywhere}}
.verify b{{color:#047857}}
.watch-list{{list-style:none;margin:0;padding:0;display:grid;gap:7px}}
.watch-list li{{background:var(--soft);border:1px solid var(--line);border-radius:9px;padding:8px 11px;font-size:12.5px;line-height:1.7;display:flex;flex-wrap:wrap;gap:7px;align-items:baseline}}
.watch-list code{{font-family:ui-monospace,Consolas,monospace;font-size:11.5px;color:var(--mut)}}
.watch-list span{{color:#374151;flex:1 1 220px;min-width:0;overflow-wrap:anywhere}}
.lead-box{{background:linear-gradient(180deg,#F5F9FF,#FFFFFF);border:1px solid var(--blue-line);border-radius:12px;padding:13px 15px;margin:8px 0 16px;font-size:13px;line-height:1.85;color:#1E3A8A}}
.lead-box b{{color:#1D4ED8}}
.steps{{display:grid;gap:10px;margin:10px 0 18px}}
.step{{display:flex;gap:12px;border:1px solid var(--line);border-radius:12px;padding:13px 14px;background:var(--card);min-width:0}}
.step-no{{flex:none;width:36px;height:36px;border-radius:10px;background:#172033;color:#fff;font-weight:800;font-size:12px;
  display:flex;align-items:center;justify-content:center}}
.step-body{{min-width:0;flex:1}}
.step-body h4{{font-size:14px;margin-bottom:5px;line-height:1.5}}
.step-points{{margin:0;padding-left:18px}}
.step-points li{{font-size:12.5px;line-height:1.8;margin:3px 0;overflow-wrap:anywhere}}
.table-wrap{{overflow-x:auto;max-width:100%;border:1px solid var(--line);border-radius:11px;margin:8px 0 16px;background:var(--card)}}
.weight-note{{display:flex;flex-wrap:wrap;gap:4px 10px;align-items:baseline;background:var(--blue-bg);border:1px solid var(--blue-line);border-radius:11px;padding:10px 13px;margin:0 0 14px;font-size:12.5px;line-height:1.7;color:#1E3A8A}}
.weight-note b{{color:#1D4ED8;white-space:nowrap}}
.weight-note span{{color:var(--mut);font-size:11.5px;flex:1 1 260px;min-width:0;overflow-wrap:anywhere}}
table{{width:100%;border-collapse:collapse;min-width:680px}}
th{{background:#172033;color:#fff;font-size:11.5px;text-align:left;padding:9px 10px;white-space:nowrap}}
td{{border-top:1px solid var(--line);padding:9px 10px;font-size:12px;line-height:1.7;vertical-align:top;overflow-wrap:anywhere}}
tbody tr:nth-child(even) td{{background:#FAFBFD}}
td.weight{{white-space:nowrap;color:var(--red);font-weight:800}}
.market-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:10px;margin:10px 0 18px}}
.market-card{{border:1px solid var(--line);border-radius:12px;padding:13px 14px;min-width:0}}
.mc-top{{display:flex;flex-wrap:wrap;justify-content:space-between;gap:6px;align-items:baseline}}
.mc-top h4{{font-size:14px}}
.mc-date{{font-size:11px;color:var(--mut);white-space:normal}}
.mc-weight{{background:var(--blue-bg);border:1px solid var(--blue-line);color:#1D4ED8;border-radius:999px;padding:1px 9px;font-size:11px;font-weight:800;white-space:nowrap}}
.mc-headline{{font-size:12.5px;font-weight:700;color:#172033;margin:5px 0 4px;line-height:1.7}}
.market-points{{margin:0;padding-left:17px}}
.market-points li{{font-size:12px;line-height:1.75;margin:2px 0;overflow-wrap:anywhere}}
.implication{{margin-top:8px;background:var(--soft);border-radius:8px;padding:8px 10px;font-size:12px;line-height:1.7;color:#374151;overflow-wrap:anywhere}}
.implication b{{color:#1D4ED8}}
.market-card.us{{border-top:3px solid #6366F1}}
.market-card.jpkr{{border-top:3px solid #0EA5E9}}
.market-card.herding{{border-top:3px solid #F59E0B}}
.market-card.liquidity{{border-top:3px solid #10B981}}
.list-card{{border:1px solid var(--line);border-radius:11px;padding:11px 14px;background:var(--card);margin:8px 0 14px}}
.list-card ul{{margin:0;padding-left:18px}}
.list-card.verify-card{{background:#F0FDF4;border-color:#BBF7D0}}
.list-card.verify-card li{{color:#14532D}}
.list-card.risk-card{{background:#FFFBFB;border-color:#F3DEDE}}
.list-card.risk-card li{{color:#7F1D1D}}
.list-card li{{font-size:12.5px;line-height:1.8;margin:4px 0;overflow-wrap:anywhere}}
.sources{{margin:0;padding-left:18px}}
.sources li{{font-size:12px;line-height:1.85;overflow-wrap:anywhere;word-break:break-word;margin:2px 0}}
.foot{{color:var(--mut);font-size:11.5px;line-height:1.85;margin-top:14px;padding:0 4px}}
.foot b{{color:var(--ink)}}
.anchor-note{{font-size:11px;color:var(--mut);margin-top:2px}}
@media (max-width:720px){{
  .wrap{{padding:12px 12px 28px}}
  .hero{{padding:18px 16px}}
  .hero h1{{font-size:23px}}
  .hero h1 span{{display:block;margin:4px 0 0;font-size:13px}}
  section{{padding:16px 14px;border-radius:14px}}
  section>h2{{font-size:18px}}
  .stock-card{{padding:13px 13px}}
  .metrics{{grid-template-columns:repeat(2,minmax(0,1fr))}}
  .step{{gap:9px;padding:11px 11px}}
  .step-no{{width:32px;height:32px;font-size:11px}}
  .two-col{{grid-template-columns:1fr}}
}}
@media print{{
  body{{background:#fff}}
  .hero,section{{box-shadow:none;break-inside:avoid}}
  .toc{{display:none}}
  .stock-card,.step,.pick-card{{break-inside:avoid}}
}}
</style>
</head>
<body>
<div class="wrap">
<header class="hero">
  <div class="eyebrow">A 股连板天梯 · 盘前推演</div>
  <h1>晋级推测<span>{target}{target_wd_disp}</span></h1>
  <p class="sub">数据基准：<b>{data_date}{data_wd_disp} 收盘</b>（封板时间线 / 字母暗示 / 概念压制 / 历史组合四份文件） · 外围核对至 <b>{generated_at}</b></p>
  <div class="headline">{headline}</div>
  <div class="one-line"><b>一句话结论：</b>{one_line}</div>
  <div class="chips">{stat_chips}</div>
  <nav class="toc" aria-label="页面导航">
    <a href="#results">一、结果</a>
    <a href="#stocks">二、个股分析</a>
    <a href="#summary">三、总结 · 推测思路</a>
    <a class="ghost" href="#calendar">外围日历核对</a>
  </nav>
</header>

<main>
<section id="results">
  <h2>一、结果<em>先给结论：谁最可能晋级，谁默认回避</em></h2>
  <p class="section-lead">按 {data_date} 收盘天梯推演下一 A 股交易日 {target}{target_wd_disp} 的连板晋级：核心 / 条件 / 回避三档。主观概率只用于排序，不是精确预测。</p>
  {results_html}
</section>

<section id="stocks">
  <h2>二、个股分析<em>逐只拆解：封板质量 + 股性 + 逻辑 + 反证 + 开盘验证</em></h2>
  <p class="section-lead">先看硬数据（封单比、封单额、成交额、首封时间、炸板次数），再看板块地位、历史股性与外围适配；每只给出“为什么看晋级”和“风险 / 反证”。</p>
  {stock_blocks_html}
  {watch_html}
</section>

<section id="summary">
  <h2>三、总结 · 推测思路<em>最重要：结论是怎么一步一步推出来的</em></h2>
  <div class="lead-box">{summary_lead}</div>

  <div class="sub-head"><h3>推导链：从四份文件到晋级名单</h3><span>六步</span></div>
  <div class="steps">{steps}</div>

  <div class="sub-head" id="calendar"><h3>外围日历核对：先辨“最新交易日”，再谈走势</h3><span>美股 / 日韩 / 港股 / 流动性</span></div>
  <p class="section-lead">使用本 skill 时，美股、日韩可能不是最新交易日（周末、节假日、提前收市、数据源滞后）。必须先核对实际交易日与开市/休市状态；旧交易日数据要标注日期并降权，不能当成“隔夜/今日最新”。</p>
  <div class="table-wrap"><table>
    <thead><tr><th>市场</th><th>实际日期 / 时段</th><th>状态</th><th>核对说明</th></tr></thead>
    <tbody>{calendar_rows}</tbody>
  </table></div>
  <div class="weight-note"><b>外盘权重：</b>美股 {weight_us} &gt; 韩国 {weight_kr} &gt; 日本 {weight_jp}<span>{outer_note}</span></div>

  <div class="sub-head"><h3>外围映射与抱团行为</h3><span>美股 / 日韩 / 资金抱团 / 流动性</span></div>
  <div class="market-grid">
    {us_card}
    {jpkr_card}
    {herding_card}
    {liquidity_card}
  </div>

  <div class="sub-head"><h3>个股排序规则（打分维度）</h3><span>把“硬数据”与“故事”分开</span></div>
  <p class="section-lead">先硬性剔除（未回封不在天梯、面值退市风险、明显偏离主线且封单极薄），再按下列维度主观打分；封单强度与主线地位权重最高，故事与玄学只做加减分。</p>
  <div class="table-wrap"><table>
    <thead><tr><th>维度</th><th>权重</th><th>看什么</th></tr></thead>
    <tbody>{scoring_rows}</tbody>
  </table></div>

  <div class="sub-head"><h3>开盘验证点</h3><span>09:15–10:00 决定是否执行</span></div>
  <div class="list-card verify-card"><ul>{verify_items}</ul></div>

  <div class="sub-head"><h3>风险与失效条件</h3><span>先想清楚怎么错</span></div>
  <div class="list-card risk-card"><ul>{risk_items}</ul></div>

  <div class="sub-head"><h3>来源</h3><span>公开新闻与盘前资料</span></div>
  <ol class="sources">{source_items}</ol>

  <div class="foot">
    <b>免责声明：</b>{disclaimer}<br>
    文件名：晋级推测_{target}.html · 数据基准 {data_date} · 生成于 {generated_at} · 由 promotion-predict / render_promo.py 生成。
  </div>
</section>
</main>
</div>
</body>
</html>
""".format(
        head=head, title=esc(title), target=esc(target),
        target_wd_disp="（{}）".format(esc(target_wd)) if target_wd else "",
        data_date=esc(data_date),
        data_wd_disp="（{}）".format(esc(data_wd)) if data_wd else "",
        generated_at=esc(data["generated_at"]),
        headline=esc(data["headline"]), one_line=rich(data["one_line"]),
        stat_chips=stat_chips, results_html="".join(result_blocks),
        stock_blocks_html="".join(stock_blocks), watch_html=watch_html,
        summary_lead=rich(data.get("summary_lead") or data["one_line"]),
        steps=steps, calendar_rows=calendar_rows,
        weight_us=esc(outer["us"]), weight_kr=esc(outer["kr"]), weight_jp=esc(outer["jp"]),
        outer_note=esc(outer_note),
        us_card=market_card("美股（最近交易日）", "us", "us", "权重 {}（最高）".format(outer["us"])),
        jpkr_card=market_card("日经 / 韩国（开市或休市）", "jpkr", "jpkr",
                              "韩国 {} / 日本 {}（日本最低）".format(outer["kr"], outer["jp"])),
        herding_card=market_card("A 股抱团行为", "herding", "herding"),
        liquidity_card=market_card("流动性与量能", "liquidity", "liquidity"),
        scoring_rows=scoring_rows, verify_items=verify_items, risk_items=risk_items,
        source_items=source_items, disclaimer=esc(data["disclaimer"]),
    )


def main():
    parser = argparse.ArgumentParser(description="晋级推测 HTML 渲染器：先结果 → 再个股 → 最后总结/推测思路")
    parser.add_argument("--data", default=str(PIPELINE_DIR / "promo_data.json"), help="推测数据 JSON（默认 pipeline/promo_data.json）")
    parser.add_argument("--out", default=None, help="主输出目录；默认 Windows ~/Desktop/临时文件，其它系统 ~/Documents/A/大A/每日复盘/<年>/<N>月/<日>/")
    parser.add_argument("--no-archive", action="store_true", help="不把 HTML 另存到 pipeline/ 留档目录")
    args = parser.parse_args()

    data_path = Path(args.data).expanduser()
    if not data_path.is_file():
        die("找不到数据文件：{}".format(data_path))
    try:
        data = json.loads(data_path.read_text(encoding="utf-8"))
    except ValueError as exc:
        die("JSON 解析失败：{}".format(exc))
    validate(data)

    target = data["target_date"]
    if args.out:
        out_dir = Path(args.out).expanduser()
    elif os.name == "nt":
        out_dir = DEFAULT_OUT
    else:
        y, m, d = [int(x) for x in target.split("-")]
        out_dir = Path.home() / "Documents" / "A" / "大A" / "每日复盘" / str(y) / "{}月".format(m) / str(d)
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / "晋级推测_{}.html".format(target)
    html_text = render(data)
    # 固定 LF：跨 Windows/Unix 与仓库 eol=lf 保持一致，避免 SHA-256 校验不一致
    with dest.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(html_text)
    print("已生成：{}（{} 字符）".format(dest, len(html_text)))
    print("结果 {} / 条件 {} / 回避 {}；个股卡片 {} 只；推测思路 {} 步".format(
        len(data["results"]["core"]), len(data["results"]["secondary"]),
        len(data["results"].get("avoid", [])), len(data["stocks"]), len(data["reasoning"])))
    print("外盘权重：美股 {} > 韩国 {} > 日本 {}（日本最低）".format(
        data["outer_weights"]["us"], data["outer_weights"]["kr"], data["outer_weights"]["jp"]))
    archive_note = "跳过留档（--no-archive）"
    if not args.no_archive:
        archive = PIPELINE_DIR / dest.name
        if archive.resolve() != dest.resolve():
            shutil.copyfile(dest, archive)
            archive_note = "留档：{}".format(archive)
        else:
            archive_note = "留档：与主输出同一文件"
    print(archive_note)
    return 0


if __name__ == "__main__":
    sys.exit(main())
