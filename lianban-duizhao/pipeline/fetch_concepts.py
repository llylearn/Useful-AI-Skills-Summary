# -*- coding: utf-8 -*-
"""个股领涨概念 + 行业 + 地域 -> stock_extra.json
概念(仅当前侧卡片需要;历史卡标签固定用当日涨停原因):
  首选东财概念板块按当日涨幅反扫(clist,剔除「昨日涨停」等元板块)——真·领涨;
  push2 的 clist 限流时,仍有两条同源兜底(按顺序尝试):
    1) emweb:F10「所属板块」(IS_PRECISE=1 即东财概念板块) + push2his ulist 查 90.BKxxxx
       当日涨幅,按涨幅取前二 —— 口径与首选一致,只是换了取数通道;
    2) 开盘啦当日 DailyLimitPerformance 的 [12] 所属板块前两个
       (该字段当天=当前概念,可用;历史日不可用,会穿越)。
行业:当前股用东财涨停池 hybk,历史股用行情接口 f127(行业分类稳定,不构成穿越)。
地域:当前股和历史股均用行情接口 f128,去掉「板块」后缀后显示在输赢前。
依赖 section_data.json(先跑 compare_section.py)。同一天可断点续跑,跨天自动重扫。
输出 {"_date":..., "_src":"em"|"kpl", "targets":{code:{industry,region,concepts}}}
"""
import requests, json, re, sys, time, gzip, uuid
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent
META = re.compile(r"昨日|涨停|连板|多板|破净|百元")
EXTRA_F = BASE / "stock_extra.json"

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Referer": "https://quote.eastmoney.com/",
})

EMWEB = "https://emweb.securities.eastmoney.com/PC_HSF10/CoreConception/PageAjax"
ULIST = "https://push2his.eastmoney.com/api/qt/ulist.np/get"
PROFILE_BASE = "https://push2.eastmoney.com"   # push2 限流时改用 push2his(个股资料接口仍可用)

KPL_H = {
    "User-Agent": "Dalvik/2.1.0 (Linux; U; Android 13; Pixel 6 Build/TQ3A) AppleWebKit/537.36",
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "Accept-Encoding": "gzip",
}

def _get(url, params, tries=6):
    """失败重试退避;仍失败返回 None(调用方跳过,不中断整轮扫描)。"""
    for i in range(tries):
        try:
            return SESSION.get(url, params=params, timeout=15)
        except requests.RequestException:
            time.sleep(2 * (i + 1))
    return None

def clist(**kw):
    p = {"pn": 1, "pz": 100, "po": 1, "np": 1, "fltt": 2, "invt": 2,
         "fid": "f3", **kw}
    r = _get("https://push2.eastmoney.com/api/qt/clist/get", p)
    if r is None:
        return []
    return (r.json().get("data") or {}).get("diff") or []

def push2_alive():
    r = _get("https://push2.eastmoney.com/api/qt/clist/get",
             {"pn": 1, "pz": 1, "fs": "m:90 t:3", "fields": "f12"}, tries=2)
    return r is not None and r.status_code == 200

def kpl_call(**kw):
    p = {"DeviceID": str(uuid.uuid4()), "PhoneOSNew": "2",
         "VerSion": "5.23.0.1", "apiv": "w44", **kw}
    r = requests.post("https://apphis.longhuvip.com/w1/api/index.php",
                      data=p, headers=KPL_H, timeout=15)
    b = r.content
    if b[:2] == b"\x1f\x8b":
        b = gzip.decompress(b)
    return json.loads(b.decode("utf-8"))

def concepts_from_kaipanla(date, codes):
    """开盘啦当日详情 [12] 所属板块前两个。返回 {code: [概念,...]}。"""
    out = {}
    for pid in (1, 2, 3, 4, 5):
        j = kpl_call(a="DailyLimitPerformance", c="HisHomeDingPan", Day=date,
                     PidType=pid, Type=4, Index=0, Order=0, st=1000)
        if j.get("errcode") not in ("0", 0):
            continue
        info = j.get("info")
        rows = info[0] if isinstance(info, list) and info else []
        for row in rows:
            if len(row) > 12 and str(row[0]) in codes and row[12]:
                out[str(row[0])] = [t for t in str(row[12]).split("、") if t][:2]
        time.sleep(0.3)
    return out

def emweb_code(code):
    """emweb F10 需要 SH/SZ 前缀(北交所不支持,调用方会退回行业标签)。"""
    return ("SH" if code[0] in "69" else "SZ") + code


