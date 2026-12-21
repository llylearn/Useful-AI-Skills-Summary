# -*- coding: utf-8 -*-
"""梯队看板 Headless Chrome 验收：布局、tag、老龙/指引弹窗及 JS。"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import websocket

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent
CHROME = (os.environ.get("CHROME_BIN") or shutil.which("google-chrome")
          or shutil.which("google-chrome-stable") or shutil.which("chromium") or shutil.which("chrome"))
PORT = 9223


def ev(ws, expr, mid=[0]):
    mid[0] += 1
    ws.send(json.dumps({"id": mid[0], "method": "Runtime.evaluate",
                        "params": {"expression": expr, "returnByValue": True}}))
    while True:
        message = json.loads(ws.recv())
        if message.get("id") == mid[0]:
            if message.get("result", {}).get("exceptionDetails"):
                raise AssertionError("JS 异常: " + json.dumps(message["result"]["exceptionDetails"], ensure_ascii=False)[:400])
            return message.get("result", {}).get("result", {}).get("value")


def set_width(ws, width, mid=[1000]):
    mid[0] += 1
    ws.send(json.dumps({"id": mid[0], "method": "Emulation.setDeviceMetricsOverride",
                        "params": {"width": width, "height": 900, "deviceScaleFactor": 1, "mobile": width < 500}}))
    while True:
        message = json.loads(ws.recv())
        if message.get("id") == mid[0]:
            return


def main():
    if not CHROME:
        raise SystemExit("未找到 Chrome；请设置 CHROME_BIN")
    data = json.loads((BASE / "section_data.json").read_text("utf-8"))
    cards = data["cur_cards"]
    url = (BASE / f'梯队看板_{data["cur_date"]}.html').as_uri()
    cdp_dir = BASE / ".chrome-cdp"
    if cdp_dir.exists():
        shutil.rmtree(cdp_dir, ignore_errors=True)
    cmd = [CHROME, "--headless=new", "--disable-gpu", f"--remote-debugging-port={PORT}",
           "--remote-allow-origins=*", "--user-data-dir=" + str(cdp_dir), "--no-first-run", "about:blank"]
    if os.environ.get("CHROME_NO_SANDBOX") == "1":
        cmd.insert(1, "--no-sandbox")
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        target = None
        for _ in range(40):
            try:
                request = urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?{url}", method="PUT")
                target = json.loads(urllib.request.urlopen(request, timeout=2).read())
                break
            except Exception:
                time.sleep(0.5)
        if not target:
            raise RuntimeError("CDP 连接失败")
        ws = websocket.create_connection(target["webSocketDebuggerUrl"], timeout=20)
        time.sleep(2)
        n_cards = len(cards)
        n_old = sum(bool(c.get("old_dragon_cycles")) for c in cards)
        n_guide = sum(bool(c.get("guide_leaders")) for c in cards)
        n_second = sum(bool(c.get("dragon_second")) for c in cards)
        n_region = sum(bool(c.get("region")) for c in cards)
        n_concepts = sum(len(c["tags"][:2]) for c in cards)
        n_wins = sum(len(c.get("wins") or []) for c in cards)
        n_losses = sum(len(c.get("losses") or []) for c in cards)
        n_boards = len({c["lb"] for c in cards})
        for width in (1440, 390):
            set_width(ws, width)
            time.sleep(0.6)
            assert ev(ws, "document.body.scrollWidth") <= ev(ws, "window.innerWidth"), f"{width}px 横向溢出"
            assert ev(ws, "document.querySelectorAll('.c-card').length") == n_cards
            assert ev(ws, "document.querySelectorAll('.c-card.old-dragon').length") == n_old
            assert ev(ws, "document.querySelectorAll('.c-card.guide').length") == n_guide
            assert ev(ws, "document.querySelectorAll('.tag-old-dragon').length") == n_old
            assert ev(ws, "document.querySelectorAll('.tag-guide').length") == n_guide
            assert ev(ws, "document.querySelectorAll('.c-card.dragon-second').length") == n_second
            assert ev(ws, "document.querySelectorAll('.tag-dragon-second').length") == n_second
            assert ev(ws, "document.querySelectorAll('.c-card .tag-region').length") == n_region
            assert ev(ws, "document.querySelectorAll('.c-card .tag-concept').length") == n_concepts
            assert ev(ws, "document.querySelectorAll('.ladder-row').length") == n_boards
            assert ev(ws, "document.querySelectorAll('.c-card .seal').length") == n_cards
            assert ev(ws, "document.querySelectorAll('.c-card .seal-line').length") == n_cards * 3
            assert ev(ws, "document.querySelectorAll('.stat').length") == 5
            assert ev(ws, "document.querySelectorAll('.c-card .leader-tags').length") == n_cards, "标签空行被删除"
            assert ev(ws, "document.querySelectorAll('.c-card .rival-summary').length") == n_cards, "输赢次数行被删除"
            assert ev(ws, "document.querySelectorAll('.c-card .wl-win').length") == n_cards
            assert ev(ws, "document.querySelectorAll('.c-card .wl-loss').length") == n_cards
            bad_leader_row = ev(ws, """[...document.querySelectorAll('.c-card .leader-tags')].filter(e=>{
                const s=getComputedStyle(e);return s.height!=='18px'||s.flexWrap!=='nowrap'||e.children.length>3}).length""")
            assert bad_leader_row == 0, f"{width}px 老龙/指引未保持同一行"
            sizes = ev(ws, """(()=>{const a=[...document.querySelectorAll('.c-card')];return {
                heights:new Set(a.map(e=>e.offsetHeight)).size,widths:new Set(a.map(e=>e.offsetWidth)).size,
                overflow:a.filter(e=>e.scrollHeight>e.clientHeight||e.scrollWidth>e.clientWidth).length}})()""")
            assert sizes["heights"] == 1 and sizes["widths"] == 1, f"{width}px 卡片尺寸不一致 {sizes}"
            assert sizes["overflow"] == 0, f"{width}px 固定卡片高度导致内容被裁切"
            assert ev(ws, "document.querySelectorAll('#view-compare,.c-cell.his,#cCollapseBtn').length") == 0
            bad_pct = ev(ws, r"""[...document.querySelectorAll('.c-card .seal')].filter(e=>{
                const x=e.querySelectorAll('.seal-line');return x.length!==3||!/^封单\/成交 (?:\d+\.\d{2}%|—)$/.test(x[2].textContent)}).length""")
            assert bad_pct == 0
            bad_region = ev(ws, """[...document.querySelectorAll('.c-card')].filter(e=>{
                const h=e.querySelector('.card-head'),n=e.querySelector('.stock-name'),c=e.querySelector('.card-region');
                if(!h||!n||e.querySelector('.c-rg-row'))return true;
                if(!c)return h.children.length!==1;
                const hr=h.getBoundingClientRect(),nr=n.getBoundingClientRect(),cr=c.getBoundingClientRect();
                return h.children.length!==2||h.lastElementChild!==c||!c.querySelector('.tag-region')
                    ||getComputedStyle(h).display!=='flex'||Math.abs(cr.right-hr.right)>1
                    ||Math.abs(cr.top-nr.top)>2||nr.right>cr.left+1}).length""")
            assert bad_region == 0, f"{width}px 有 {bad_region} 张卡片地域未在名称行右对齐"
            bad_overflow = ev(ws, "[...document.querySelectorAll('.card-head,.card-region,.tags,.leader-tags,.rival-summary,.seal,.seal-line')].filter(e=>e.scrollWidth>e.clientWidth).length")
            assert bad_overflow == 0, f"{width}px 有 {bad_overflow} 个名称/tag/封单区域溢出"
            non_white = ev(ws, "[...document.querySelectorAll('.c-card')].filter(e=>getComputedStyle(e).backgroundColor!=='rgb(255, 255, 255)').length")
            assert non_white == 0
            expected_columns = 6 if width == 1440 else 1
            columns = ev(ws, "getComputedStyle(document.querySelector('.c-cards')).gridTemplateColumns.split(' ').length")
            assert columns == expected_columns, f"{width}px 卡片列数 {columns} != {expected_columns}"
            colors = ev(ws, """['region','concept','old-dragon','guide','dragon-second'].map(k=>{const e=document.querySelector('.tag-'+k);if(!e)return null;const s=getComputedStyle(e);return [s.backgroundColor,s.color]})""")
            expected = [
                ["rgb(232, 241, 251)", "rgb(53, 107, 154)"] if n_region else None,
                ["rgb(255, 237, 213)", "rgb(194, 65, 12)"] if n_concepts else None,
                ["rgb(255, 241, 242)", "rgb(190, 18, 60)"] if n_old else None,
                ["rgb(245, 243, 255)", "rgb(109, 40, 217)"] if n_guide else None,
                ["rgb(239, 246, 255)", "rgb(29, 78, 216)"] if n_second else None,
            ]
            assert colors == expected, f"{width}px tag 配色异常 {colors}"
            print(f"{width}px:卡片 {n_cards} / 老龙 {n_old} / 指引 {n_guide} / 龙二 {n_second} / 地域 {n_region} / 概念 {n_concepts} / 赢 {n_wins} 输 {n_losses}，无溢出 ✓")

        set_width(ws, 1440)
        max_lb = max(c["lb"] for c in cards)
        ev(ws, f"""(()=>{{const e=[...document.querySelectorAll('.c-card')].find(x=>Number(x.dataset.lb)==={max_lb});e.click();return true}})()""")
        time.sleep(0.2)
        assert ev(ws, "document.getElementById('m-zbc').textContent").endswith(" 次")
        ev(ws, "document.getElementById('stockModalClose').click()")

        concept_card = max(cards, key=lambda c: len(c.get("concepts_all") or []))
        if concept_card.get("concepts_all"):
            key = f'cur_{concept_card["code"]}'
            ev(ws, f"document.querySelector('[data-key=\"{key}\"]').click()")
            time.sleep(0.2)
            n_all = len(concept_card["concepts_all"])
            assert not ev(ws, "document.getElementById('m-concept-block').hidden"), "弹窗领涨概念区块未显示"
            assert ev(ws, "document.querySelectorAll('#m-concepts .concept-chip').length") == n_all, "弹窗领涨概念不是全量"
            assert ev(ws, "document.getElementById('m-concept-n').textContent") == f"{n_all} 个"
            assert ev(ws, "document.querySelectorAll('#m-concepts .concept-chip.top').length") == min(2, n_all)
            assert ev(ws, "document.querySelectorAll('#m-tags .m-tag:not(.old):not(.guide):not(.second):not(.industry)').length") == 0, "弹窗标签行不应再只放前二概念"
            print(f"弹窗领涨概念全量通过（{concept_card['name']}：{n_all} 个，前二高亮）✓")
            ev(ws, "document.getElementById('stockModalClose').click()")

        if n_old:
            ev(ws, "document.querySelector('.c-card.old-dragon').click()")
            time.sleep(0.2)
            assert not ev(ws, "document.getElementById('m-old-block').hidden"), "老龙弹窗周期区未显示"
            expected = ev(ws, "DETAIL[document.querySelector('.c-card.old-dragon').dataset.key].old_dragon_cycles.length")
            assert ev(ws, "document.querySelectorAll('#m-old-cycles li').length") == expected
            text = ev(ws, "document.getElementById('m-old-cycles').textContent")
            assert "首板 " in text and "→ 断板 " in text and "领跑 " in text
            print(f"老龙弹窗周期清单通过（{expected} 段）✓")
            ev(ws, "document.getElementById('stockModalClose').click()")
        if n_guide:
            ev(ws, "document.querySelector('.c-card.guide').click()")
            time.sleep(0.2)
            assert not ev(ws, "document.getElementById('m-guide-block').hidden"), "指引弹窗周期区未显示"
            expected = ev(ws, "DETAIL[document.querySelector('.c-card.guide').dataset.key].guide_leaders.length")
            assert ev(ws, "document.querySelectorAll('#m-guide-cycles li').length") == expected
            expected_name = ev(ws, "DETAIL[document.querySelector('.c-card.guide').dataset.key].guide_leaders[0].name")
            expected_relation = ev(ws, "DETAIL[document.querySelector('.c-card.guide').dataset.key].guide_leaders[0].relation_text")
            text = ev(ws, "document.getElementById('m-guide-cycles').textContent")
            assert expected_name in text and expected_relation in text and "关系日 " in text
            assert "首板 " in text and "→ 断板 " in text
            first_guide = ev(ws, "DETAIL[document.querySelector('.c-card.guide').dataset.key].guide_leaders[0]")
            assert f'地域 {first_guide.get("region") or "—"}' in text, "指引龙头地域未显示"
            assert f'行业 {first_guide.get("industry") or "—"}' in text, "指引龙头行业未显示"
            assert ev(ws, "document.querySelectorAll('#m-guide-cycles .cycle-profile').length") == expected
            print(f"指引弹窗龙头与周期清单通过（{expected} 条，含 {expected_name}：地域 {first_guide.get('region') or '—'} / 行业 {first_guide.get('industry') or '—'}）✓")
            ev(ws, "document.getElementById('stockModalClose').click()")
        if n_second:
            ev(ws, "document.querySelector('.c-card.dragon-second').click()")
            time.sleep(0.2)
            assert not ev(ws, "document.getElementById('m-second-block').hidden"), "龙二弹窗未显示"
            expected = ev(ws, "DETAIL[document.querySelector('.c-card.dragon-second').dataset.key].dragon_second.length")
            assert ev(ws, "document.querySelectorAll('#m-second-cycles li').length") == expected
            expected_name = ev(ws, "DETAIL[document.querySelector('.c-card.dragon-second').dataset.key].dragon_second[0].leader.name")
            expected_match = ev(ws, "DETAIL[document.querySelector('.c-card.dragon-second').dataset.key].dragon_second[0].match_text")
            text = ev(ws, "document.getElementById('m-second-cycles').textContent")
            assert expected_name in text and expected_match in text
            assert "龙头：首板 " in text and "本股：首板 " in text and "断板 " in text
            print(f"龙二弹窗通过（{expected} 段，龙头 {expected_name}，{expected_match}）✓")
            ev(ws, "document.getElementById('stockModalClose').click()")

        rival_card = next((c for c in cards if any(
            r.get("current_lb") is not None for kind in ("wins", "losses") for r in c.get(kind) or []
        )), next((c for c in cards if c.get("wins") or c.get("losses")), None))
        if rival_card:
            key = f'cur_{rival_card["code"]}'
            ev(ws, f"document.querySelector('[data-key=\"{key}\"]').click()")
            time.sleep(0.2)
            assert ev(ws, "document.querySelector('.modal-panel').lastElementChild.id") == "m-rivals-block", "输赢对手必须位于弹窗最下方"
            for kind in ("wins", "losses"):
                rows = rival_card.get(kind) or []
                list_id = "m-wins" if kind == "wins" else "m-losses"
                count_id = list_id + "-n"
                assert ev(ws, f"document.getElementById('{count_id}').textContent").startswith(f'{len(rows)} 次')
                if not rows:
                    assert ev(ws, f"document.querySelectorAll('#{list_id} .rival-empty').length") == 1
                    continue
                unique = {r["code"] for r in rows}
                assert ev(ws, f"document.querySelectorAll('#{list_id} .rival-item').length") == len(unique)
                text = ev(ws, f"document.getElementById('{list_id}').textContent")
                first = rows[0]
                assert first["name"] in text and "共同首板 " in text
                assert f'地域 {first.get("region") or "—"}' in text
                assert f'行业 {first.get("industry") or "—"}' in text
                current_groups = {r["code"] for r in rows if r.get("current_lb") is not None}
                assert ev(ws, f"document.querySelectorAll('#{list_id} .rival-current').length") == len(current_groups)
                for row in rows:
                    if row.get("current_lb") is not None:
                        board = "首板" if row["current_lb"] <= 1 else f'{row["current_lb"]}板'
                        assert f'今日{board}' in text, "今日天梯对手未标当前板位"
            print(f'输赢弹窗通过（{rival_card["name"]}：赢 {len(rival_card.get("wins") or [])} 次 / 输 {len(rival_card.get("losses") or [])} 次，含地域、行业、今日板位）✓')
            ev(ws, "document.getElementById('stockModalClose').click()")

        set_width(ws, 390)
        if rival_card:
            ev(ws, f"document.querySelector('[data-key=\"{key}\"]').click()")
        else:
            ev(ws, "document.querySelector('.c-card').click()")
        time.sleep(0.2)
        modal_width = ev(ws, "document.querySelector('.modal-panel').getBoundingClientRect().width")
        assert modal_width <= 390
        assert ev(ws, "document.body.scrollWidth") <= ev(ws, "window.innerWidth")
        assert ev(ws, "document.getElementById('m-rivals-block').scrollWidth") <= ev(ws, "document.getElementById('m-rivals-block').clientWidth")
        assert not ev(ws, "window.__errs||0"), "页面有 JS 报错"
        print(f"390px 弹窗宽度 {modal_width:.0f}，JS 无报错 ✓")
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
