# -*- coding: utf-8 -*-
"""概念压制 —— 今日连板天梯（封至收盘涨停股）按「最全概念」归类，只保留 ≥2 只股票的概念。

数据（默认读 tidui-kanban 的缓存目录，可用 --data-dir 覆盖）：
  <data-dir>/section_data.json  cur_cards：板位 lb、封单额 order_amount、成交额 turnover_amount、
                     封单比 seal_turnover_pct、首次封板 first_time、炸板 zbc、地域 region、行业 industry
  <data-dir>/stock_extra.json   targets[code].concepts_all：东财 F10 + 同花顺概念题材 + 大智慧概念板块
                     合并去重后的全量概念
输出：单文件 HTML（样式参考字母暗示），主输出 ~/Desktop/临时文件/概念压制_<YYYY-MM-DD>.html，留档本目录。
"""
import argparse
import datetime as dt
import hashlib
import html
import json
import os
import shutil
import sys
from collections import defaultdict
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

BASE = Path(__file__).resolve().parent
SKILLS_ROOT = BASE.parent.parent                       # ~/.dsh/skills
DEFAULT_DATA = SKILLS_ROOT / "lianban-duizhao" / "pipeline"
DESKTOP = Path(os.environ.get("DESKTOP_DIR", str(Path.home() / "Desktop" / "临时文件")))

