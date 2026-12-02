# -*- coding: utf-8 -*-
"""字母暗示浏览器层自检(headless Chrome + CDP):
- 1440 / 390 两档无横向溢出
- 列数 = 页内 section.col 数,且与页头「共 N 列」一致
- 页面不含未回封行(it dead),不含绿条 sep
- 点第一只个股弹窗打开、名称与 payload 一致、Esc 可关闭
"""
import json, os, re, shutil, subprocess, sys, time, urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent
CHROME = (os.environ.get("CHROME_BIN")
          or shutil.which("google-chrome") or shutil.which("google-chrome-stable")
          or shutil.which("chromium") or shutil.which("chrome")
          or (r"C:\Program Files\Google\Chrome\Application\chrome.exe"
              if Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe").exists() else None))
PORT = 9225

import websocket

mid = [0]


def ev(ws, expr):
    mid[0] += 1
    ws.send(json.dumps({"id": mid[0], "method": "Runtime.evaluate",
                        "params": {"expression": expr, "returnByValue": True}}))
    while True:
        m = json.loads(ws.recv())
        if m.get("id") == mid[0]:
            r = m.get("result", {}).get("result", {})
            if m.get("result", {}).get("exceptionDetails"):
                raise AssertionError("JS 异常: " + json.dumps(m["result"]["exceptionDetails"], ensure_ascii=False)[:300])
            return r.get("value")


def set_width(ws, w):
    mid[0] += 1
    ws.send(json.dumps({"id": mid[0], "method": "Emulation.setDeviceMetricsOverride",
                        "params": {"width": w, "height": 900, "deviceScaleFactor": 1, "mobile": w < 500}}))
    while True:
        m = json.loads(ws.recv())
        if m.get("id") == mid[0]:
            return


def main():
    args = sys.argv[1:]
    date = args[0] if args else time.strftime("%Y%m%d")
    page = BASE / f"字母暗示_{date[:4]}-{date[4:6]}-{date[6:]}.html"
    if not page.exists():
        raise SystemExit(f"缺少页面 {page}")
    if not CHROME:
        raise SystemExit("未找到 Chrome；请设置 CHROME_BIN")
    url = page.as_uri()
    cdp_dir = BASE / ".chrome-cdp-letter"
    shutil.rmtree(cdp_dir, ignore_errors=True)
    cmd = [CHROME, "--headless=new", "--disable-gpu",
           f"--remote-debugging-port={PORT}", "--remote-allow-origins=*",
           "--user-data-dir=" + str(cdp_dir), "--no-first-run", "about:blank"]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        target = None
        for _ in range(40):
            try:
                req = urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?{url}", method="PUT")
                target = json.loads(urllib.request.urlopen(req, timeout=2).read())
                break
            except Exception:
                time.sleep(0.35)
        if not target:
            raise SystemExit("CDP 未就绪")
        ws = websocket.create_connection(target["webSocketDebuggerUrl"], timeout=25,
                                         origin="http://127.0.0.1")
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

        n_cols = ev(ws, "document.querySelectorAll('section.col').length")
        head_cols = ev(ws, "document.querySelector('.legend').textContent.match(/共\\s*(\\d+)\\s*列/)[1]")
        n_items = ev(ws, "document.querySelectorAll('.it').length")
        n_dead = ev(ws, "document.querySelectorAll('.it.dead').length")
        n_sep = ev(ws, "document.querySelectorAll('.sep').length")
        n_payload = ev(ws, "Object.keys(JSON.parse(document.getElementById('payload').textContent)).length")
        assert int(head_cols) == n_cols, f"页头列数 {head_cols} != 实际 {n_cols}"
        assert n_dead == 0, f"页面仍有未回封行 {n_dead} 个"
        assert n_sep == 0, f"页面仍有绿条 {n_sep} 个"
        assert n_items > 0 and n_payload > 0
        print(f"列 {n_cols}(页头一致),条目 {n_items},payload {n_payload},未回封行 0,绿条 0 ✓")

        for w in (1440, 390):
            set_width(ws, w)
            time.sleep(0.4)
            over = ev(ws, "document.body.scrollWidth - window.innerWidth")
            cols = ev(ws, "getComputedStyle(document.querySelector('.board')).gridTemplateColumns.split(' ').length")
            assert over <= 0, f"{w}px 横向溢出 {over}px"
            print(f"{w}px 无横向溢出,栅格列 {cols} ✓")

        set_width(ws, 1440)
        time.sleep(0.3)
        opened = ev(ws, """(() => {
          const el = document.querySelector('.it');
          const code = el.dataset.k;
          el.click();
          const mask = document.getElementById('mask');
          const dlg = document.getElementById('dlg');
          const data = JSON.parse(document.getElementById('payload').textContent)[code];
          return {code, on: mask.classList.contains('on'),
                  name: dlg.textContent.includes(data.name), text: dlg.textContent.slice(0, 80)};
        })()""")
        assert opened["on"], "弹窗未打开"
        assert opened["name"], "弹窗未包含个股名称"
        closed = ev(ws, """(() => { document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));
          return document.getElementById('mask').classList.contains('on'); })()""")
        assert closed is False, "Esc 未关闭弹窗"
        print(f"弹窗打开/关闭正常({opened['code']}) ✓")
        print("浏览器层自检全部通过 ✓")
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
