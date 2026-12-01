# -*- coding: utf-8 -*-
"""浏览器层自检(headless Chrome + CDP):
- 1440 / 390 两档宽度查横向溢出
- .c-card 数量 = 当前+历史;.c-card.common = 共同股 x 2
- 地域/概念 tag / 封单行 / 终N板 / 共同涨停胶囊 / 板数轴 数量；卡片不显示行业
- .tags 与 .seal 无横向溢出;地域在输赢前、封单行在两者与概念之间
- 配色: 白底、共同卡 2px 蓝框、地域蓝/行业琥珀/概念橙
- 点历史最高板卡:zbc 显示 —、几天几板非空;点当前最高板卡:zbc 显示 N 次
- 聚焦共同票、历史日收起/展开可切换;页面无 JS 报错
"""
import json, os, shutil, subprocess, sys, time, urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent
CHROME = (os.environ.get("CHROME_BIN")
          or shutil.which("google-chrome") or shutil.which("google-chrome-stable")
          or shutil.which("chromium") or shutil.which("chrome")
          or ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
              if Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome").exists() else None))
PORT = 9223

import websocket


def ev(ws, expr, mid=[0]):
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


def set_width(ws, w, mid=[1000]):
    mid[0] += 1
    ws.send(json.dumps({"id": mid[0], "method": "Emulation.setDeviceMetricsOverride",
                        "params": {"width": w, "height": 900, "deviceScaleFactor": 1, "mobile": w < 500}}))
    while True:
        m = json.loads(ws.recv())
        if m.get("id") == mid[0]:
            return


def main():
    if not CHROME:
        raise SystemExit("未找到 Chrome；请安装 google-chrome 或设置 CHROME_BIN")
    d = json.loads((BASE / "section_data.json").read_text("utf-8"))
    url = (BASE / f"对比看板_{d['cur_date']}.html").as_uri()
    cdp_dir = BASE / ".chrome-cdp"
    if cdp_dir.exists():
        shutil.rmtree(cdp_dir, ignore_errors=True)
    cmd = [CHROME, "--headless=new", "--disable-gpu",
           f"--remote-debugging-port={PORT}", "--remote-allow-origins=*",
           "--user-data-dir=" + str(cdp_dir), "--no-first-run", "about:blank"]
    if os.environ.get("CHROME_NO_SANDBOX") == "1":
        cmd.insert(1, "--no-sandbox")
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        target = None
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
        time.sleep(2)

        n_cards = len(d["cur_cards"]) + len(d["his_cards"])
        n_boards = len({c["lb"] for c in d["cur_cards"] + d["his_cards"]})
        for w in (1440, 390):
            set_width(ws, w)
            time.sleep(0.7)
            sw = ev(ws, "document.body.scrollWidth")
            iw = ev(ws, "window.innerWidth")
            assert sw <= iw, f"{w}px 横向溢出: scrollWidth={sw} > innerWidth={iw}"
            nc = ev(ws, "document.querySelectorAll('.c-card').length")
            assert nc == n_cards, f"{w}px 卡片数 {nc} != {n_cards}"
            ncm = ev(ws, "document.querySelectorAll('.c-card.common').length")
            assert ncm == d["n_common"] * 2, f"{w}px 共同卡 {ncm} != {d['n_common']*2}"
            nr = ev(ws, "document.querySelectorAll('.c-card .region.tag-region').length")
            nr_exp = sum(bool(c.get("region")) for c in d["cur_cards"] + d["his_cards"])
            assert nr == nr_exp, f"{w}px 地域数 {nr} != {nr_exp}"
            ni = ev(ws, "document.querySelectorAll('.c-card .tag-industry,.c-card .card-industry').length")
            assert ni == 0, f"{w}px 卡片仍有 {ni} 个所属行业元素"
            bad_head = ev(ws, """[...document.querySelectorAll('.c-card')].filter(e=>{
                const h=e.querySelector('.card-head'),n=e.querySelector('.stock-name');
                return !h||h.children.length!==1||!h.querySelector('.stock-name')||h.querySelector('.tag')
                    ||!n||n.scrollWidth>n.clientWidth||getComputedStyle(n).whiteSpace==='nowrap'
                    ||e.querySelector('.card-industry,.tag-industry')}).length""")
            assert bad_head == 0, f"{w}px 有 {bad_head} 张卡片股名行异常或仍显示行业"
            nt = ev(ws, "document.querySelectorAll('.c-card .tag-concept').length")
            nt_exp = sum(len(c["tags"][:2]) for c in d["cur_cards"] + d["his_cards"])
            assert nt == nt_exp, f"{w}px 概念 tag 数 {nt} != {nt_exp}"
            ns = ev(ws, "document.querySelectorAll('.c-card .seal').length")
            assert ns == n_cards, f"{w}px 封单区块 {ns} != {n_cards}"
            nsl = ev(ws, "document.querySelectorAll('.c-card .seal .seal-line').length")
            assert nsl == n_cards * 3, f"{w}px 封单/成交/占比行 {nsl} != {n_cards * 3}"
            bad_pct = ev(ws, r"""[...document.querySelectorAll('.c-card .seal')].filter(e=>{
                const lines=e.querySelectorAll('.seal-line');
                return lines.length!==3||!/^封单\/成交 (?:\d+\.\d{2}%|—)$/.test(lines[2].textContent)}).length""")
            assert bad_pct == 0, f"{w}px 有 {bad_pct} 张卡片封成比不是两位小数或不在末行"
            bad_row_gap = ev(ws, "[...document.querySelectorAll('.c-row')].filter(e=>getComputedStyle(e).marginBottom!=='28px').length")
            assert bad_row_gap == 0, f"{w}px 有 {bad_row_gap} 个板数行间距不是 28px"
            nrail = ev(ws, "document.querySelectorAll('.c-rail').length")
            assert nrail == n_boards, f"{w}px 板数轴 {nrail} != {n_boards}"
            nchip = ev(ws, "document.querySelectorAll('.c-chip').length")
            assert nchip == max(d["n_common"], 1), f"{w}px 共同涨停胶囊 {nchip} != {max(d['n_common'], 1)}"
            assert ev(ws, "getComputedStyle(document.querySelector('.c-mhead')).position") == "sticky", "双栏头不是吸顶"
            assert ev(ws, "document.querySelectorAll('.stat').length") == 5, "hero 统计卡不是 5 张"
            assert ev(ws, "document.querySelectorAll('.c-stat').length") == 7, "对照区统计格不是 7 格"

            colors = ev(ws, """['region','industry','concept'].map(k=>{
                const e=document.querySelector('.tag-'+k);if(!e)return null;
                const s=getComputedStyle(e);return [s.backgroundColor,s.color]})""")
            expected_colors = [
                ["rgb(232, 241, 251)", "rgb(53, 107, 154)"] if nr_exp else None,
                None,
                ["rgb(255, 237, 213)", "rgb(194, 65, 12)"] if nt_exp else None,
            ]
            assert colors == expected_colors, f"{w}px tag 配色异常: {colors}"
            non_white = ev(ws, """[...document.querySelectorAll('.c-card')]
                .filter(e=>getComputedStyle(e).backgroundColor!=='rgb(255, 255, 255)').length""")
            assert non_white == 0, f"{w}px 有 {non_white} 张卡片不是白色背景"
            bad_common_border = ev(ws, """[...document.querySelectorAll('.c-card.common')].filter(e=>{
                const s=getComputedStyle(e);
                return s.borderTopColor!=='rgb(53, 107, 154)'||s.borderTopWidth!=='2px'}).length""")
            assert bad_common_border == 0, f"{w}px 有 {bad_common_border} 张共同卡未使用 2px 蓝框"
            bad_order = ev(ws, """[...document.querySelectorAll('.c-card')].filter(e=>{
                const r=e.querySelector('.region'),s=e.querySelector('.wl');
                return r&&s&&!(r.compareDocumentPosition(s)&Node.DOCUMENT_POSITION_FOLLOWING)}).length""")
            assert bad_order == 0, f"{w}px 有 {bad_order} 张卡片地域未放在输赢前"
            bad = ev(ws, "[...document.querySelectorAll('.tags')].filter(t=>t.scrollWidth>t.clientWidth).length")
            assert bad == 0, f"{w}px 有 {bad} 个 .tags 溢出"
            bad_chip = ev(ws, "[...document.querySelectorAll('.c-chip')].filter(t=>t.scrollWidth>t.clientWidth).length")
            assert bad_chip == 0, f"{w}px 有 {bad_chip} 个共同胶囊溢出"
            bad_seal = ev(ws, "[...document.querySelectorAll('.seal,.seal-line')].filter(t=>t.scrollWidth>t.clientWidth).length")
            assert bad_seal == 0, f"{w}px 有 {bad_seal} 个封单/成交/占比行溢出"
            bad_seal_order = ev(ws, """[...document.querySelectorAll('.c-card')].filter(e=>{
                const wl=e.querySelector('.c-rg-row'),seal=e.querySelector('.seal'),tags=e.querySelector('.tags');
                return !wl||!seal||!tags||!(wl.compareDocumentPosition(seal)&Node.DOCUMENT_POSITION_FOLLOWING)
                    ||!(seal.compareDocumentPosition(tags)&Node.DOCUMENT_POSITION_FOLLOWING)}).length""")
            assert bad_seal_order == 0, f"{w}px 有 {bad_seal_order} 张卡片封单行不在地域行和概念行之间"
            fin_n = ev(ws, "document.querySelectorAll('.c-card .fin').length")
            assert fin_n == d["n_common"], f"{w}px 终N板徽标 {fin_n} != {d['n_common']}"
            print(f"{w}px:无横向溢出,卡片 {nc},共同卡 {ncm},地域 {nr},行业 {ni},概念 {nt},"
                  f"封单行 {ns},板数轴 {nrail},共同胶囊 {nchip} ✓")

            # 收起历史日：只展示当日卡，当日区域扩展，历史独有板数行一并隐藏
            # 注意：历史最高板可能高于当前最高板，12~6 板等纯历史行收起后整行隐藏，
            # 必须量「有当日卡的可见行」，不能取 DOM 里第一个 .c-cell.cur。
            cur_cell_sel = ("document.querySelector('.c-row[data-current-count]:not([data-current-count=\"0\"]) "
                            ".c-cell.cur')")
            cur_width_before = ev(ws, f"{cur_cell_sel}.getBoundingClientRect().width")
            ev(ws, "document.getElementById('cCollapseBtn').click()")
            time.sleep(0.2)
            assert ev(ws, "document.getElementById('view-compare').classList.contains('history-collapsed')"), \
                f"{w}px 历史日收起 class 未生效"
            assert ev(ws, "document.getElementById('cCollapseBtn').getAttribute('aria-expanded')") == "false"
            assert ev(ws, "document.getElementById('cCollapseBtn').textContent") == "展开历史日"
            visible_cur = ev(ws, """[...document.querySelectorAll('.c-cell.cur .c-card')]
                .filter(e=>e.getClientRects().length>0).length""")
            visible_his = ev(ws, """[...document.querySelectorAll('.c-cell.his .c-card,.c-side.his,.c-vs')]
                .filter(e=>e.getClientRects().length>0).length""")
            assert visible_cur == len(d["cur_cards"]), f"{w}px 收起后当日卡 {visible_cur} 不完整"
            assert visible_his == 0, f"{w}px 收起后仍有 {visible_his} 个历史区域可见"
            visible_rows = ev(ws, "[...document.querySelectorAll('.c-row')].filter(e=>e.getClientRects().length>0).length")
            current_boards = len({c["lb"] for c in d["cur_cards"]})
            assert visible_rows == current_boards, f"{w}px 收起后板数行 {visible_rows} != 当日板数行 {current_boards}"
            bad_collapsed_rows = ev(ws, """[...document.querySelectorAll('.c-row')].filter(e=>
                e.getClientRects().length>0&&(e.dataset.currentCount==='0'||
                ![...e.querySelectorAll('.c-cell.cur .c-card')].some(c=>c.getClientRects().length>0))).length""")
            assert bad_collapsed_rows == 0, f"{w}px 收起后仍有空当日行"
            visible_rails = ev(ws, "[...document.querySelectorAll('.c-rail')].filter(e=>e.getClientRects().length>0).length")
            assert visible_rails == current_boards, f"{w}px 收起后当日板数标识不完整"
            cur_width_after = ev(ws, f"{cur_cell_sel}.getBoundingClientRect().width")
            assert cur_width_after > cur_width_before, f"{w}px 收起后当日区域未扩展"
            assert ev(ws, "document.body.scrollWidth") <= ev(ws, "window.innerWidth"), f"{w}px 收起后横向溢出"
            ev(ws, "document.getElementById('cCollapseBtn').click()")
            time.sleep(0.2)
            assert not ev(ws, "document.getElementById('view-compare').classList.contains('history-collapsed')"), \
                f"{w}px 历史日展开失败"
            assert ev(ws, "document.getElementById('cCollapseBtn').getAttribute('aria-expanded')") == "true"
            visible_all = ev(ws, "[...document.querySelectorAll('.c-card')].filter(e=>e.getClientRects().length>0).length")
            assert visible_all == n_cards, f"{w}px 展开后卡片 {visible_all} != {n_cards}"
            print(f"{w}px:历史日收起/展开通过,收起后仅当日 {visible_cur} 卡 ✓")

        set_width(ws, 1440)
        time.sleep(0.5)
        # 聚焦共同票
        ev(ws, "document.getElementById('cFocusBtn').click()")
        time.sleep(0.2)
        assert ev(ws, "document.getElementById('view-compare').classList.contains('focus')"), "聚焦共同票未生效"
        op = ev(ws, "getComputedStyle(document.querySelector('.c-card:not(.common)')).opacity")
        assert float(op) < 0.5, f"聚焦后非共同卡未变淡: opacity={op}"
        ev(ws, "document.getElementById('cFocusBtn').click()")
        time.sleep(0.2)

        # 历史最高板卡
        his_max = max(c["lb"] for c in d["his_cards"])
        ev(ws, f"""(()=>{{const el=[...document.querySelectorAll('.c-card')]
            .find(e=>{{const k=DETAIL[e.dataset.key];return k.side==='his'&&k.lb==={his_max}}});
            el.click();return true}})()""")
        time.sleep(0.3)
        zbc = ev(ws, "document.getElementById('m-zbc').textContent")
        days = ev(ws, "document.getElementById('m-days').textContent")
        sub = ev(ws, "document.getElementById('m-sub').textContent")
        assert zbc == "—", f"历史卡炸板应为 —,实为 {zbc}"
        assert days and days != "—", "历史卡几天几板为空"
        assert ev(ws, "document.getElementById('m-kicker').textContent").startswith("历史"), "历史卡弹窗侧别错误"
        print(f"历史 {his_max} 板卡弹窗:炸板=—,几天几板={days},{sub} ✓")
        ev(ws, "document.getElementById('stockModalClose').click()")

        # 当前最高板卡
        cur_max = max(c["lb"] for c in d["cur_cards"])
        ev(ws, f"""(()=>{{const el=[...document.querySelectorAll('.c-card')]
            .find(e=>{{const k=DETAIL[e.dataset.key];return k.side==='cur'&&k.lb==={cur_max}}});
            el.click();return true}})()""")
        time.sleep(0.3)
        zbc = ev(ws, "document.getElementById('m-zbc').textContent")
        assert zbc.endswith(" 次"), f"当前卡炸板应为 N 次,实为 {zbc}"
        print(f"当前 {cur_max} 板卡弹窗:炸板={zbc} ✓")
        ev(ws, "document.getElementById('stockModalClose').click()")

        # 手机端弹窗不溢出
        set_width(ws, 390)
        time.sleep(0.5)
        ev(ws, """(()=>{const el=document.querySelector('.c-card');
            el.click();return true})()""")
        time.sleep(0.3)
        mw = ev(ws, "document.querySelector('.modal-panel').getBoundingClientRect().width")
        assert mw <= 390, f"390px 弹窗宽度 {mw} 溢出"
        print(f"390px 弹窗宽度 {mw:.0f} ✓")
        ev(ws, "document.getElementById('stockModalClose').click()")

        errs = ev(ws, "window.__errs||0")
        assert not errs, "页面有 JS 报错"
        print("浏览器层自检全部通过 ✓")
        ws.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        shutil.rmtree(cdp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