CSS = """
*{box-sizing:border-box}
body{margin:0;background:#F3F5F8;color:#1F2937;
  font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei","Noto Sans SC",sans-serif;
  -webkit-font-smoothing:antialiased}
header{padding:26px 26px 14px}
h1{margin:0 0 6px;font-size:24px;letter-spacing:.4px}
h1 span{font-size:14px;font-weight:500;color:#6B7280;margin-left:8px}
.sub{font-size:12.5px;color:#6B7280;line-height:1.7}
.sub b{color:#1F2937;font-weight:700}
.legend{display:flex;flex-wrap:wrap;gap:14px;margin-top:10px;font-size:11.5px;color:#6B7280}
.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:4px;vertical-align:-1px}
.dot{background:#E8F1FB;border:1px solid #C9DDF2}
.board{display:grid;grid-template-columns:repeat(auto-fit,minmax(118px,1fr));
  gap:9px;padding:8px 26px 30px;align-items:start}
.col{background:#fff;border:1px solid #E4E8EE;border-radius:10px;overflow:hidden;
  box-shadow:0 1px 2px rgba(16,24,40,.04)}
.cname{background:#E8F1FB;color:#1F2937;font-weight:800;font-size:13px;
  text-align:center;padding:5px 4px 4px;letter-spacing:.5px;line-height:1.25;word-break:break-all}
.cnt{text-align:center;font-size:10.5px;color:#8494A8;padding:2px 0 5px;
  border-bottom:1px solid #EFF2F6}
.grp{padding:0 6px}
.glabel{display:flex;justify-content:space-between;align-items:center;
  font-size:10px;font-weight:700;color:#2563EB;padding:7px 2px 3px;
  border-bottom:1px dashed #DBE6F5;margin-bottom:2px}
.glabel em{font-style:normal;color:#93A3B8;font-weight:600}
.grp.first .glabel{color:#B45309}
.grp.sealed .glabel{background:#DC2626;color:#FFF;padding:5px 6px;
  border-bottom:0;border-radius:4px;margin:4px 0 3px}
.grp.sealed .glabel em{color:#FFF}
.it{display:flex;flex-direction:column;gap:1px;padding:4px 5px;border-radius:6px;
  cursor:pointer;transition:background .12s}
.it:hover{background:#F0F6FF}
.it:focus{outline:2px solid #BFD7FF;outline-offset:-2px}
.it .nm{font-size:12px;font-weight:700;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.it .l2{display:flex;justify-content:space-between;align-items:baseline;gap:4px}
.it .rg2{font-size:9.5px;color:#9AA6B6;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.it .rt{font-size:10px;font-weight:700;color:#C2410C;font-variant-numeric:tabular-nums;white-space:nowrap}
footer{padding:4px 26px 40px;font-size:11px;color:#93A3B8;line-height:1.8}
.mask{position:fixed;inset:0;background:rgba(15,23,42,.42);backdrop-filter:blur(2px);
  display:none;align-items:center;justify-content:center;padding:20px;z-index:20}
.mask.on{display:flex}
.dlg{background:#fff;border-radius:14px;width:min(560px,94vw);max-height:86vh;overflow:auto;
  padding:22px 24px 20px;box-shadow:0 24px 60px rgba(15,23,42,.28);position:relative}
.dlg .x{position:absolute;right:12px;top:10px;border:0;background:transparent;font-size:22px;
  line-height:1;color:#9AA6B6;cursor:pointer;padding:4px 8px;border-radius:8px}
.dlg .x:hover{background:#F1F5F9;color:#334155}
.dlg h2{margin:0 28px 2px 0;font-size:20px}
.dlg h2 small{font-size:12px;color:#8494A8;font-weight:500;margin-left:8px;letter-spacing:.5px}
.tags{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0 14px}
.tag{font-size:11px;padding:2px 8px;border-radius:999px;background:#EEF4FF;color:#2563EB;font-weight:700}
.tag.g{background:#EAF7E2;color:#4D7C0F}
.tag.w{background:#F1F5F9;color:#64748B}
.kv{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px 18px;font-size:12.5px;
  border-top:1px solid #EFF2F6;padding-top:12px}
.kv div{display:flex;justify-content:space-between;gap:10px;padding:2px 0}
.kv span{color:#8494A8}
.kv b{font-variant-numeric:tabular-nums}
.sec{margin-top:14px;font-size:12px;color:#8494A8}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:7px;max-height:220px;overflow-y:auto}
.chip{font-size:12px;font-weight:700;padding:4px 10px;border-radius:8px;
  background:#FFF3E8;color:#C2410C;border:1px solid #FFE0C5}
.chip i{font-style:normal;font-size:10.5px;color:#9A3412;margin-left:4px;font-weight:600}
.chip.solo{background:#F8FAFC;color:#94A3B8;border-color:#E8EDF3;font-weight:600}
.chip.solo i{color:#B6BFCC}
.chip.free{background:#ECFDF5;color:#15803D;border-color:#BBF7D0}
.chip.free i{color:#3F7F4A}
.glabel .ft{font-size:9px;font-weight:700;color:#15803D;background:#DCFCE7;border:1px solid #BBF7D0;
  border-radius:4px;padding:0 4px;margin-left:5px;white-space:nowrap}
.freebox{margin:10px 26px 0;background:#fff;border:1px solid #E4E8EE;border-radius:10px;padding:10px 12px;
  box-shadow:0 1px 2px rgba(16,24,40,.04)}
.freebox .fbt{font-size:12px;font-weight:800;color:#1F2937;margin-bottom:7px}
.freebox .fbt span{font-size:11px;font-weight:500;color:#8494A8;margin-left:8px}
.freegrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:7px}
.fzi{border:1px solid #E4E8EE;border-radius:8px;padding:6px 8px;cursor:pointer;background:#FAFCFE}
.fzi:hover{background:#F0F7FF;border-color:#C9DDF2}
.fzi .fh{display:flex;align-items:baseline;gap:6px;margin-bottom:4px}
.fzi .fh b{font-size:12px;color:#1F2937}
.fzi .fh .fb{font-size:10px;font-weight:700;color:#B91C1C;background:#FEE2E2;border-radius:4px;padding:0 4px}
.fzi .fh em{font-style:normal;font-size:10.5px;color:#15803D;font-weight:700;margin-left:auto}
.fzi .fc{display:flex;flex-wrap:wrap;gap:3px}
.fzi .fc span{font-size:10px;font-weight:700;color:#15803D;background:#ECFDF5;border:1px solid #BBF7D0;
  border-radius:4px;padding:1px 5px}
@media(max-width:640px){
  header{padding:18px 14px 10px}h1{font-size:20px}.board{padding:6px 12px 22px;gap:7px}
  .freebox{margin:8px 12px 0}.dlg{padding:18px 16px 16px}.kv{grid-template-columns:1fr}
}
"""

