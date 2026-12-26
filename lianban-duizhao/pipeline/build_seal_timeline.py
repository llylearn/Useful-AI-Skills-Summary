# -*- coding: utf-8 -*-
"""由东财收盘涨停池生成单文件封板时间线（最后封板时间表格）。"""
import hashlib
import html
import json
import os
import re
import shutil
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent
WINDOWS = os.name == "nt"
DESKTOP = Path(os.environ.get("DESKTOP_DIR", str(Path.home() / "Desktop" / "临时文件"))).expanduser()
REVIEW_ROOT = Path(os.environ.get("REVIEW_DIR", str(Path.home() / "Documents" / "A" / "大A" / "每日复盘"))).expanduser()


def output_dir_for(date_iso):
    """Windows 平铺到桌面/临时文件；macOS/Linux 归档到 每日复盘/<年>/<N>月/<日>/。"""
    if WINDOWS:
        return DESKTOP
    year, month, day = date_iso.split("-")
    return REVIEW_ROOT / year / f"{int(month)}月" / str(int(day))


def esc(value):
    return html.escape(str(value), quote=True)


def fmt_amt(value):
    if value in (None, ""):
        return "—"
    value = float(value)
    if abs(value) >= 1e8:
        return f"{value / 1e8:.2f}亿"
    if abs(value) >= 1e4:
        return f"{value / 1e4:.0f}万"
    return f"{value:.0f}元"


