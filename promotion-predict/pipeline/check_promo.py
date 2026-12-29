#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""晋级推测 HTML 结构/内容自检（仅标准库，不启动浏览器）。

用法：
  python check_promo.py [html] [json]
  python check_promo.py --date 2026-12-28
未给参数时，自动读取 ../examples/ 下日期最新的 晋级推测_*.json 及同名 HTML。

检查点：
- JSON 必填字段、日期先后、结果/个股/日历/外围/推测思路/打分/验证/风险/来源
- HTML 顺序：先结果（#results）→ 再个股（#stocks）→ 最后总结/推测思路（#summary）
- 标题与数据基准日、目标日；推测思路与日历核对存在
- 结果卡与个股卡数量与 JSON 一致；结果名单都有对应个股卡
- 无外部资源依赖（无 script/link/img/iframe/@import/url(http)）；来源链接数 = JSON sources 数
- 外盘权重 outer_weights 合法（美股 > 韩国 > 日本，默认 5:3:2）且页面展示权重条/徽标
- generated_at 含具体时间与时段（盘前/盘中/盘后等）
- 不含个人机器路径；含“不构成投资建议”
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
EXAMPLES = BASE.parent / "examples"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
PROB_RE = re.compile(r"^\d+(-\d+)?%$")
FORBIDDEN = ("C:\\Users\\" + "11690", "C:\\Users\\" + "李力源", "/home/" + "liliyuan")


def die(message):
    print("自检失败：" + message, file=sys.stderr)
    raise SystemExit(1)


def find_defaults():
    files = sorted(EXAMPLES.glob("晋级推测_*.json"))
    if not files:
        die("examples/ 下没有 晋级推测_*.json；请显式传入 html 与 json 路径")
    data_path = files[-1]
    html_path = EXAMPLES / (data_path.stem + ".html")
    return html_path, data_path