JS = """
(function(){
  var data = JSON.parse(document.getElementById('payload').textContent);
  var mask = document.getElementById('mask');
  var dlg = document.getElementById('dlg');
  function esc(s){ var d=document.createElement('div'); d.textContent=s; return d.innerHTML; }
  function money(v){
    if(v===null || v===undefined) return '—';
    if(v >= 1e8) return (v/1e8).toFixed(2)+' 亿';
    if(v >= 1e4) return (v/1e4).toFixed(1)+' 万';
    return Number(v).toFixed(0)+' 元';
  }
  function open(code){
    var d = data[code]; if(!d) return;
    var tags = '<span class="tag">'+ (d.board===1?'首板':d.board+'板') +'</span>';
    if(d.high_days) tags += '<span class="tag w">'+ esc(d.high_days) +'</span>';
    if(d.industry) tags += '<span class="tag w">'+ esc(d.industry) +'</span>';
    var chips = (d.concepts||[]).map(function(c){
      var free = (d.free||[]).indexOf(c[0]) >= 0;
      var cls = c[1] >= 2 ? ('chip' + (free ? ' free' : '')) : 'chip solo';
      return '<span class="'+cls+'">'+ esc(c[0]) +'<i>'+ c[1] +' 只'+(free?' · 未压制':'')+'</i></span>';
    }).join('');
    var freeChips = (d.free||[]).map(function(n){
      return '<span class="chip free">'+ esc(n) +'</span>';
    }).join('');
    dlg.innerHTML =
      '<button class="x" aria-label="关闭">×</button>'+
      '<h2>'+ esc(d.name) +'<small>'+ esc(code) +'</small></h2>'+
      '<div class="tags">'+ tags +'</div>'+
      '<div class="kv">'+
        '<div><span>收盘状态</span><b>封至收盘</b></div>'+
        '<div><span>连板天数</span><b>'+ d.board +'</b></div>'+
        '<div><span>首次封板</span><b>'+ (d.first || '—') +'</b></div>'+
        '<div><span>地域</span><b>'+ (d.region || '—') +'</b></div>'+
        '<div><span>收盘封单额</span><b>'+ money(d.fund) +'</b></div>'+
        '<div><span>全天成交额</span><b>'+ money(d.amount) +'</b></div>'+
        '<div><span>封单比</span><b>'+ (d.ratio==null? '—' : d.ratio.toFixed(2)+'%') +'</b></div>'+
        '<div><span>炸板次数</span><b>'+ (d.zbc==null? '—' : d.zbc+' 次') +'</b></div>'+
        '<div><span>未被压制概念</span><b>'+ (d.free||[]).length +' 个</b></div>'+
        '<div><span>被压制概念</span><b>'+ (d.nsup==null? '—' : d.nsup) +' 个</b></div>'+
      '</div>'+
      '<div class="sec">未被压制的概念（'+(d.free||[]).length+' 个；同概念里没有连板数比它更高的股票）</div>'+
      '<div class="chips">'+ (freeChips || '<span class="chip solo">无</span>') +'</div>'+
      '<div class="sec">全部概念（'+ (d.concepts||[]).length +' 个；绿色 = 未被压制，橙色 = 被压制，括号内为今日天梯中同概念只数）</div>'+
      '<div class="chips">'+ (chips || '<span class="chip solo">无概念数据</span>') +'</div>';
    mask.classList.add('on');
    dlg.querySelector('.x').onclick = close;
  }
  function close(){ mask.classList.remove('on'); }
  mask.addEventListener('click', function(e){ if(e.target === mask) close(); });
  document.addEventListener('keydown', function(e){ if(e.key === 'Escape') close(); });
  document.querySelectorAll('.it,.fzi').forEach(function(el){
    el.addEventListener('click', function(){ open(el.dataset.k); });
    el.addEventListener('keydown', function(e){
      if(e.key === 'Enter' || e.key === ' '){ e.preventDefault(); open(el.dataset.k); }
    });
  });
})();
"""


