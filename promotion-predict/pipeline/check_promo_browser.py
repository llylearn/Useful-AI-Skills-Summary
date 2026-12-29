#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""晋级推测浏览器层自检（headless Chrome + CDP）。

用法：
  python check_promo_browser.py [html] [json]
  python check_promo_browser.py --date 2026-12-28
未给参数时读取 ../examples/ 下最新的晋级推测_*.json 与同名 HTML。

检查：
- 1440 / 390 无横向溢出
- 版式顺序：结果区（#results）在个股区（#stocks）之前，个股区在总结区（#summary）之前
- 结果卡 / 个股卡数量与 JSON 一致；导航锚点全部存在
- 无外部资源；来源链接数量与 JSON 一致
- 外盘权重条与美股/日韩权重徽标存在且与 JSON outer_weights 一致
- 页面可离线加载（file://）
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
EXAMPLES = BASE.parent / "examples"
CHROME = (os.environ.get("CHROME_BIN")
          or shutil.which("google-chrome") or shutil.which("google-chrome-stable")
          or shutil.which("chromium") or shutil.which("chrome")
          or (r"C:\Program Files\Google\Chrome\Application\chrome.exe"
              if Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe").exists() else None))
PORT = 9228

import websocket  # noqa: E402  （仅在浏览器验收时需要）

mid = [0]


def ev(ws, expr):
    mid[0] += 1
    ws.send(json.dumps({"id": mid[0], "method": "Runtime.evaluate",
                        "params": {"expression": expr, "returnByValue": True}}))
    while True:
        m = json.loads(ws.recv())
        if m.get("id") == mid[0]:
            if m.get("result", {}).get("exceptionDetails"):
                raise AssertionError("JS 异常: " + json.dumps(m["result"]["exceptionDetails"], ensure_ascii=False)[:300])
            return m.get("result", {}).get("result", {}).get("value")


def set_width(ws, w):
    mid[0] += 1
    ws.send(json.dumps({"id": mid[0], "method": "Emulation.setDeviceMetricsOverride",
                        "params": {"width": w, "height": 900, "deviceScaleFactor": 1, "mobile": w < 500}}))
    while True:
        m = json.loads(ws.recv())
        if m.get("id") == mid[0]:
            return


def locate(args):
    if args.date:
        data_path = EXAMPLES / "晋级推测_{}.json".format(args.date)
        html_path = EXAMPLES / "晋级推测_{}.html".format(args.date)
        return html_path, data_path
    if args.html:
        html_path = Path(args.html).expanduser()
        data_path = Path(args.json).expanduser() if args.json else EXAMPLES / (html_path.stem + ".json")
        return html_path, data_path
    files = sorted(EXAMPLES.glob("晋级推测_*.json"))
    if not files:
        raise SystemExit("examples/ 下没有 晋级推测_*.json")
    data_path = files[-1]
    return EXAMPLES / (data_path.stem + ".html"), data_path


def main():
    parser = argparse.ArgumentParser(description="晋级推测浏览器层自检（headless Chrome + CDP）")
    parser.add_argument("html", nargs="?")
    parser.add_argument("json", nargs="?")
    parser.add_argument("--date")
    args = parser.parse_args()
    page, data_path = locate(args)
    if not page.is_file():
        raise SystemExit("缺少页面：{}".format(page))
    if not data_path.is_file():
        raise SystemExit("缺少数据：{}".format(data_path))
    if not CHROME:
        raise SystemExit("未找到 Chrome；请设置 CHROME_BIN")
    data = json.loads(data_path.read_text(encoding="utf-8"))
    url = page.resolve().as_uri()
    cdp_dir = tempfile.mkdtemp(prefix="promo-cdp-")
    cmd = [CHROME, "--headless=new", "--disable-gpu",
           "--remote-debugging-port={}".format(PORT), "--remote-allow-origins=*",
           "--user-data-dir=" + cdp_dir, "--no-first-run", "about:blank"]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        target = None
        for _ in range(40):
            try:
                req = urllib.request.Request("http://127.0.0.1:{}/json/new?{}".format(PORT, url), method="PUT")
                target = json.loads(urllib.request.urlopen(req, timeout=2).read())
                break
            except Exception:
                time.sleep(0.35)
        if not target:
            raise SystemExit("CDP 未就绪")
        ws = websocket.create_connection(target["webSocketDebuggerUrl"], timeout=25, origin="http://127.0.0.1")
        mid[0] += 1
        ws.send(json.dumps({"id": mid[0], "method": "Page.enable"}))
        while True:
            m = json.loads(ws.recv())
            if m.get("id") == mid[0]:
                break
        mid[0] += 1
        ws.send(json.dumps({"id": mid[0], "method": "Page.navigate", "params": {"url": url}}))
        for _ in range(60):
            if ev(ws, "document.readyState") == "complete":
                break
            time.sleep(0.2)
        time.sleep(0.5)

        info = ev(ws, """(() => {
          const ids = ['results','stocks','summary'];
          const tops = ids.map(id => { const el = document.getElementById(id);
            return el ? el.getBoundingClientRect().top + window.scrollY : -1; });
          const navOk = [...document.querySelectorAll('nav.toc a[href^="#"]')]
            .every(a => document.querySelector(a.getAttribute('href')));
          return {
            tops, navOk,
            stockCards: document.querySelectorAll('.stock-card').length,
            pickCards: document.querySelectorAll('.pick-card').length,
            ext: document.querySelectorAll('script,link,img,iframe,video,audio,source').length,
            sources: document.querySelectorAll('ol.sources a[href^="http"]').length,
            calendar: !!document.querySelector('#calendar'),
            weightNote: (document.querySelector('.weight-note') || {}).textContent || '',
            mcWeights: [...document.querySelectorAll('.mc-weight')].map(x => x.textContent.trim()),
            summaryText: document.getElementById('summary') ? document.getElementById('summary').textContent : '',
            h2: [...document.querySelectorAll('section > h2')].map(h => h.textContent.trim().slice(0, 20)),
          };
        })()""")
        res = data["results"]
        expect_picks = len(res["core"]) + len(res["secondary"]) + len(res.get("avoid", []))
        assert info["tops"] and all(t >= 0 for t in info["tops"]), "缺少 results/stocks/summary 区块"
        assert info["tops"][0] < info["tops"][1] < info["tops"][2], "版式顺序错误：必须 结果 → 个股 → 总结"
        assert info["stockCards"] == len(data["stocks"]), "个股卡数 {} != JSON {}".format(info["stockCards"], len(data["stocks"]))
        assert info["pickCards"] == expect_picks, "结果卡数 {} != JSON {}".format(info["pickCards"], expect_picks)
        assert info["ext"] == 0, "存在外部资源 {}".format(info["ext"])
        assert info["sources"] == len(data["sources"]), "来源链接数 {} != JSON {}".format(info["sources"], len(data["sources"]))
        assert info["navOk"], "导航锚点存在无效链接"
        assert info["calendar"], "缺少 #calendar 锚点"
        assert "推测思路" in info["summaryText"] and "日历核对" in info["summaryText"], "总结区缺少“推测思路/日历核对”"
        w = data["outer_weights"]
        weight_line = "美股 {} > 韩国 {} > 日本 {}".format(w["us"], w["kr"], w["jp"])
        assert "外盘权重" in info["weightNote"] and weight_line in info["weightNote"], "外盘权重条缺失或与 JSON 不一致"
        assert len(info["mcWeights"]) == 2, "美股/日韩卡片权重徽标数量 {} != 2".format(len(info["mcWeights"]))
        assert "权重 {}（最高）".format(w["us"]) in info["mcWeights"], "美股卡片缺少权重徽标"
        assert "韩国 {} / 日本 {}（日本最低）".format(w["kr"], w["jp"]) in info["mcWeights"], "日韩卡片缺少权重徽标"
        print("外盘权重条 + 美股/日韩权重徽标 ✓（{}）".format(weight_line))
        print("结构/顺序/无外部资源/卡片数/来源数 ✓（{} 张结果卡，{} 张个股卡）".format(info["pickCards"], info["stockCards"]))

        for w in (1440, 390):
            set_width(ws, w)
            time.sleep(0.4)
            over = ev(ws, "Math.max(document.body.scrollWidth, document.documentElement.scrollWidth) - window.innerWidth")
            assert over <= 0, "{}px 横向溢出 {}px".format(w, over)
            cols = ev(ws, "getComputedStyle(document.querySelector('.pick-grid')).gridTemplateColumns.split(' ').length")
            print("{}px 无横向溢出，结果栅格列 {} ✓".format(w, cols))

        print("晋级推测浏览器层自检全部通过 ✓")
        ws.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except Exception:
            proc.kill()
        shutil.rmtree(cdp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