def check_json(data_path):
    try:
        data = json.loads(data_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        die("读取 JSON 失败 {}：{}".format(data_path, exc))
    for key in ("target_date", "data_date", "generated_at", "headline", "one_line",
                "ladder", "results", "stocks", "calendar", "market", "outer_weights", "reasoning",
                "scoring", "verify", "risks", "sources", "disclaimer"):
        if key not in data:
            die("JSON 缺少字段：" + key)
    if not DATE_RE.match(str(data["target_date"])) or not DATE_RE.match(str(data["data_date"])):
        die("target_date / data_date 必须是 YYYY-MM-DD")
    if data["target_date"] <= data["data_date"]:
        die("target_date 必须晚于 data_date")
    if not re.search(r"\d{1,2}:\d{2}", str(data["generated_at"])):
        die("generated_at 必须包含具体时间（HH:MM）")
    if not re.search(r"盘前|盘中|盘后|早盘|尾盘|晚间|收盘|午后|午间", str(data["generated_at"])):
        die("generated_at 必须标注时段（盘前/盘中/盘后等）")
    results = data["results"]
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
            if key != "avoid" and not PROB_RE.match(str(item.get("prob", ""))):
                die("results.{}.prob 格式异常：{}".format(key, item.get("name")))
    for stock in data["stocks"]:
        for field in ("group", "name", "code", "prob", "verdict", "logic", "risks"):
            if field not in stock:
                die("stocks 项缺少 {}：{}".format(field, stock.get("name")))
        if not PROB_RE.match(str(stock["prob"])):
            die("stocks.prob 格式异常：{}".format(stock.get("name")))
        if not isinstance(stock["logic"], list) or not stock["logic"]:
            die("stocks.logic 必须是非空数组：" + str(stock.get("name")))
    if len(data["calendar"]) < 1:
        die("calendar 不能为空")
    for item in data["calendar"]:
        for field in ("market", "date", "status", "note"):
            if not item.get(field):
                die("calendar 项缺少 {}".format(field))
    market = data["market"]
    for key in ("us", "jpkr", "herding", "liquidity"):
        block = market.get(key)
        if not isinstance(block, dict):
            die("market.{} 必须是对象".format(key))
        for field in ("date", "headline", "points", "implication"):
            if not block.get(field):
                die("market.{} 缺少 {}".format(key, field))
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
    if not data["reasoning"]:
        die("reasoning 不能为空")
    for step in data["reasoning"]:
        for field in ("step", "title", "points"):
            if not step.get(field):
                die("reasoning 项缺少 {}：{}".format(field, step.get("title")))
    if not data["scoring"]:
        die("scoring 不能为空")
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
    return data


def main():
    parser = argparse.ArgumentParser(description="晋级推测 HTML 结构/内容自检")
    parser.add_argument("html", nargs="?", help="HTML 路径（默认 examples 下最新）")
    parser.add_argument("json", nargs="?", help="JSON 路径（默认 examples 下最新）")
    parser.add_argument("--date", help="按目标日定位 examples/晋级推测_<date>.html 与 .json")
    args = parser.parse_args()

    if args.date:
        data_path = EXAMPLES / "晋级推测_{}.json".format(args.date)
        html_path = EXAMPLES / "晋级推测_{}.html".format(args.date)
    elif args.json or args.html:
        if not args.json:
            die("传入 html 时必须同时传入 json")
        data_path = Path(args.json).expanduser()
        html_path = Path(args.html).expanduser() if args.html else EXAMPLES / (data_path.stem + ".html")
    else:
        html_path, data_path = find_defaults()

    if not data_path.is_file():
        die("找不到 JSON：{}".format(data_path))
    if not html_path.is_file():
        die("找不到 HTML：{}".format(html_path))
    data = check_json(data_path)
    page = html_path.read_text(encoding="utf-8")
    plain = html.unescape(page)
    errors = []

    def need(cond, message):
        if not cond:
            errors.append(message)

    target = data["target_date"]
    data_date = data["data_date"]
    need('<html lang="zh-CN">' in page, '缺少 <html lang="zh-CN">')
    need('name="viewport"' in page, "缺少 viewport meta")
    title_match = re.search(r"<title>(.*?)</title>", page, re.S)
    need(bool(title_match) and "晋级推测" in title_match.group(1) and target in title_match.group(1),
         "title 未包含“晋级推测”与目标日")
    need("数据基准" in page and data_date in page, "页头缺少数据基准日 " + data_date)
    need(target in page, "页头缺少目标日 " + target)
    need("推测思路" in page, "缺少“推测思路”")
    need("日历核对" in page, "缺少“日历核对”")
    for kw in ("美股", "日经", "韩国", "休市", "抱团", "封单", "不构成投资建议"):
        need(kw in page, "缺少必需关键词：" + kw)
    for bad in FORBIDDEN:
        need(bad not in page, "HTML 含个人机器路径")

    # 顺序：结果 → 个股 → 总结（推测思路）
    pos = {}
    for sec in ("results", "stocks", "summary"):
        marker = '<section id="{}">'.format(sec)
        idx = page.find(marker)
        need(idx >= 0, "缺少 section#" + sec)
        pos[sec] = idx
    if all(pos.get(k, -1) >= 0 for k in ("results", "stocks", "summary")):
        need(pos["results"] < pos["stocks"] < pos["summary"], "版式顺序错误：必须 结果 → 个股 → 总结")
        summary_text = page[pos["summary"]:]
        need("推测思路" in summary_text, "“推测思路”必须位于最后的总结区")
    h2_order = []
    for marker in ("一、结果", "二、个股分析", "三、总结 · 推测思路"):
        idx = page.find(marker)
        need(idx >= 0, "缺少二级标题：" + marker)
        h2_order.append(idx)
    if all(i >= 0 for i in h2_order):
        need(h2_order == sorted(h2_order), "三个二级标题顺序错误")

    # 卡片数量与名单覆盖
    stock_cards = len(re.findall(r'<article class="stock-card ', page))
    need(stock_cards == len(data["stocks"]), "个股卡数量 {} != JSON {}".format(stock_cards, len(data["stocks"])))
    res = data["results"]
    pick_total = len(res["core"]) + len(res["secondary"]) + len(res.get("avoid", []))
    pick_cards = len(re.findall(r'<article class="pick-card ', page))
    need(pick_cards == pick_total, "结果卡数量 {} != JSON {}".format(pick_cards, pick_total))
    stock_names = {str(s["name"]) for s in data["stocks"]}
    for key in ("core", "secondary", "avoid"):
        for item in res.get(key, []):
            need(item["name"] in page, "结果名单未出现在 HTML：" + item["name"])
            need(item["name"] in stock_names, "结果名单缺少个股分析卡：" + item["name"])

    # 无外部资源；来源链接数等于 sources
    for pattern, label in (
        (r"<script\b", "<script>"),
        (r"<link\b[^>]*href=", "<link href>"),
        (r"@import", "@import"),
        (r"url\(\s*['\"]?https?://", "url(http)"),
        (r"<img\b", "<img>"),
        (r"<iframe\b", "<iframe>"),
        (r"<video\b", "<video>"),
        (r"<audio\b", "<audio>"),
    ):
        need(not re.search(pattern, page, re.I), "存在外部资源/脚本：" + label)
    hrefs = [html.unescape(h) for h in re.findall(r'<a href="(https?://[^"]+)"', page)]
    src_urls = {s["url"] for s in data["sources"]}
    need(len(hrefs) == len(src_urls), "来源外链数 {} != JSON sources {}".format(len(hrefs), len(src_urls)))
    for url in src_urls:
        need(url in hrefs, "来源链接缺失：" + url)

    # 日历条目核对
    for item in data["calendar"]:
        for field in ("market", "date", "status"):
            need(str(item[field]) in page, "日历缺少 {}：{}".format(field, item[field]))
    for block in data["market"].values():
        need(str(block["date"]) in page, "外围日期未展示：" + str(block["date"]))
        need(str(block["headline"]) in page, "外围标题未展示：" + str(block["headline"]))
    weights = data["outer_weights"]
    need("外盘权重" in plain, "缺少外盘权重口径")
    need("美股 {} > 韩国 {} > 日本 {}".format(weights["us"], weights["kr"], weights["jp"]) in plain,
         "外盘权重条未按 JSON 展示：应为 美股 {us} > 韩国 {kr} > 日本 {jp}".format(**weights))
    need("权重 {}（最高）".format(weights["us"]) in plain, "美股映射卡缺少权重徽标")
    need("韩国 {} / 日本 {}（日本最低）".format(weights["kr"], weights["jp"]) in plain, "日韩映射卡缺少权重徽标")
    if weights.get("note"):
        need(str(weights["note"]) in plain, "外盘权重 note 未展示")

    if errors:
        for e in errors:
            print("  - " + e, file=sys.stderr)
        die("共 {} 项未通过".format(len(errors)))
    print("晋级推测 HTML 结构自检全部通过 ✓")
    print("- 目标日 {} / 数据基准 {}".format(target, data_date))
    print("- 顺序：结果 → 个股分析 → 总结·推测思路")
    print("- 结果卡 {}（核心 {} / 条件 {} / 回避 {}）".format(pick_total, len(res["core"]), len(res["secondary"]), len(res.get("avoid", []))))
    print("- 个股分析卡 {} 只；日历 {} 条；来源 {} 条".format(len(data["stocks"]), len(data["calendar"]), len(data["sources"])))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        die("未预期错误：{}".format(exc))