def fmt_pct(ratio):
    return "—" if ratio is None else f"{ratio:.1f}%"


def build_column(concept, items):
    """一列：概念名 + 只数/最高板；列内按连板天数分组（高板在上），组内按封单比降序。"""
    groups = defaultdict(list)
    for r in items:
        groups[r["board"]].append(r)
    top = max(r["board"] for r in items)
    parts = [f'<section class="col">',
             f'<div class="cname">{html.escape(concept)}</div>',
             f'<div class="cnt">{len(items)} 只 · 最高 {"首板" if top == 1 else str(top) + "板"}</div>']
    for board in sorted(groups, reverse=True):
        rows = sorted(groups[board], key=lambda r: (-(r["ratio"] or 0), r["name"]))
        label = "首板" if board == 1 else f"{board}板"
        cls = "grp sealed first" if board == 1 else "grp sealed"
        if board == top:
            parts.append(f'<div class="{cls}"><div class="glabel"><span>{label}<span class="ft">未压制</span></span><em>{len(rows)}</em></div>')
        else:
            parts.append(f'<div class="{cls}"><div class="glabel"><span>{label}</span><em>{len(rows)}</em></div>')
        for r in rows:
            parts.append(
                f'<div class="it" data-k="{r["code"]}" tabindex="0" role="button">'
                f'<div class="nm">{html.escape(r["name"])}</div>'
                f'<div class="l2"><span class="rg2">{html.escape(r["region"] or "—")}</span>'
                f'<span class="rt">{fmt_pct(r["ratio"])}</span></div></div>')
        parts.append("</div>")
    parts.append("</section>")
    return "".join(parts)


def build_html(date_iso, rows, concept_cols, concept_counts, n_concepts, n_singletons, ts):
    weekday = "一二三四五六日"[dt.date.fromisoformat(date_iso).weekday()]
    sealed_n = len(rows)
    max_board = max(r["board"] for r in rows)
    covered = {r["code"] for items in concept_cols.values() for r in items}
    # 未被压制的概念：保留列（≥2 只）中，该股板位 == 该列最高板（并列最高不算被压制）
    max_board_in = {nm: max(x["board"] for x in items) for nm, items in concept_cols.items()}
    free_map = {}
    for r in rows:
        retained = [nm for nm in r["concepts"] if nm in concept_cols]
        free_map[r["code"]] = [nm for nm in retained if max_board_in[nm] == r["board"]]
    payload = {}
    for r in rows:
        retained = [nm for nm in r["concepts"] if nm in concept_cols]
        payload[r["code"]] = {
            "name": r["name"], "board": r["board"], "industry": r["industry"],
            "region": r["region"], "first": r["first"], "fund": r["fund"],
            "amount": r["amount"], "ratio": r["ratio"], "zbc": r["zbc"],
            "high_days": r["high_days"],
            "concepts": [[nm, concept_counts[nm]] for nm in r["concepts"]],
            "free": free_map[r["code"]],
            "nsup": len(retained) - len(free_map[r["code"]]),
        }
    free_stocks = [r for r in rows if free_map[r["code"]]]
    free_stocks.sort(key=lambda r: (-r["board"], -len(free_map[r["code"]]), r["name"]))
    free_html = "".join(
        f'<div class="fzi" data-k="{r["code"]}" tabindex="0" role="button"><div class="fh">'
        f'<b>{html.escape(r["name"])}</b><span class="fb">{"首板" if r["board"] == 1 else str(r["board"]) + "板"}</span>'
        f'<em>未被压制 {len(free_map[r["code"]])} 个</em></div><div class="fc">'
        + "".join(f'<span>{html.escape(nm)}</span>' for nm in free_map[r["code"]]) + "</div></div>"
        for r in free_stocks)
    n_free_pairs = sum(len(v) for v in free_map.values())
    columns = "".join(build_column(c, concept_cols[c]) for c in
                      sorted(concept_cols, key=lambda k: (-len(concept_cols[k]),
                                                          -max(x["board"] for x in concept_cols[k]), k)))
    payload_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>概念压制 · {date_iso}</title>
