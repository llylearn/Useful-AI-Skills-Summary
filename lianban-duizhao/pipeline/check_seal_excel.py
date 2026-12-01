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

from build_seal_excel import DESKTOP, event_text, minute_columns, select_large_leaks, timeline_minute

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent
DATA = BASE / "seal_excel_data"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=dt.date.today().strftime("%Y%m%d"))
    parser.add_argument("--out", default=str(DESKTOP))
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
    desktop = Path(args.out).expanduser().resolve() / filename
    with zipfile.ZipFile(local) as archive:
        assert archive.testzip() is None, "XLSX ZIP结构损坏"
    wb = load_workbook(local, data_only=False)
    assert wb.sheetnames == ["封板时间线", "事件明细", "逐股校验", "口径说明"]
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

    detail = wb["事件明细"]
    assert detail.max_row - 1 == sum(len(x["events"]) for x in records), "事件明细行数不一致"
    detail_codes = {detail.cell(row, 2).value for row in range(2, detail.max_row + 1)}
    expected_detail_codes = {x["code"] for x in records if x["events"]}
    assert detail_codes == expected_detail_codes, "事件明细股票覆盖与事件数据不一致"
    check = wb["逐股校验"]
    assert check.max_row - 1 == len(records), "逐股校验行数不一致"
    assert {check.cell(row, 2).value for row in range(2, check.max_row + 1)} == set(by_code)
    notes = wb["口径说明"]
    notes_text = "\n".join(str(notes.cell(row, 2).value or "") for row in range(1, notes.max_row + 1))
    for phrase in ("未回封", "严格大于10000手", "固定窗口", "约3秒聚合逐笔", "不是交易所委托队列"):
        assert phrase in notes_text, f"口径说明缺少：{phrase}"

    digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    assert desktop.exists() and digest(local) == digest(desktop), "桌面与项目归档hash不一致"
    if args.date == "20261123" and "002771" in by_code:
        anchor = by_code["002771"]
        assert any(e["type"] == "上板" and e["time"] == "09:25:00" for e in anchor["events"]), "真视通09:25锚点异常"
    print(f"Excel验收通过：{len(records)}只，分区 {dict(sorted(actual_groups.items(), reverse=True))}")
    print(f"事件 {sum(event_counts.values())}：{dict(event_counts)}；zbc口径差异 {len(mismatch)} 只")
    print(f"工作表、逐股事件、10分钟最大漏单、分钟矩阵、ZIP结构与双端hash均一致")
    print(f"SHA256 {digest(local)}")


if __name__ == "__main__":
    main()
