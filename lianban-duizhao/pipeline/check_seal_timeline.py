# -*- coding: utf-8 -*-
"""最后封板时间表格的数据、归档与 Chrome 桌面/手机验收。"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import websocket
from browser_check import CHROME, ev, set_width
from build_seal_timeline import output_dir_for

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent
PORT = 9224


def main():
    pool = json.loads((BASE / "current_pool.json").read_text("utf-8"))
    stocks = pool["stocks"]
    filename = f"封板时间线_{pool['date']}.html"
    page_path = BASE / filename
    page = page_path.read_text("utf-8")
    expected = sorted(stocks, key=lambda s: (s["last_time"], -s["lb"], s["code"]))

    assert stocks and all(re.fullmatch(r"\d{2}:\d{2}:\d{2}", s.get("last_time") or "") for s in stocks)
    assert all("09:25:00" <= s["last_time"] <= "15:00:00" for s in stocks), "最后封板时间超出交易时段"
    for s in stocks:
        assert s.get("zbc") is not None, f"{s['name']} 炸板次数缺失"
        assert s["last_time"][:5] >= s["first_time"], f"{s['name']} 最后封板早于首次封板"
        if s["zbc"] == 0:
            assert s["last_time"][:5] == s["first_time"], f"{s['name']} 未炸板但首封与最后封板不一致"

    rows = re.findall(r'<tr class="stock-row" data-code="(\d+)" data-last="(\d{2}:\d{2}:\d{2})"', page)
    expected_rows = [(s["code"], s["last_time"]) for s in expected]
    assert rows == expected_rows, "表格股票、最后封板时间或排序与收盘涨停池不一致"
    assert page.count("<table>") == 1, "页面应只有一张表"
    assert len(re.findall(r"<th(?:\s[^>]*)?>", page)) == 9, "表格应为九列"
    assert "最后封板时间" in page and "此后未再炸板并封至收盘" in page
    assert "按今日涨停股的首次封板时间升序" not in page, "仍残留首封时间线旧口径"
    assert not re.search(r'<(?:script|img|link)[^>]+(?:src|href)=["\']https?://', page), "存在外部依赖"
    digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    desktop = output_dir_for(pool["date"]) / filename
    assert desktop.exists() and digest(page_path) == digest(desktop), "桌面与项目归档不一致"
    print(f"Python 自检通过：{len(stocks)} 只，最后封板时间逐行一致、升序，双端哈希一致")

    if not CHROME:
        raise SystemExit("未找到 Chrome，请设置 CHROME_BIN")
    cdp_dir = BASE / ".chrome-cdp-timeline"
    shutil.rmtree(cdp_dir, ignore_errors=True)
    cmd = [CHROME, "--headless=new", "--disable-gpu", f"--remote-debugging-port={PORT}",
           "--remote-allow-origins=*", "--user-data-dir=" + str(cdp_dir), "--no-first-run", "about:blank"]
    if os.environ.get("CHROME_NO_SANDBOX") == "1":
        cmd.insert(1, "--no-sandbox")
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ws = None
    try:
        target = None
        url = page_path.as_uri()
        for _ in range(40):
            try:
                req = urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?{url}", method="PUT")
                target = json.loads(urllib.request.urlopen(req, timeout=2).read())
                break
            except Exception:
                time.sleep(0.5)
        if not target:
            raise RuntimeError("CDP 连接失败")
        ws = websocket.create_connection(target["webSocketDebuggerUrl"], timeout=20)
        time.sleep(1.5)
        for width in (1440, 390):
            set_width(ws, width)
            time.sleep(0.5)
            sw, iw = ev(ws, "document.body.scrollWidth"), ev(ws, "window.innerWidth")
            assert sw <= iw, f"{width}px 横向溢出：{sw}>{iw}"
            assert ev(ws, "document.querySelectorAll('.stock-row').length") == len(stocks)
            assert ev(ws, "document.querySelectorAll('table').length") == 1
            assert ev(ws, "document.querySelectorAll('thead th').length") == 9
            assert ev(ws, "document.querySelectorAll('.last-time').length") == len(stocks)
            print(f"{width}px：body 无横向溢出，单表九列，{len(stocks)} 行完整")

        n_clean = sum(s["zbc"] == 0 for s in stocks)
        n_first = sum(s["lb"] == 1 for s in stocks)
        for mode, count in (("clean", n_clean), ("reseal", len(stocks) - n_clean),
                            ("first", n_first), ("lianban", len(stocks) - n_first)):
            ev(ws, f"document.querySelector('[data-filter={mode}]').click()")
            visible = ev(ws, "document.querySelectorAll('.stock-row:not([hidden])').length")
            assert visible == count, f"{mode} 筛选 {visible} != {count}"
        ev(ws, "document.querySelector('[data-filter=all]').click()")
        name = stocks[0]["name"]
        expected_search = sum(name in s["name"] for s in stocks)
        ev(ws, f"(()=>{{const e=document.getElementById('search');e.value={json.dumps(name, ensure_ascii=False)};e.dispatchEvent(new Event('input'));return true}})()")
        assert ev(ws, "document.querySelectorAll('.stock-row:not([hidden])').length") == expected_search
        ev(ws, "(()=>{const e=document.getElementById('search');e.value='';e.dispatchEvent(new Event('input'));return true})()")
        assert ev(ws, "document.querySelectorAll('.stock-row:not([hidden])').length") == len(stocks)
        print(f"筛选与搜索通过：一封到底 {n_clean}，炸板回封 {len(stocks)-n_clean}，首板 {n_first}，连板 {len(stocks)-n_first}")
        ws.close()
        ws = None
    finally:
        if ws:
            ws.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        shutil.rmtree(cdp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