<style>{CSS}</style>
</head>
<body>
<header>
  <h1>概念压制<span>{date_iso}（周{weekday}）</span></h1>
  <div class="sub">今日连板天梯 <b>{sealed_n}</b> 只（封至收盘涨停） · 最高 <b>{max_board}</b> 板 ·
    概念 <b>{n_concepts}</b> 个 → 保留 ≥2 只的 <b>{len(concept_cols)}</b> 个（覆盖 <b>{len(covered)}</b> 只）·
    单只概念 <b>{n_singletons}</b> 个已剔除</div>
  <div class="sub">按当天连板天梯上的「最全概念」归类（东财 F10 所属概念 + 同花顺概念题材 + 大智慧概念板块，合并去重）；<b>同一概念至少 2 只股票才保留，只有 1 只的概念剔除</b>。列按覆盖只数从多到少（同只数按最高板降序、名称）；列内按连板天数分组（高板在上），组内按<b>封单比</b>（收盘封单额 ÷ 全天成交额）从大到小；点击个股看详情与全部概念。</div>
  <div class="sub"><b>未被压制</b>：同概念里没有连板数比它更高的股票（并列最高不算被压制）→ 该概念对它未被压制；<b>被压制</b> = 同概念中存在连板数更高的股票。每列最高板组标「未压制」，页头下方按个股点出有概念未被压制的股票及具体概念。</div>
  <div class="legend"><span><i class="dot"></i>概念列 = 今日天梯中 ≥2 只股票</span><span>列头：只数 · 最高板</span><span>封单比单位 %</span><span>共 {len(concept_cols)} 列</span><span>未被压制 {len(free_stocks)} 只 / {n_free_pairs} 个概念对</span></div>
</header>
<div class="freebox"><div class="fbt">未被压制的概念（按个股点出，{len(free_stocks)} 只）<span>未被压制 = 所属概念（≥2 只成列）中没有连板数更高的股票；绿色为该股未被压制的概念</span></div>
<div class="freegrid">{free_html}</div></div>
<main class="board">{columns}</main>
<footer>
  数据：东财涨停池封至收盘 {sealed_n} 只；概念为东财 F10 + 同花顺概念题材 + 大智慧概念板块合并去重（名称已归一：去「概念」后缀、括号转半角、别名合并）；概念同概念只数按今日 {sealed_n} 只涨停股统计。<br>
  未被压制 = 在所属的每个保留概念（≥2 只成列）中，该股连板数等于该概念最高板（并列最高不算压制）；被压制 = 同概念中存在连板数高于它的股票；仅 1 只的概念不成列，不参与未压制统计。<br>
  封单比 = 收盘封单额 ÷ 全天成交额 × 100，缺数据记 —。本页仅为公开行情数据整理，不构成投资建议。生成时间 {ts}。
