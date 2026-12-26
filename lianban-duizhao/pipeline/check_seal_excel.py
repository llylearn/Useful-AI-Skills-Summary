# -*- coding: utf-8 -*-
"""封板时间线 Excel 的事件、矩阵、漏单去重、工作簿与双端归档验收。"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from build_seal_excel import (code_similar_groups, event_text, minute_columns,
                              output_dir_for, select_large_leaks, timeline_minute)

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent
DATA = BASE / "seal_excel_data"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=dt.date.today().strftime("%Y%m%d"))
    parser.add_argument("--out", default=None, help="主输出目录；默认按平台自动分流")
    args = parser.parse_args()
    date_iso = f"{args.date[:4]}-{args.date[4:6]}-{args.date[6:]}"
    payload = json.loads((DATA / f"events_{args.date}.json").read_text("utf-8"))
    records = payload["stocks"]
    by_code = {x["code"]: x for x in records}
    assert len(records) == len(by_code) and records, "股票为空或代码重复"
    pools = payload["pools"]
    assert len(records) == pools["zt"] + pools["zb"] - len(pools["overlap"]), "股票计数与两池并集不一致"

    filename = f"封板时间线_{date_iso}.xlsx"
    local = BASE / filename
    desktop = (Path(args.out).expanduser().resolve() if args.out else output_dir_for(date_iso)) / filename
    with zipfile.ZipFile(local) as archive:
        assert archive.testzip() is None, "XLSX ZIP结构损坏"
    wb = load_workbook(local, data_only=False)
    assert wb.sheetnames == ["封板时间线", "龙头联动", "地域分类", "相似代码", "口径说明"]
    ws = wb["封板时间线"]
    minutes = minute_columns()
    assert ws.freeze_panes == "D5"
    assert ws.max_column == len(minutes) + 3
    actual_minutes = [ws.cell(4, col).value for col in range(4, ws.max_column + 1)]
    assert actual_minutes == minutes, "分钟表头不完整或顺序错误"
    assert timeline_minute("09:33:00") == "09:33"
    assert timeline_minute("09:33:06") == "09:34"
    assert timeline_minute("09:25:00") == "09:25"
    assert timeline_minute("15:00:00") == "15:00"
    assert [ws.cell(4, col).value for col in range(1, 4)] == ["股票名称", "代码", "收盘状态"]
    minute_col = {minute: index + 4 for index, minute in enumerate(minutes)}

    stock_rows = {}
    section_titles = []
    for row in range(5, ws.max_row + 1):
        code = ws.cell(row, 2).value
        if isinstance(code, str) and re.fullmatch(r"\d{6}", code):
            assert code not in stock_rows, f"{code} 在时间线重复"
            stock_rows[code] = row
        elif ws.cell(row, 1).value:
            section_titles.append(str(ws.cell(row, 1).value))
    assert set(stock_rows) == set(by_code), "时间线股票集合与事件数据不一致"

    expected_groups = Counter(x["board"] for x in records)
    actual_groups = Counter()
    for title in section_titles:
        match = re.match(r"(首板|\d+板)区｜(\d+)只", title)
        assert match, f"分区标题格式异常：{title}"
        board = 1 if match.group(1) == "首板" else int(match.group(1)[:-1])
        actual_groups[board] = int(match.group(2))
    assert actual_groups == expected_groups, f"分区股票数不一致：{actual_groups} != {expected_groups}"

    event_counts = Counter()
    mismatch = []
    for code, record in by_code.items():
        row = stock_rows[code]
        expected_name = record["name"] + ("" if record["closed"] else " *")
        assert ws.cell(row, 1).value == expected_name
        assert ws.cell(row, 3).value == record["status"]
        up_events = [e for e in record["events"] if e["type"] == "上板"]
        if record["closed"] or record["first_time"] == "09:25:00":
            assert up_events, f"{code} 缺分钟确认上板"
        if record["first_time"] == "09:25:00":
            assert any(e["time"] == "09:25:00" for e in up_events), f"{code} 缺09:25集合竞价上板"
        for event in up_events + [e for e in record["events"] if e["type"] == "炸板"]:
            if event["source"].endswith("分钟末价格"):
                assert event["time"].endswith(":00"), f"{code} 分钟事件含非整分钟时间"
                assert event["source"] in {"腾讯分时分钟末价格", "同花顺分钟末价格", "东财trends2分钟末价格"}, \
                    f"{code} 未知分钟来源：{event['source']}"
        assert record["stats"]["final_sealed"] == record["closed"], f"{code} 最终状态错误"
        if not record["closed"] and up_events:
            assert any(e["type"] == "炸板" for e in record["events"]), f"{code} 未回封但无炸板事件"
        derived = sum(e["type"] == "炸板" for e in record["events"])
        assert derived == record["stats"]["derived_zbc"]
        assert derived - record["official_zbc"] == record["stats"]["zbc_delta"]
        if record["stats"]["zbc_delta"]:
            mismatch.append(code)

        cell_events = defaultdict(list)
        for event in record["events"]:
            event_counts[event["type"]] += 1
            minute = timeline_minute(event["time"])
            assert minute in minute_col, f"{code} 事件分钟无列：{event}"
            cell = ws.cell(row, minute_col[minute])
            text = event_text(event)
            actual_lines = str(cell.value or "").split("\n")
            if text not in actual_lines:
                assert text == "漏单" and ({"上板", "炸板"} & set(actual_lines)), \
                    f"{code} {text} 未按规则写入时间线"
            cell_events[minute].append(text)
            if event["type"] == "漏单":
                assert event["volume"] > 10000, f"{code} 漏单未严格超过10000手"
        for minute, texts in cell_events.items():
            expected_actions = list(dict.fromkeys(texts))
            if {"上板", "炸板"} & set(expected_actions):
                expected_actions = [x for x in expected_actions if x != "漏单"]
            actual_actions = str(ws.cell(row, minute_col[minute]).value or "").split("\n")
            assert actual_actions == expected_actions, f"{code} {minute} 动作去重或顺序错误"
            assert all(x in {"上板", "炸板", "漏单"} for x in actual_actions), \
                f"{code} {minute} 单元格含动作以外内容：{actual_actions}"

        selected = [{"time": e["time"], "volume": e["volume"], "window": e["window"]}
                    for e in record["events"] if e["type"] == "漏单"]
        expected_selected = select_large_leaks(record["leak_candidates"])
        assert selected == expected_selected, f"{code} 10分钟最大漏单去重错误"
        assert len({x["window"] for x in selected}) == len(selected), f"{code} 同窗口有多个漏单"
        assert len(record["leak_candidates"]) == record["stats"]["leak_candidates"]
        assert len(selected) == record["stats"]["selected_leaks"]
        up_minutes = {e["time"][:5] for e in up_events}
        for leak in selected:
            assert timeline_minute(leak["time"]) not in up_minutes, f"{code} 漏单与上板同分钟"

    # 2026-11-23 东方海洋专项锚点；其他交易日不套用当日分时。
    if args.date == "20261123" and "002086" in stock_rows:
        row = stock_rows["002086"]
        assert not ws.cell(row, minute_col["09:32"]).value, "东方海洋09:32分钟末未涨停，不应有动作"
        assert not ws.cell(row, minute_col["09:33"]).value, "东方海洋09:33分钟末未涨停，不应有动作"
        actions_0934 = str(ws.cell(row, minute_col["09:34"]).value or "").split("\n")
        assert "上板" in actions_0934, "东方海洋09:34分钟末涨停，缺上板"
        assert "炸板" not in actions_0934, "东方海洋09:34分钟末仍涨停，不应炸板"
        assert "漏单" not in actions_0934, "东方海洋09:34为上板分钟，不应同时出现漏单"
        record = by_code["002086"]
        first_up = min(e["time"] for e in record["events"] if e["type"] == "上板")
        assert first_up == "09:34:00", f"东方海洋首次分钟确认上板应为09:34，实为{first_up}"

    # 龙头联动第二张表：标题、三段结构、龙头/老龙/历史高标名单与事件数据一致。
    linkage = payload.get("linkage") or {}
    lk = wb["龙头联动"]
    assert str(lk.cell(1, 1).value or "") == f"龙头联动｜{date_iso}", "龙头联动标题异常"
    lk_text = "\n".join(str(lk.cell(row, col).value or "")
                        for row in range(1, lk.max_row + 1) for col in range(1, 6))
    for phrase in ("一、今日龙头（最高板）", "二、老龙（2 只）", "三、最近历史高标",
                   "距锚点(分)", "骤拉", "备查", "翻绿", "跌停"):
        assert phrase in lk_text, f"龙头联动缺少：{phrase}"
    top_names = [n for n in (linkage.get("top") or "").split("、") if n]
    assert top_names, "事件数据缺今日龙头名单"
    expected_boards = {x["board"] for x in records}
    max_board = max(expected_boards)
    assert all(n in lk_text for n in top_names), "龙头联动缺今日龙头名称"
    assert {x["name"] for x in records if x["board"] == max_board} == set(top_names), \
        "龙头联动今日龙头与最高板集合不一致"
    for dragon_code, dragon_name in (("002242", "九阳股份"), ("002086", "东方海洋")):
        assert dragon_code in lk_text and dragon_name in lk_text, f"龙头联动缺老龙 {dragon_name}"
        assert dragon_name in (linkage.get("dragons") or ""), f"事件数据缺老龙 {dragon_name}"
    if linkage.get("hist"):
        assert linkage["hist"] in lk_text, "龙头联动缺历史高标名称"
    header_rows = 0
    for row in range(1, lk.max_row + 1):
        if [lk.cell(row, col).value for col in range(1, 5)] in (
                ["时间", "股票", "板位", "类型 / 后续"], ["时间", "股票", "板位", "动作"]):
            header_rows += 1
            for r2 in range(row + 1, lk.max_row + 1):
                val = lk.cell(r2, 5).value
                if val is None or str(lk.cell(r2, 4).value or "").startswith(("窗口", "炸板")):
                    break
                if isinstance(val, (int, float)):
                    assert 0 <= val <= 2, f"联动表距锚点越界：{val}"
    assert header_rows == linkage.get("tables", 0), \
        f"联动表张数与事件数据不一致：{header_rows} != {linkage.get('tables')}"

    # 地域分类第三张表：顶行省份、连板降序蓝色间隔行、每股恰好出现一次。
    rg = wb["地域分类"]
    assert rg.freeze_panes == "B2", "地域分类冻结窗格应为 B2"
    assert rg.cell(1, 1).value == "连板＼地域", "地域分类 A1 表头异常"
    provs = [rg.cell(1, col).value for col in range(2, rg.max_column + 1)]
    assert provs and len(provs) == len(set(provs)) and all(provs), "地域分类省份列重复或为空"
    expected_regions = {x.get("region") or "未知" for x in records}
    assert set(provs) == expected_regions, \
        f"地域分类省份集合与事件数据不一致：{set(provs)} != {expected_regions}"
    levels, seen = [], []
    current_board = None
    for row in range(2, rg.max_row + 1):
        a = rg.cell(row, 1).value
        if isinstance(a, str) and re.fullmatch(r"(首板|\d+板)", a):
            current_board = 1 if a == "首板" else int(a[:-1])
            levels.append(current_board)
            for col in range(1, rg.max_column + 1):
                fill = rg.cell(row, col).fill
                assert fill is not None and str(fill.fgColor.rgb or "").endswith("4472C4"), \
                    f"地域分类第{row}行应为整行蓝色间隔行"
        else:
            assert current_board is not None, f"地域分类第{row}行数据行之前缺蓝色间隔行"
            for col in range(2, rg.max_column + 1):
                text = str(rg.cell(row, col).value or "")
                for name in [x.strip() for x in text.split("\n") if x.strip()]:
                    seen.append((name.rstrip(" *"), provs[col - 2], current_board))
    expected_levels = sorted({x["board"] for x in records}, reverse=True)
    assert levels == expected_levels, \
        f"地域分类连板层级不一致：{levels} != {expected_levels}"
    assert len(seen) == len(records), f"地域分类股票数不一致：{len(seen)} != {len(records)}"
    rec_by_name = {x["name"]: x for x in records}
    for name, prov, board in seen:
        rec = rec_by_name.get(name)
        assert rec, f"地域分类出现未知股票：{name}"
        assert (rec.get("region") or "未知") == prov, f"{name} 地域分类省份错误：{prov}"
        assert rec["board"] == board, f"{name} 地域分类板位错误：{board}"

    # 相似代码 第四张表：第 1 行为相似代码列（后三位数字排序后的三位数），
    # 连板层级中蓝色行隔开、不同列用蓝色列隔开；只列 ≥2 只的相似代码，只含封至收盘。
    cs = wb["相似代码"]
    assert cs.freeze_panes == "B2", "相似代码表冻结窗格应为 B2"
    assert cs.cell(1, 1).value == "连板＼相似代码", "相似代码表 A1 表头异常"
    groups = code_similar_groups(records)
    expect_keys = [key for key, _ in groups]
    cols, keys = [], []
    for col in range(2, cs.max_column + 1):
        value = cs.cell(1, col).value
        if value:
            cols.append(col)
            keys.append(str(value))
    assert keys == expect_keys, f"相似代码列与口径不一致：{keys} != {expect_keys}"
    assert cols == [2 + 2 * i for i in range(len(keys))] and cs.max_column == 2 * len(keys), \
        "相似代码表列结构异常（应为数据列与蓝色分隔列交替）"
    sep_cols = [c + 1 for c in cols[:-1]]
    for col in sep_cols:
        assert not cs.cell(1, col).value, "相似代码表分隔列不应有表头"
    expect_at = {}
    for key, members in groups:
        for board in {x["board"] for x in members}:
            expect_at[(key, board)] = [x["name"] for x in sorted(
                (m for m in members if m["board"] == board), key=lambda x: x["code"])]
    levels, seen, current = [], [], None
    for row in range(2, cs.max_row + 1):
        a = cs.cell(row, 1).value
        if isinstance(a, str) and re.fullmatch(r"(首板|\d+板)", a):
            current = 1 if a == "首板" else int(a[:-1])
            levels.append(current)
            for col in range(1, cs.max_column + 1):
                assert str(cs.cell(row, col).fill.fgColor.rgb or "").endswith("4472C4"), \
                    f"相似代码第{row}行应为整行中蓝色间隔行"
            continue
        if isinstance(a, str) and re.fullmatch(r"\d+只", a):
            assert current is not None, f"相似代码第{row}行数据前缺中蓝色间隔行"
            count = 0
            for col, key in zip(cols, keys):
                names = [x.strip() for x in str(cs.cell(row, col).value or "").split("\n") if x.strip()]
                count += len(names)
                assert names == expect_at.get((key, current), []), \
                    f"相似代码第{row}行 {key} 列名单异常：{names}"
                seen.extend((name, key, current) for name in names)
            for col in sep_cols:
                assert str(cs.cell(row, col).fill.fgColor.rgb or "").endswith("4472C4"), \
                    f"相似代码第{row}行蓝色分隔列异常"
            assert a == f"{count}只", f"相似代码第{row}行只数不一致：{a} != {count}只"
    assert levels == sorted({x["board"] for _, members in groups for x in members}, reverse=True), \
        f"相似代码连板层级不一致：{levels}"
    assert len(seen) == sum(len(m) for _, m in groups), \
        f"相似代码表股票数不一致：{len(seen)} != {sum(len(m) for _, m in groups)}"
    assert len({x[0] for x in seen}) == len(seen), "相似代码表出现重复股票"
    for name, key, board in seen:
        rec = rec_by_name.get(name)
        assert rec and rec["closed"], f"相似代码表出现未回封或未知股票：{name}"
        assert rec["board"] == board, f"{name} 相似代码表板位错误：{board}"
        assert "".join(sorted(rec["code"][-3:])) == key, f"{name} 相似代码列错误：{key}"

    notes = wb["口径说明"]
    notes_text = "\n".join(str(notes.cell(row, 2).value or "") for row in range(1, notes.max_row + 1))
    for phrase in ("未回封", "严格大于10000手", "固定窗口", "约3秒聚合逐笔", "不是交易所委托队列",
                   "龙头联动", "翻绿", "跌停", "地域", "省级", "排序后的三位数"):
        assert phrase in notes_text, f"口径说明缺少：{phrase}"

    digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    assert desktop.exists() and digest(local) == digest(desktop), "桌面与项目归档hash不一致"
    if args.date == "20261123" and "002771" in by_code:
        anchor = by_code["002771"]
        assert any(e["type"] == "上板" and e["time"] == "09:25:00" for e in anchor["events"]), "真视通09:25锚点异常"
    print(f"Excel验收通过：{len(records)}只，分区 {dict(sorted(actual_groups.items(), reverse=True))}")
    print(f"事件 {sum(event_counts.values())}：{dict(event_counts)}；zbc口径差异 {len(mismatch)} 只")
    print(f"龙头联动：今日龙头 {linkage.get('top')}｜联动表 {linkage.get('tables')} 张｜"
          f"老龙 {linkage.get('dragons')}｜历史高标 {linkage.get('hist')} 翻红 {linkage.get('anchor')}")
    print(f"相似代码：{len(groups)} 列（覆盖 {sum(len(m) for _, m in groups)} 只封至收盘涨停股），"
          f"连板层级 {levels}")
    print(f"工作表、逐股事件、10分钟最大漏单、分钟矩阵、龙头联动、地域分类、相似代码、ZIP结构与双端hash均一致")
    print(f"SHA256 {digest(local)}")


if __name__ == "__main__":
    main()
