# -*- coding: utf-8 -*-
"""历史组合看板：1440/390 浏览器布局自检（Headless Chrome + CDP）。"""
import argparse
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import websocket

import derive

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent


def evaluate(ws, expr, mid=[0]):
    mid[0] += 1
    ws.send(json.dumps({"id": mid[0], "method": "Runtime.evaluate",
                        "params": {"expression": expr, "returnByValue": True}}))
    while True:
        msg = json.loads(ws.recv())
        if msg.get("id") == mid[0]:
            if msg.get("result", {}).get("exceptionDetails"):
                raise AssertionError("JS 异常")
            return msg.get("result", {}).get("result", {}).get("value")


def set_width(ws, width, mid=[1000]):
    mid[0] += 1
    ws.send(json.dumps({"id": mid[0], "method": "Emulation.setDeviceMetricsOverride",
                        "params": {"width": width, "height": 900,
                                   "deviceScaleFactor": 1, "mobile": width < 500}}))
    while True:
        msg = json.loads(ws.recv())
        if msg.get("id") == mid[0]:
            return


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=dt.date.today().strftime("%Y%m%d"))
    ap.add_argument("--out", default=derive.DEFAULT_OUT)
    args = ap.parse_args()
    date_text = "%s-%s-%s" % (args.date[:4], args.date[4:6], args.date[6:])
    page = Path(args.out).expanduser().resolve() / f"历史组合_{date_text}.html"
    chrome = (os.environ.get("CHROME_BIN") or shutil.which("chrome")
              or r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    if not Path(chrome).exists():
        raise SystemExit("未找到 Chrome，请设置 CHROME_BIN")

    with tempfile.TemporaryDirectory(prefix="combo-cdp-", dir=BASE) as profile:
        cmd = [chrome, "--headless=new", "--disable-gpu",
               "--remote-debugging-port=9224", "--remote-allow-origins=*",
               "--user-data-dir=" + profile, "--no-first-run", "about:blank"]
        if os.environ.get("CHROME_NO_SANDBOX") == "1":
            cmd.insert(1, "--no-sandbox")
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            target = None
            for _ in range(40):
                try:
                    req = urllib.request.Request(
                        "http://127.0.0.1:9224/json/new?" + page.as_uri(), method="PUT")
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
                scroll_width = evaluate(ws, "document.body.scrollWidth")
                inner_width = evaluate(ws, "window.innerWidth")
                assert scroll_width <= inner_width, (
                    f"{width}px body 横向溢出：{scroll_width}>{inner_width}"
                )
                assert evaluate(ws, "document.querySelectorAll('table').length") == 1
                assert evaluate(ws, "document.querySelectorAll('thead th').length") == 4
                assert evaluate(ws, "document.querySelectorAll('script[src],link[href],img[src]').length") == 0
                print(f"{width}px：body 无横向溢出，单表四列、无外部资源依赖 ✓")
            ws.close()
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()


if __name__ == "__main__":
    main()