</footer>
<div class="mask" id="mask"><div class="dlg" id="dlg" role="dialog" aria-modal="true"></div></div>
<script id="payload" type="application/json">{payload_json}</script>
<script>{JS}</script>
</body>
</html>
"""


def sha16(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None, help="目标交易日 YYYY-MM-DD，默认取 section_data.json 的 cur_date")
    ap.add_argument("--out", default=None)
    ap.add_argument("--data-dir", default=None, help="section_data.json / stock_extra.json 所在目录，默认 tidui-kanban 的 pipeline")
    args = ap.parse_args()

    data_dir = Path(args.data_dir).expanduser().resolve() if args.data_dir else DEFAULT_DATA
    for needed in ("section_data.json", "stock_extra.json"):
        if not (data_dir / needed).exists():
            raise SystemExit(f"缺少 {data_dir / needed}；请先跑 tidui-kanban 的 compare_section.py")
    data = json.loads((data_dir / "section_data.json").read_text("utf-8"))
    extra = json.loads((data_dir / "stock_extra.json").read_text("utf-8"))
    targets = extra.get("targets", {})
    date_iso = args.date or data["cur_date"]
    if date_iso != data["cur_date"]:
        raise SystemExit(f"section_data 日期 {data['cur_date']} 与请求日 {date_iso} 不一致")
    if extra.get("_date") != date_iso:
        raise SystemExit(f"stock_extra 日期 {extra.get('_date')} 与目标日 {date_iso} 不一致")

    rows = []
    for c in data["cur_cards"]:
        concepts = list((targets.get(c["code"]) or {}).get("concepts_all") or [])
        rows.append({
            "code": c["code"], "name": c["name"], "board": c["lb"],
            "industry": c.get("industry", ""), "region": c.get("region", ""),
            "first": c.get("first_time", ""), "fund": c.get("order_amount"),
            "amount": c.get("turnover_amount"), "ratio": c.get("seal_turnover_pct"),
            "zbc": c.get("zbc"), "high_days": c.get("high_days", ""),
            "concepts": concepts,
        })
    rows.sort(key=lambda r: (-r["board"], -(r["ratio"] or 0), r["name"]))

    concept_counts = defaultdict(int)
    for r in rows:
        for nm in r["concepts"]:
            concept_counts[nm] += 1
    concept_cols = defaultdict(list)
    for r in rows:
        for nm in r["concepts"]:
            if concept_counts[nm] >= 2:
                concept_cols[nm].append(r)
    n_singletons = sum(1 for nm, n in concept_counts.items() if n < 2)

    ts = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    page = build_html(date_iso, rows, concept_cols, concept_counts,
                      len(concept_counts), n_singletons, ts)

    out_dir = Path(args.out).expanduser() if args.out else DESKTOP
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"概念压制_{date_iso}.html"
    local = BASE / name
    local.write_text(page, "utf-8")
    dest = out_dir / name
    shutil.copy2(local, dest)

    print(f"连板天梯 {len(rows)} 只（封至收盘）· 最高 {max(r['board'] for r in rows)} 板")
    print(f"概念 {len(concept_counts)} 个 → 保留 ≥2 只 {len(concept_cols)} 列，剔除单只概念 {n_singletons} 个")
    print(f"覆盖 {len({r['code'] for items in concept_cols.values() for r in items})}/{len(rows)} 只")
    print(f"最大列 {max((len(v) for v in concept_cols.values()), default=0)} 只")
    max_board_in = {nm: max(x["board"] for x in items) for nm, items in concept_cols.items()}
    free_of = {}
    for r in rows:
        retained = [nm for nm in r["concepts"] if nm in concept_cols]
        free_of[r["code"]] = [nm for nm in retained if max_board_in[nm] == r["board"]]
    n_free_stocks = sum(1 for v in free_of.values() if v)
    n_free_pairs = sum(len(v) for v in free_of.values())
    print(f"未被压制：{n_free_stocks}/{len(rows)} 只有概念未被压制，共 {n_free_pairs} 个（股票,概念）对")
    for r in sorted(rows, key=lambda r: (-r["board"], -len(free_of[r["code"]]), r["name"]))[:8]:
        print(f"  {r['name']}({r['code']}) {r['board']}板 未被压制 {len(free_of[r['code']])} 个：{'、'.join(free_of[r['code']][:8])}")
    print(f"输出 {local}  {sha16(local)}")
    print(f"主输出 {dest}  {sha16(dest)}")
    assert sha16(local) == sha16(dest), "双端 hash 不一致"
    print("hash 一致 ✓")


if __name__ == "__main__":
    main()
