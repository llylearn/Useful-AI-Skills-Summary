# -*- coding: utf-8 -*-
"""push2 限流时的地域/行业兜底补齐:
地域 <- 东财 datacenter RPT_F10_BASIC_ORGINFO 的 PROVINCE(与 f128 同为省份口径,去掉「板块」)
行业 <- 同表 EM2016 的第二段(东财行业分类)仅用于弹窗,已有值不覆盖
只补空缺,不覆盖已抓到的数据。用法: python fill_profile_dc.py
"""
import json, sys, time
from pathlib import Path
import requests

sys.stdout.reconfigure(encoding="utf-8")
BASE = Path(__file__).resolve().parent
URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
S = requests.Session()
S.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Referer": "https://data.eastmoney.com/",
})


def fetch_rows(codes):
    out = {}
    for i in range(0, len(codes), 50):
        chunk = codes[i:i + 50]
        flt = "(SECURITY_CODE in (" + ",".join(f'"{c}"' for c in chunk) + "))"
        for attempt in range(3):
            try:
                r = S.get(URL, params={
                    "reportName": "RPT_F10_BASIC_ORGINFO",
                    "columns": "SECURITY_CODE,PROVINCE,EM2016",
                    "filter": flt, "pageNumber": 1, "pageSize": 100,
                    "source": "HSF10", "client": "PC"}, timeout=25)
                data = ((r.json().get("result") or {}).get("data") or [])
                for row in data:
                    out[str(row.get("SECURITY_CODE"))] = row
                print(f"  批次 {i//50+1}: 取到 {len(data)}/{len(chunk)}")
                break
            except Exception as e:
                print(f"  批次 {i//50+1} 第{attempt+1}次失败: {type(e).__name__} {str(e)[:60]}")
                time.sleep(2)
        time.sleep(0.4)
    return out


def main():
    d = json.loads((BASE / "section_data.json").read_text("utf-8"))
    extra_f = BASE / "stock_extra.json"
    raw = json.loads(extra_f.read_text("utf-8"))
    targets = raw.get("targets", raw)
    date = d["cur_date"]
    codes = [c["code"] for c in d["cur_cards"] + d["his_cards"]]
    codes.extend(d.get("rival_profile_codes", []))
    codes.extend(d.get("guide_profile_codes", []))
    codes = list(dict.fromkeys(codes))
    need = [c for c in codes if not (targets.get(c) or {}).get("region")
            or not (targets.get(c) or {}).get("industry")]
    print(f"今日卡、输赢对手及指引龙头 {len(codes)} 只,待补 {len(need)} 只")
    rows = fetch_rows(need)

    n_region = n_ind = 0
    for code, row in rows.items():
        t = targets.setdefault(code, {"industry": "", "region": "", "concepts": []})
        province = (row.get("PROVINCE") or "").strip()
        if province.endswith("板块"):
            province = province[:-2]
        em2016 = (row.get("EM2016") or "").strip()
        segs = [x for x in em2016.split("-") if x]
        industry = segs[1] if len(segs) > 1 else (segs[0] if segs else "")
        if province and not t.get("region"):
            t["region"] = province
            n_region += 1
        if industry and not t.get("industry"):
            t["industry"] = industry
            n_ind += 1

    src = raw.get("_src") or "emweb"
    if not str(src).endswith("+dc"):
        src = f"{src}+dc"
    extra_f.write_text(json.dumps({"_date": date, "_src": src, "targets": targets},
                                  ensure_ascii=False), "utf-8")
    miss_r = [c for c in codes if not (targets.get(c) or {}).get("region")]
    miss_i = [c for c in codes if not (targets.get(c) or {}).get("industry")]
    print(f"补齐地域 {n_region} 只 / 行业 {n_ind} 只;仍缺地域 {len(miss_r)} 只,缺行业 {len(miss_i)} 只")
    if miss_r:
        print("  缺地域:", miss_r[:12], "..." if len(miss_r) > 12 else "")
    if miss_i:
        print("  缺行业:", miss_i[:12], "..." if len(miss_i) > 12 else "")


if __name__ == "__main__":
    main()
