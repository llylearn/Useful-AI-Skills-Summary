# -*- coding: utf-8 -*-
"""历史组合看板 v2（三张表）布局自检：1440/390 无溢出、三表三列、无外部资源、
锚点名称与地域间隙 12px、概念 chip 间隙 6px、表头单行。"""
import argparse, json, os, shutil, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path
import websocket

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent


def ev(ws, expr, ctr=[0]):
    ctr[0] += 1
    ws.send(json.dumps({"id": ctr[0], "method": "Runtime.evaluate",
                        "params": {"expression": expr, "returnByValue": True}}))
    while True:
        msg = json.loads(ws.recv())
        if msg.get("id") == ctr[0]:
            if msg.get("result", {}).get("exceptionDetails"):
                raise AssertionError("JS 异常: " + json.dumps(msg)[:200])
            return msg.get("result", {}).get("result", {}).get("value")


def set_width(ws, width, ctr=[9000]):
    ctr[0] += 1
    ws.send(json.dumps({"id": ctr[0], "method": "Emulation.setDeviceMetricsOverride",
                        "params": {"width": width, "height": 900,
                                   "deviceScaleFactor": 1, "mobile": width < 500}}))
    while True:
        msg = json.loads(ws.recv())
        if msg.get("id") == ctr[0]:
            return


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    ap.add_argument("--out", default=str(Path.home() / "Desktop" / "临时文件"))
    a = ap.parse_args()
    d = f"{a.date[:4]}-{a.date[4:6]}-{a.date[6:]}"
    page = (Path(a.out).expanduser().resolve() / f"历史组合_{d}.html")
    assert page.exists(), f"缺文件 {page}"
    chrome = os.environ.get("CHROME_BIN") or shutil.which("chrome") or \
        r"C:\Program Files\Google\Chrome\Application\chrome.exe"
    assert Path(chrome).exists(), "未找到 Chrome"

    with tempfile.TemporaryDirectory(prefix="combo2-cdp-", dir=BASE) as prof:
        cmd = [chrome, "--headless=new", "--disable-gpu", "--remote-debugging-port=9231",
               "--remote-allow-origins=*", "--user-data-dir=" + prof,
               "--no-first-run", "about:blank"]
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            tgt = None
            for _ in range(40):
                try:
                    req = urllib.request.Request(
                        "http://127.0.0.1:9231/json/new?" + page.as_uri(), method="PUT")
                    tgt = json.loads(urllib.request.urlopen(req, timeout=2).read())
                    break
                except Exception:
                    time.sleep(0.5)
            assert tgt, "CDP 连接失败"
            ws = websocket.create_connection(tgt["webSocketDebuggerUrl"], timeout=20)
            time.sleep(1.5)
            for w in (1440, 390):
                set_width(ws, w)
                time.sleep(0.5)
                sw, iw = ev(ws, "document.body.scrollWidth"), ev(ws, "window.innerWidth")
                assert sw <= iw, f"{w}px 横向溢出 {sw}>{iw}"
                ntab = ev(ws, "document.querySelectorAll('table').length")
                assert ntab == 3, f"表格数 {ntab} != 3"
                nth = ev(ws, "[...document.querySelectorAll('table')].map(t=>t.querySelectorAll('thead th,tr:first-child th').length)")
                assert all(x == 3 for x in nth), f"表头列数 {nth}"
                ext = ev(ws, "document.querySelectorAll('script[src],link[href],img[src],iframe').length")
                assert ext == 0, f"存在外部资源 {ext}"
                thh = ev(ws, "[...document.querySelectorAll('th')].map(e=>e.getBoundingClientRect().height)")
                assert max(thh) <= 44, f"表头过高(疑似换行) {max(thh)}"
                print(f"{w}px：无溢出、三表各三列、无外部资源、表头单行({max(thh):.0f}px) ✓")

            set_width(ws, 1440)
            time.sleep(0.4)
            h2s = ev(ws, "[...document.querySelectorAll('h2')].map(e=>e.textContent.trim())")
            assert (len(h2s) == 3 and "三板组" in h2s[0] and "二板组" in h2s[1]
                    and "首板组" in h2s[2]), f"分组顺序应为 三板组→二板组→首板组（首板在最下面）: {h2s}"
            print("分组顺序 三板组 → 二板组 → 首板组（首板在最下面）✓")
            gap_al = ev(ws, """(()=>{const e=document.querySelector('.al');const a=e.querySelector('.anchor'),r=e.querySelector('.rg');if(!a||!r)return -1;return +(r.getBoundingClientRect().left-a.getBoundingClientRect().right).toFixed(1)})()""")
            gap_cc = ev(ws, """(()=>{const c=document.querySelector('.ccs');if(!c)return -1;const k=[...c.querySelectorAll('.cc')];if(k.length<2)return -2;return +(k[1].getBoundingClientRect().left-k[0].getBoundingClientRect().right).toFixed(1)})()""")
            assert gap_al == 12, f"锚点名称-地域间隙 {gap_al}px != 12"
            assert gap_cc in (6.0, -2), f"概念 chip 间隙 {gap_cc}"
            print(f"锚点名称↔地域间隙 {gap_al}px；概念 chip 间隙 {gap_cc}px ✓")

            push = ev(ws, """(() => {
              const box = document.querySelector('.push');
              if (!box) return {ok:false, n:0};
              const items = [...box.querySelectorAll('.pi')];
              const ranks = items.map(e => e.querySelector('b').textContent);
              const ems = items.map(e => e.querySelector('em').textContent);
              return {ok: box.querySelector('.ph').textContent.includes('TOP3') && items.length > 0
                        && ranks.every(r => /^第[123]$/.test(r))
                        && ems.every(t => /^\\d+ 只锚点股$/.test(t)),
                      n: items.length, ranks, ems};
            })()""")
            assert push["ok"], f"被推最多龙 TOP3 面板异常: {push}"
            print(f"被锚点股推最多的龙 TOP3 面板 {push['n']} 条（{'/'.join(push['ems'])}）✓")
            ws.close()
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
    print("浏览器层自检全部通过 ✓")


if __name__ == "__main__":
    main()