TEMPLATE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>封板时间线 · @@DATE@@</title>
<style>
:root{--ink:#172033;--muted:#748095;--line:#e3e9f0;--blue:#356b9a;--blue-bg:#edf4fa;--green:#23755b;--green-bg:#eaf7f1;--amber:#9a641c;--amber-bg:#fff4df;--bg:#f4f6f9}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Microsoft YaHei",sans-serif}button,input{font:inherit}
.wrap{width:min(1280px,calc(100% - 40px));margin:0 auto;padding:34px 0 46px}.hero{padding:27px 30px;background:linear-gradient(135deg,#fff,#f3f7fb);border:1px solid var(--line);border-radius:20px;box-shadow:0 10px 30px rgba(31,52,77,.05)}
.eyebrow{color:var(--blue);font-size:12px;font-weight:700;letter-spacing:2px}h1{margin:8px 0 10px;font-size:31px;letter-spacing:-1px}.sub{max-width:940px;margin:0;color:var(--muted);font-size:13px;line-height:1.8}
.stats{display:grid;grid-template-columns:repeat(5,1fr);gap:12px;margin-top:22px}.stat{background:#fff;border:1px solid var(--line);border-radius:12px;padding:15px 16px}.stat b{display:block;font-size:24px;line-height:1.1;font-variant-numeric:tabular-nums}.stat span{display:block;margin-top:8px;color:var(--muted);font-size:11px}.stat.accent b{color:var(--blue)}
.toolbar{position:sticky;top:0;z-index:5;display:flex;align-items:center;gap:12px;margin:20px 0 14px;padding:12px 14px;background:rgba(244,246,249,.95);backdrop-filter:blur(12px);border-bottom:1px solid var(--line)}.filters{display:flex;flex-wrap:wrap;gap:7px}.filter{cursor:pointer;border:1px solid var(--line);background:#fff;color:#5c687b;border-radius:999px;padding:7px 13px;font-size:12px}.filter.active{background:var(--blue);border-color:var(--blue);color:#fff}.result{margin-left:auto;white-space:nowrap;font-size:12px;color:var(--muted)}.search{width:205px;border:1px solid var(--line);background:#fff;border-radius:10px;padding:8px 12px;color:var(--ink);outline:none}.search:focus{border-color:var(--blue);box-shadow:0 0 0 3px rgba(53,107,154,.1)}
.table-scroll{width:100%;overflow-x:auto;background:#fff;border:1px solid var(--line);border-radius:15px;box-shadow:0 5px 20px rgba(31,52,77,.04)}table{width:100%;min-width:960px;border-collapse:collapse;font-size:13px;line-height:1.5}th,td{padding:12px 13px;border-bottom:1px solid #e9eef3;text-align:left;vertical-align:middle;white-space:nowrap}th{position:sticky;top:0;z-index:1;background:#f7f9fb;color:#5f6c7e;font-size:11px;font-weight:700}tbody tr:last-child td{border-bottom:0}tbody tr:hover td{background:#f8fbfe}.idx{width:52px;color:#9aa4b1;text-align:right;font-variant-numeric:tabular-nums}.stock{display:flex;align-items:baseline;gap:8px}.stock b{font-size:14px}.stock span{color:#98a2af;font-size:10px;font-variant-numeric:tabular-nums}.last-time{color:var(--blue);font-size:15px;font-weight:750;font-variant-numeric:tabular-nums}.seal-kind{display:inline-block;border-radius:5px;padding:2px 7px;font-size:11px;font-weight:650}.seal-kind.clean{background:var(--green-bg);color:var(--green)}.seal-kind.reseal{background:var(--amber-bg);color:var(--amber)}.board{display:inline-block;border-radius:5px;padding:2px 7px;background:var(--blue-bg);color:var(--blue);font-size:11px;font-weight:650}.board.hot{background:#fff0e8;color:#ad542d}.zbc{font-variant-numeric:tabular-nums}.zbc.open{color:#ad6428;font-weight:700}.industry{max-width:150px;overflow:hidden;text-overflow:ellipsis}.amount{font-variant-numeric:tabular-nums}.empty{display:none;padding:34px;text-align:center;color:var(--muted);background:#fff;border-top:1px solid var(--line)}.empty.show{display:block}.footer{margin-top:22px;color:#7c8798;font-size:11px;line-height:1.9}.footer b{color:#536175}
@media(max-width:980px){.stats{grid-template-columns:repeat(3,1fr)}.toolbar{flex-wrap:wrap}.result{margin-left:0}.search{margin-left:auto}}
@media(max-width:640px){.wrap{width:calc(100% - 24px);padding-top:16px}.hero{padding:21px 18px;border-radius:16px}h1{font-size:25px}.stats{grid-template-columns:repeat(2,1fr);gap:9px}.stat{padding:12px 13px}.stat b{font-size:21px}.toolbar{margin:14px -12px 12px;padding:10px 12px;gap:9px}.filters{gap:6px}.filter{padding:6px 10px}.search{order:3;width:100%;margin-left:0}.result{margin-left:auto}.table-scroll{border-radius:11px}table{min-width:900px;font-size:12px}th,td{padding:10px 11px}.footer{padding:0 3px}}
</style>
</head>
<body>
<main class="wrap">
<header class="hero">
  <div class="eyebrow">FINAL LIMIT-UP SEAL</div>
  <h1>封板时间线</h1>
  <p class="sub">@@DATE@@ · 收录今日收盘仍涨停的全部股票，按最后封板时间升序排列，精确到秒。最后封板后未再炸板，并一直封至收盘。</p>
  <div class="stats">@@STATS@@</div>
</header>
<nav class="toolbar" aria-label="封板时间筛选">
  <div class="filters">
    <button class="filter active" data-filter="all" type="button">全部</button>
    <button class="filter" data-filter="clean" type="button">一封到底</button>
    <button class="filter" data-filter="reseal" type="button">炸板回封</button>
    <button class="filter" data-filter="first" type="button">首板</button>
    <button class="filter" data-filter="lianban" type="button">连板</button>
  </div>
  <span class="result" id="result">显示 @@TOTAL@@ / @@TOTAL@@ 只</span>
  <input class="search" id="search" type="search" placeholder="搜索名称 / 代码 / 行业" aria-label="搜索股票">
</nav>
<section class="table-scroll" aria-label="最后封板时间表格">
<table>
<thead><tr><th class="idx">序号</th><th>股票</th><th>最后封板时间</th><th>封板状态</th><th>连板高度</th><th>首次封板</th><th>炸板次数</th><th>所属行业</th><th>收盘封单</th></tr></thead>
<tbody>@@ROWS@@</tbody>
</table>
<div class="empty" id="empty">没有符合条件的股票</div>
</section>
<footer class="footer"><b>数据口径：</b>东方财富收盘涨停池；“最后封板时间”取东财 <b>lbt</b>，指当日最后一次封上涨停的时间，此后未再炸板并封至收盘。炸板次数取 <b>zbc</b>；0 次标记为“一封到底”，大于 0 次标记为“炸板回封”。<br>盘中曾触板但收盘未涨停、或最后没有回封的股票不在收盘涨停池内，本表不纳入。首次封板仅精确到分钟，收盘封单为收盘时数据。本页仅为公开数据整理，不构成投资建议。</footer>
</main>
<script>
(function(){
  var mode='all',query='',rows=Array.from(document.querySelectorAll('.stock-row'));
  var result=document.getElementById('result'),empty=document.getElementById('empty');
  function apply(){
    var shown=0;
    rows.forEach(function(row){
      var lb=Number(row.dataset.lb),zbc=Number(row.dataset.zbc);
      var selected=mode==='all'||(mode==='clean'&&zbc===0)||(mode==='reseal'&&zbc>0)||(mode==='first'&&lb===1)||(mode==='lianban'&&lb>1);
      var visible=selected&&(!query||row.dataset.search.indexOf(query)>-1);
      row.hidden=!visible;if(visible)shown++;
    });
    result.textContent='显示 '+shown+' / '+rows.length+' 只';empty.classList.toggle('show',shown===0);
  }
  document.querySelectorAll('.filter').forEach(function(btn){btn.addEventListener('click',function(){
    mode=btn.dataset.filter;document.querySelectorAll('.filter').forEach(function(b){b.classList.toggle('active',b===btn)});apply();
  })});
  document.getElementById('search').addEventListener('input',function(e){query=e.target.value.trim().toLowerCase();apply()});
})();
</script>
</body>
</html>"""


def main():
    pool = json.loads((BASE / "current_pool.json").read_text("utf-8"))
    date = pool["date"]
    stocks = pool["stocks"]
    assert stocks, "收盘涨停池为空"
    assert all(re.fullmatch(r"\d{2}:\d{2}:\d{2}", s.get("last_time") or "") for s in stocks), "最后封板时间缺失或格式错误"
    assert all(s.get("zbc") is not None for s in stocks), "炸板次数缺失"
    stocks = sorted(stocks, key=lambda s: (s["last_time"], -s["lb"], s["code"]))

    rows = []
    for index, s in enumerate(stocks, 1):
        zbc = int(s["zbc"])
        clean = zbc == 0
        kind = "一封到底" if clean else "炸板回封"
        industry = (s.get("tags") or [""])[0] or "—"
        board = s.get("high_days") or ("首板" if s["lb"] == 1 else f"{s['lb']}连板")
        search = esc(f"{s['name']} {s['code']} {industry}".lower())
        rows.append(f'''<tr class="stock-row" data-code="{esc(s['code'])}" data-last="{esc(s['last_time'])}" data-lb="{s['lb']}" data-zbc="{zbc}" data-search="{search}">
<td class="idx">{index}</td>
<td><div class="stock"><b>{esc(s['name'])}</b><span>{esc(s['code'])}</span></div></td>
<td class="last-time">{esc(s['last_time'])}</td>
<td><span class="seal-kind {'clean' if clean else 'reseal'}">{kind}</span></td>
<td><span class="board{' hot' if s['lb'] >= 4 else ''}">{esc(board)}</span></td>
<td>{esc(s.get('first_time') or '—')}</td>
<td class="zbc{' open' if not clean else ''}">{zbc}</td>
<td class="industry" title="{esc(industry)}">{esc(industry)}</td>
<td class="amount">{fmt_amt(s.get('order_amount'))}</td>
</tr>''')

    n_clean = sum(int(s["zbc"]) == 0 for s in stocks)
    n_reseal = len(stocks) - n_clean
    n_first = sum(s["lb"] == 1 for s in stocks)
    latest = max(s["last_time"] for s in stocks)
    stat_data = [
        (len(stocks), "收盘封板"), (n_clean, "一封到底"), (n_reseal, "炸板回封"),
        (n_first, "今日首板"), (latest, "最晚最后封板"),
    ]
    stats = "".join(
        f'<div class="stat{" accent" if i in (0, 4) else ""}"><b>{esc(value)}</b><span>{esc(label)}</span></div>'
        for i, (value, label) in enumerate(stat_data)
    )
    page = TEMPLATE.replace("@@DATE@@", date).replace("@@STATS@@", stats)
    page = page.replace("@@ROWS@@", "".join(rows)).replace("@@TOTAL@@", str(len(stocks)))

    local = BASE / f"封板时间线_{date}.html"
    local.write_text(page, "utf-8")
    out_dir = output_dir_for(date)
    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / local.name
    shutil.copy2(local, dest)
    digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    assert digest(local) == digest(dest), "归档 hash 不一致"
    print(f"最后封板时间线 {len(stocks)} 只；一封到底 {n_clean}，炸板回封 {n_reseal}；最晚 {latest}")
    print(f"输出 {local}")
    print(f"主输出 {dest}")
    print(f"SHA256 {digest(local)}")


if __name__ == "__main__":
    main()