def concept_boards(code):
    """F10 所属板块中 IS_PRECISE=1 的即东财概念板块,返回 [(board_code, name)]。"""
    try:
        r = _get(EMWEB, {"code": emweb_code(code)}, tries=3)
        if r is None:
            return []
        j = r.json()
    except Exception:
        return []
    out = []
    for b in j.get("ssbk") or []:
        if str(b.get("IS_PRECISE")) != "1":
            continue
        nm = b.get("BOARD_NAME") or ""
        if not nm or META.search(nm):
            continue
        bc = str(b.get("BOARD_CODE") or "").strip()
        if bc:
            out.append((bc, nm))
    return out


def board_gains(board_codes):
    """push2his ulist 批量查 90.BKxxxx 当日涨幅(f3,放大 100 倍),返回 {code: f3}。"""
    gains, codes = {}, [c for c in board_codes if c]
    for i in range(0, len(codes), 80):
        chunk = codes[i:i + 80]
        secids = ",".join("90.BK" + c.zfill(4) for c in chunk)
        r = _get(ULIST, {"secids": secids, "fields": "f12,f14,f3"}, tries=3)
        if r is None:
            continue
        for d in ((r.json().get("data") or {}).get("diff") or []):
            if d.get("f3") is not None and d.get("f12"):
                gains[d["f12"].replace("BK", "")] = d["f3"]
        time.sleep(0.2)
    return gains


def concepts_from_emweb(cur_codes, targets):
    """东财同源兜底:先取每只股的东财概念板块,再按当日涨幅取前二。"""
    by_code = {}
    for i, code in enumerate(cur_codes):
        if len(targets[code]["concepts"]) >= 2:
            continue
        bs = concept_boards(code)
        if bs:
            by_code[code] = bs
        if (i + 1) % 20 == 0:
            print(f"  F10 已取 {i+1}/{len(cur_codes)} 只,命中概念 {len(by_code)} 只")
        time.sleep(0.15)
    all_bc = {bc for bs in by_code.values() for bc, _ in bs}
    gains = board_gains(all_bc)
    for code, bs in by_code.items():
        ranked = sorted(bs, key=lambda x: -(gains.get(str(int(x[0])), -99999)))
        targets[code]["concepts"] = [nm for _, nm in ranked][:2]
    return len(by_code), len(all_bc), len(gains)


def all_concept_boards():
    """按涨幅降序的全部概念板块(过滤元板块)。"""
    boards, pn = [], 1
    while True:
        diff = clist(pn=pn, fs="m:90 t:3 f:!50", fields="f12,f14,f3")
        if not diff:
            break
        boards += [b for b in diff if not META.search(b["f14"])]
        if len(diff) < 100:
            break
        pn += 1
        time.sleep(0.25)
    return boards

def profile_of(code):
    """一次请求同时补行业 f127 和地域 f128;地域去掉展示冗余的「板块」。"""
    secid = ("1." if code[0] in "69" else "0.") + code
    r = _get(f"{PROFILE_BASE}/api/qt/stock/get",
             {"secid": secid, "fields": "f57,f58,f127,f128"}, tries=3)
    if r is None:
        return {"industry": "", "region": ""}
    data = r.json().get("data") or {}
    region = data.get("f128") or ""
    if region.endswith("板块"):
        region = region[:-2]
    return {"industry": data.get("f127") or "", "region": region}

def save(date, src, targets):
    EXTRA_F.write_text(json.dumps({"_date": date, "_src": src, "targets": targets},
                                  ensure_ascii=False), "utf-8")

