# -*- coding: utf-8 -*-
"""概念压制浏览器层自检（headless Chrome + CDP）：
- 1440 / 390 无横向溢出、无外部资源
- 列数 = 页内 section.col 数 = 页头「共 N 列」，且每列 ≥2 只（单只概念已剔除）
- 每列只数与 payload 中该概念的同概念只数一致；列内板位不递增、同板位封单比不递减
- 弹窗打开、名称与 payload 一致、概念 chip 数与 payload 一致、≥2 只概念高亮 / 1 只灰显；Esc 关闭
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent
CHROME = (os.environ.get("CHROME_BIN")
          or shutil.which("google-chrome") or shutil.which("google-chrome-stable")
          or shutil.which("chromium") or shutil.which("chrome")
          or (r"C:\Program Files\Google\Chrome\Application\chrome.exe"
              if Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe").exists() else None))
PORT = 9227

import websocket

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


def main():
    args = sys.argv[1:]
    date = args[0] if args else time.strftime("%Y%m%d")
    iso = f"{date[:4]}-{date[4:6]}-{date[6:]}"
    page = BASE / f"概念压制_{iso}.html"
    if not page.exists():
        page = Path.home() / "Desktop" / "临时文件" / f"概念压制_{iso}.html"
    if not page.exists():
        raise SystemExit(f"缺少页面 概念压制_{iso}.html")
    if not CHROME:
        raise SystemExit("未找到 Chrome；请设置 CHROME_BIN")
    url = page.as_uri()
    cdp_dir = tempfile.mkdtemp(prefix="concept-cdp-")
    cmd = [CHROME, "--headless=new", "--disable-gpu",
           f"--remote-debugging-port={PORT}", "--remote-allow-origins=*",
           "--user-data-dir=" + cdp_dir, "--no-first-run", "about:blank"]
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
          const payload = JSON.parse(document.getElementById('payload').textContent);
          const cnt = {};
          Object.values(payload).forEach(d => (d.concepts || []).forEach(c => { cnt[c[0]] = c[1]; }));
          const cols = [...document.querySelectorAll('section.col')].map(c => ({
            name: c.querySelector('.cname').textContent,
            cntText: c.querySelector('.cnt').textContent,
            items: [...c.querySelectorAll('.it')].map(it => it.dataset.k),
            boards: [...c.querySelectorAll('.it')].map(it => payload[it.dataset.k].board),
            ratios: [...c.querySelectorAll('.it')].map(it => payload[it.dataset.k].ratio),
          }));
          return {nPayload: Object.keys(payload).length, cnt, cols,
                  ext: document.querySelectorAll('script[src],link[href],img[src],iframe').length,
                  headCols: document.querySelector('.legend').textContent.match(/共\\s*(\\d+)\\s*列/)[1],
                  nItems: new Set([...document.querySelectorAll('.it')].map(e => e.dataset.k)).size};
        })()""")
        cols = info["cols"]
        cnt = info["cnt"]
        assert info["ext"] == 0, f"存在外部资源 {info['ext']}"
        assert len(cols) == int(info["headCols"]), f"页头列数 {info['headCols']} != 实际 {len(cols)}"
        assert len(cols) == sum(1 for k, v in cnt.items() if v >= 2), "列数与 ≥2 只概念数不一致"
        for c in cols:
            assert len(c["items"]) >= 2, f"{c['name']} 列只有 {len(c['items'])} 只（单只概念应剔除）"
            assert len(c["items"]) == cnt[c["name"]], f"{c['name']} 列只数 {len(c['items'])} != payload {cnt[c['name']]}"
            assert len(set(c["items"])) == len(c["items"]), f"{c['name']} 列有重复股票"
            assert f"{len(c['items'])} 只" in c["cntText"], f"{c['name']} 列头只数异常：{c['cntText']}"
            # 板位不递增；同板位封单比不递减（None 视为 0）
            for a, b in zip(c["boards"], c["boards"][1:]):
                assert a >= b, f"{c['name']} 列板位未降序"
            for i in range(len(c["items"]) - 1):
                if c["boards"][i] == c["boards"][i + 1]:
                    ra, rb = c["ratios"][i] or 0, c["ratios"][i + 1] or 0
                    assert ra >= rb - 1e-9, f"{c['name']} 列同板位封单比未降序"
        assert info["nItems"] == info["nPayload"], "列内股票并集与 payload 不一致"
        print(f"列 {len(cols)}(页头一致)，股票 {info['nItems']}，每列 ≥2 只，板位降序、封单比降序，无外部资源 ✓")

        free_info = ev(ws, """(() => {
          const payload = JSON.parse(document.getElementById('payload').textContent);
          const board = {}; Object.entries(payload).forEach(([k,v]) => board[k] = v.board);
          const cnt = {};
          Object.values(payload).forEach(d => (d.concepts || []).forEach(c => { if (c[1] >= 2) cnt[c[0]] = c[1]; }));
          const members = {}; Object.keys(payload).forEach(k => (payload[k].concepts || []).forEach(c => {
            if (c[1] >= 2) (members[c[0]] = members[c[0]] || []).push(k); }));
          const maxb = {}; Object.keys(members).forEach(n => maxb[n] = Math.max(...members[n].map(k => board[k])));
          let bad = 0;
          Object.entries(payload).forEach(([k, v]) => {
            const retained = (v.concepts || []).filter(c => c[1] >= 2).map(c => c[0]);
            const expect = retained.filter(n => maxb[n] === v.board).sort();
            const got = (v.free || []).slice().sort();
            if (JSON.stringify(expect) !== JSON.stringify(got)) bad++;
            if (v.nsup !== retained.length - (v.free || []).length) bad++;
            (v.free || []).forEach(n => { if (!(n in cnt)) bad++; });
          });
          const fz = [...document.querySelectorAll('.freebox .fzi')].map(e => ({
            k: e.dataset.k, chips: [...e.querySelectorAll('.fc span')].map(s => s.textContent),
            head: e.querySelector('em').textContent
          }));
          const expectStocks = Object.entries(payload).filter(([k,v]) => (v.free||[]).length > 0).map(([k]) => k);
          const fzOk = fz.length === expectStocks.length &&
            fz.every(x => payload[x.k] && JSON.stringify(x.chips.slice().sort()) === JSON.stringify((payload[x.k].free||[]).slice().sort())
                      && x.head.includes(String(payload[x.k].free.length)));
          const nFt = document.querySelectorAll('.glabel .ft').length;
          const colFt = document.querySelectorAll('section.col').length;
          const topOk = [...document.querySelectorAll('section.col')].every(c => {
            const items = [...c.querySelectorAll('.it')].map(it => payload[it.dataset.k].board);
            const top = Math.max(...items);
            const firstG = c.querySelector('.grp .glabel');
            return (items[0] === top) === !!firstG.querySelector('.ft');
          });
          const pairs = Object.values(payload).reduce((s,v) => s + (v.free||[]).length, 0);
          return {bad, fzCount: fz.length, expectStocks: expectStocks.length, fzOk, nFt, colFt, topOk, pairs};
        })()""")
        assert free_info["bad"] == 0, f"未压制概念与 payload/最高板不一致 {free_info['bad']} 处"
        assert free_info["fzOk"], f"未压制面板与 payload 不一致：{free_info['fzCount']} vs {free_info['expectStocks']}"
        assert free_info["nFt"] == free_info["colFt"] and free_info["topOk"], "每列最高板组应标「未压制」且仅最高板组标"
        print(f"未被压制：{free_info['fzCount']} 只 / {free_info['pairs']} 个概念对，面板与 payload 一致，每列最高板组标「未压制」✓")

        for w in (1440, 390):
            set_width(ws, w)
            time.sleep(0.4)
            over = ev(ws, "document.body.scrollWidth - window.innerWidth")
            grid = ev(ws, "getComputedStyle(document.querySelector('.board')).gridTemplateColumns.split(' ').length")
            assert over <= 0, f"{w}px 横向溢出 {over}px"
            print(f"{w}px 无横向溢出，栅格列 {grid} ✓")

        set_width(ws, 1440)
        time.sleep(0.3)
        opened = ev(ws, """(() => {
          const el = document.querySelector('.it');
          const code = el.dataset.k;
          el.click();
          const dlg = document.getElementById('dlg');
          const data = JSON.parse(document.getElementById('payload').textContent)[code];
          const chips = [...dlg.querySelectorAll('.chip')];
          const allChips = [...dlg.querySelectorAll('.chips')].slice(-1)[0].querySelectorAll('.chip');
          return {code, on: document.getElementById('mask').classList.contains('on'),
                  nameOk: dlg.textContent.includes(data.name),
                  chips: allChips.length, expect: (data.concepts || []).length,
                  hot: [...allChips].filter(c => c.classList.contains('chip') && !c.classList.contains('solo')).length,
                  expectHot: (data.concepts || []).filter(c => c[1] >= 2).length,
                  freeChips: [...allChips].filter(c => c.classList.contains('free')).length,
                  expectFree: (data.free || []).length,
                  freeSection: dlg.textContent.includes('未被压制的概念'),
                  text: dlg.textContent.slice(0, 60)};
        })()""")
        assert opened["on"], "弹窗未打开"
        assert opened["nameOk"], "弹窗名称与 payload 不一致"
        assert opened["chips"] == opened["expect"], f"概念 chip 数 {opened['chips']} != {opened['expect']}"
        assert opened["hot"] == opened["expectHot"], "≥2 只概念高亮数与 payload 不一致"
        assert opened["freeSection"] and opened["freeChips"] == opened["expectFree"], (
            f"弹窗未压制概念 chip {opened['freeChips']} != payload {opened['expectFree']}")
        closed = ev(ws, """(() => { document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));
          return document.getElementById('mask').classList.contains('on'); })()""")
        assert closed is False, "Esc 未关闭弹窗"
        print(f"弹窗打开/关闭正常（{opened['code']}，概念 {opened['chips']} 个，≥2 只高亮 {opened['hot']} 个）✓")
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
