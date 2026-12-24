# -*- coding: utf-8 -*-
"""历史组合看板：数据、结构、口径与双端归档自检。"""
import argparse
import datetime as dt
import glob
import hashlib
import json
import os
import re
import sys
from pathlib import Path

import derive

sys.stdout.reconfigure(encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=dt.date.today().strftime("%Y%m%d"))
    ap.add_argument("--out", default=derive.DEFAULT_OUT)
    args = ap.parse_args()
    target = args.date

    em = json.loads(Path(derive.DATA, f"em_{target}.json").read_text(encoding="utf-8"))
    days = []
    for f in sorted(glob.glob(os.path.join(derive.DATA, "day_*.json"))):
        day = json.loads(Path(f).read_text(encoding="utf-8"))
        if day.get("pool") and day["date"] <= target:
            days.append(day)
    recs = {day["date"]: derive.ths_recs(day) for day in days}
    dates = [day["date"] for day in days]
    ind_map = {x.get("c"): x.get("hybk") for x in em.get("pool", []) if x.get("hybk")}
    # 与生成端一致：当前日固定采用东财 lbc，同花顺只提供历史池，且剔除北交所。
    recs[target] = [r for r in derive.em_recs(em)
                    if not str(r["code"]).startswith(("8", "4", "920"))]
    if target not in dates:
        dates.append(target)
        dates.sort()

    result = derive.analyze(recs, dates, target, ind_map)
    result["all_target"] = recs[target]
    em_first_all = sum(int(x.get("lbc") or 1) == 1 for x in em["pool"])
    # 同花顺 HS,GEM2STAR 口径不含北交所；校验首板数时同步剔除，避免覆盖差异被误判为数据错误。
    em_first = sum(
        int(x.get("lbc") or 1) == 1 and not str(x.get("c") or "").startswith(("8", "4", "920"))
        for x in em["pool"]
    )
    em_bj_first = em_first_all - em_first
    assert len(result["target_first"]) == em_first, (
        len(result["target_first"]), em_first
    )

    date_text = "%s-%s-%s" % (target[:4], target[4:6], target[6:])
    title = "历史组合 · %s" % date_text
    expected = derive.render_html(derive.render(result), title)
    out = Path(args.out).expanduser().resolve() / f"历史组合_{date_text}.html"
    archive = Path(derive.BASE) / "output" / out.name
    actual = out.read_text(encoding="utf-8")
    assert actual == expected, "桌面 HTML 与当前缓存重算结果不一致"
    assert actual.count("<table>") == 1 and "<h2>" not in actual
    assert re.findall(r"<th>(.*?)</th>", actual) == [
        "当前首板组合", "历史共同首板日", "同梯队历史龙头", "龙头最高连板"
    ]
    assert "历史结果不是对今天的预测" in actual
    assert not re.search(r"<(?:script|link|img)\b[^>]*(?:src|href)=", actual)
    for label, key in (("主组合", "primary"), ("最近重演", "recent"), ("反例", "counter")):
        if result[key]:
            assert label in actual

    current_first = {r["code"] for r in result["target_first"]}
    for item in result["ov_days"]:
        assert len(item["ov"]) >= 2 and item["ov"] <= current_first
        historical_first = {r["code"] for r in result["first_by_date"][item["date"]]}
        assert item["ov"] <= historical_first
        for win in item["wins"]:
            assert win["start"] == item["date"] and win["max"] >= 4

    assert hashlib.sha256(out.read_bytes()).digest() == hashlib.sha256(archive.read_bytes()).digest()
    rmap = {r["code"]: r for r in result["target_first"]}
    for label, key in (("主组合", "primary"), ("最近重演", "recent"), ("反例", "counter")):
        item = result[key]
        if not item:
            continue
        names = derive.names_of(sorted(item["ov"]), rmap)
        wins = "、".join(f"{w['name']}{w['max']}板" for w in item["wins"]) or "无4板+"
        print(f"{label}: {item['date']} | {names} | {wins}")
    n_rows = actual.count("<tr>") - 1
    print(f"数据自检通过：今日首板 {em_first} 只，组合记录 {n_rows} 条，双端哈希一致。")


if __name__ == "__main__":
    main()