def main():
    d = json.loads((BASE / "section_data.json").read_text("utf-8"))
    cur = json.loads((BASE / "current_pool.json").read_text("utf-8"))
    date = d["cur_date"]
    hybk = {s["code"]: s["tags"][0] for s in cur["stocks"] if s.get("tags")}
    targets = {}  # code -> {"industry":..., "region":..., "concepts":[...]}
    for c in d["cur_cards"] + d["his_cards"]:
        targets.setdefault(c["code"], {"industry": hybk.get(c["code"], ""), "region": "", "concepts": []})
    # 历史输赢对手与指引龙头也需要地域/行业，但不需要扫描今日领涨概念。
    for code in d.get("rival_profile_codes", []) + d.get("guide_profile_codes", []):
        targets.setdefault(code, {"industry": hybk.get(code, ""), "region": "", "concepts": []})
    cur_codes = {c["code"] for c in d["cur_cards"]}
    # 断点续跑:仅限同一天(领涨概念按当日涨幅,跨天必须重扫);已有数据保留,只补缺的
    if EXTRA_F.exists():
        old = json.loads(EXTRA_F.read_text("utf-8"))
        old_t = old.get("targets", old)  # 兼容无 _date 的旧格式
        if old.get("_date", date) == date:
            for code, v in old_t.items():
                if code in targets:
                    targets[code]["concepts"] = v.get("concepts") or targets[code]["concepts"]
                    targets[code]["industry"] = targets[code]["industry"] or v.get("industry", "")
                    targets[code]["region"] = v.get("region", "")
    print(f"目标股票 {len(targets)} 只(概念只取当前侧 {len(cur_codes)} 只)")

    src = "em" if push2_alive() else "emweb"
    if src == "emweb":
        global PROFILE_BASE
        PROFILE_BASE = "https://push2his.eastmoney.com"
        print("概念源: push2 clist 限流 -> F10 概念板块 + push2his 板块涨幅(东财同源,仍按当日涨幅取前二)")
    else:
        print("概念源: 东财板块反扫")

    if src == "em":
        boards = all_concept_boards()
        print(f"概念板块 {len(boards)} 个(已去元板块),领涨: {[b['f14'] for b in boards[:3]]}")
        need = {c for c in cur_codes if len(targets[c]['concepts']) < 2}
        for i, b in enumerate(boards):
            if not need:
                break
            cons = clist(fs=f"b:{b['f12']}", fields="f12")
            hit = need & {s["f12"] for s in cons}
            for code in hit:
                targets[code]["concepts"].append(b["f14"])
            need = {c for c in need if len(targets[c]["concepts"]) < 2}
            if (i + 1) % 20 == 0:
                save(date, src, targets)
                print(f"  已扫 {i+1}/{len(boards)} 板块,缺概念 {len(need)} 只")
            time.sleep(0.3)
        print(f"概念扫描完成,仍缺 {len(need)} 只(冷门股只挂靠低涨幅板块)")
    elif src == "emweb":
        n_hit, n_bc, n_gain = concepts_from_emweb(cur_codes, targets)
        print(f"F10 概念命中 {n_hit} 只 / 板块 {n_bc} 个 / 取到涨幅 {n_gain} 个")
        if not n_hit:
            got = concepts_from_kaipanla(date, cur_codes)
            if not got:
                src = "hybk"
            else:
                src = "kpl"
                for code, tags in got.items():
                    if not targets[code]["concepts"]:
                        targets[code]["concepts"] = tags
                print(f"开盘啦概念回填 {len(got)}/{len(cur_codes)}")
    else:
        got = concepts_from_kaipanla(date, cur_codes)
        if not got:
            src = "hybk"
        for code, tags in got.items():
            if not targets[code]["concepts"]:
                targets[code]["concepts"] = tags
        print(f"开盘啦概念回填 {len(got)}/{len(cur_codes)}")

    save(date, src, targets)
    miss_profile = [c for c, v in targets.items() if not v["industry"] or not v["region"]]
    # 限流时逐只 stock/get 会按“重试次数 × 超时”卡上几十分钟；先用一只高流动性股票探测。
    profile_alive = not miss_profile or _get(
        f"{PROFILE_BASE}/api/qt/stock/get",
        {"secid": "1.600000", "fields": "f57,f58"}, tries=1) is not None
    if src in ("em", "emweb") and profile_alive:
        for i, code in enumerate(miss_profile):
            profile = profile_of(code)
            targets[code]["industry"] = targets[code]["industry"] or profile["industry"]
            targets[code]["region"] = targets[code]["region"] or profile["region"]
            if (i + 1) % 20 == 0:
                save(date, src, targets)
                print(f"  资料补齐 {i+1}/{len(miss_profile)}")
            time.sleep(0.2)
        print(f"行业/地域补齐 {len(miss_profile)} 只")
    elif miss_profile:
        print(f"行情资料接口限流,{len(miss_profile)} 只股票跳过逐只资料补齐;接着运行 fill_profile_dc.py 批量兜底")

    save(date, src, targets)
    empty_c = sum(1 for c in cur_codes if not targets[c]["concepts"])
    empty_i = sum(1 for v in targets.values() if not v["industry"])
    empty_r = sum(1 for v in targets.values() if not v["region"])
    print(f"完成:当前侧无概念 {empty_c} 只,无行业 {empty_i} 只,无地域 {empty_r} 只")

if __name__ == "__main__":
    main()
