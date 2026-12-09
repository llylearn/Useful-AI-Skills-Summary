#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
今日封板时间线 Excel 生成器
- 数据: 东财涨停池(封住的) + 炸板池(封过没封住的), 含 fbt 首次封板时间/zbc 炸板次数/hybk 行业
- 漏单: 腾讯分时, 封板状态(价格==涨停价)下分钟成交量>0 记"漏单"
- 炸板: 封板后价格跌破涨停价记"炸板"; 重新封上记"回封"
- 输出: ~/Documents/A/大A/每日复盘/YYYY/M月/D/封板时间线_YYYY-MM-DD.xlsx
- 无参数 = 今天; 若今天是休市日(接口回退到最近交易日)直接 exit 1 不生成
用法: python3 ~/.hermes/scripts/zt_timeline_excel.py [YYYYMMDD]
"""
import json
import os
import re
import sys
import time
import statistics
import urllib.request
import datetime

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

try:
    import zt_linkage  # 最高板/历史高标联动(sheet2), 见 zt_linkage.py
except ImportError:  # 被外部脚本用 spec 载入时脚本目录不在 sys.path
    import os as _os
    import sys as _sys
    _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
    import zt_linkage

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
REF = "https://quote.eastmoney.com/"
PUSH2EX = "https://push2ex.eastmoney.com/getTopic{pool}Pool?ut=7eea3edcaed734bea9cbfc24409ed989&dpt=wz.ztzt&Pageindex=0&pagesize=600&sort=fbt%3Aasc&date={date}"
MINUTE = "https://ifzq.gtimg.cn/appstock/app/minute/query?code={code}"
# 新浪1分钟K线: 支持回看历史日期(腾讯分时接口不支持历史, 带date参数仍返回最近交易日)
SINA_KLINE = ("https://quotes.sina.cn/cn/api/jsonp_v2.php/var%20_=/CN_MarketDataService."
              "getKLineData?symbol={symbol}&scale=1&ma=no&datalen=600")


def fetch_sina_minute(code, date):
    """新浪1分钟K线 → 腾讯分时格式 rows ["0930 11.57 4817 5573269.00", ...]
    仅保留目标日期的行; 成交量已累加成累计量(手), 金额累加成累计额(元)——
    新浪返回的是分钟增量, 必须累加还原成腾讯分时的累计量口径,
    否则 analyze_minute 的 vol_delta = 相邻差值 会算成"增量的增量"(漏单全错)。
    """
    symbol = ("sh" if code.startswith(("6", "9")) else
              "bj" if code.startswith(("8", "4", "92")) else "sz") + code
    url = SINA_KLINE.format(symbol=symbol)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": "https://finance.sina.com.cn/"})
        with urllib.request.urlopen(req, timeout=15) as r:
            txt = r.read().decode("utf-8")
        import re
        m = re.search(r"\((\[.*\])\)", txt)
        data = json.loads(m.group(1)) if m else []
    except Exception:
        return []
    rows = []
    cum_vol = 0  # 腾讯分时口径是累计量, 新浪是分钟增量 → 这里累加还原成累计量
    cum_amt = 0.0
    for d in data:
        if not d.get("day", "").startswith(date[:4] + "-" + date[4:6] + "-" + date[6:8]):
            continue
        t = d["day"][11:13] + d["day"][14:16]
        price = float(d["close"])
        cum_vol += int(float(d.get("volume", 0))) // 100  # 股 → 手, 累加成累计量
        cum_amt += float(d.get("amount", 0))
        rows.append(f"{t} {price:.2f} {cum_vol} {cum_amt:.2f}")
    rows.sort()
    return rows


REGION_API = ("https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPT_F10_BASIC_ORGINFO"
              "&columns=SECURITY_CODE,SECURITY_NAME_ABBR,PROVINCE,ADDRESS,REG_ADDRESS"
              "&filter={flt}&pageNumber=1&pageSize=500&sortTypes=-1&sortColumns=SECURITY_CODE")


# 园区/片区类后缀噪声词: 城市名切出后从尾部反复剥掉(2026-09-24 实测: "丹阳经济开发区"→
# 丹阳经济、"平潭综合实验区"→平潭综合实验、"西安曲江新区"→西安曲江、
# "宿迁生态化工科技产业园"→空、"自由贸易试验区昆明片区"→空)
CITY_NOISE = ("经济技术开发区", "经济开发区", "高新技术产业开发区", "高新技术开发区",
              "自由贸易试验区", "自由贸易区", "自贸试验区", "自贸区",
              "开发区", "高新区", "经开区", "新区", "产业园", "工业园区", "工业园",
              "科技园", "科教园", "园区", "片区", "综合实验区", "实验区", "试验区",
              "经济", "生态", "化工", "科技", "产业", "综合", "高新", "技术", "开发",
              "工业", "临港", "曲江", "行政商务区", "商务区")
# 同一地不同写法归一(注册地写法不统一 → sheet3 会拆成两列)
CITY_ALIAS = {"平潭": "平潭县", "平潭综合实验区": "平潭县"}

# 地级行政区名单(地级市/自治州/盟/地区, 2026-09-29 取自 modood/Administrative-divisions-of-China
# 的省市二级数据, 342 条)。只用于"前缀消解": 地址里园区/自贸区名把城市切坏时(长春净月高新技术
# 产业开发区→长春净月, 自由贸易试验区昆明片区→空), 先看地址开头是不是某个已知地级市名。
CITY_PREFIX = (
    "石家庄市", "唐山市", "秦皇岛市", "邯郸市", "邢台市", "保定市", "张家口市", "承德市", "沧州市", "廊坊市", "衡水市", "太原市",
    "大同市", "阳泉市", "长治市", "晋城市", "朔州市", "晋中市", "运城市", "忻州市", "临汾市", "吕梁市", "呼和浩特市", "包头市",
    "乌海市", "赤峰市", "通辽市", "鄂尔多斯市", "呼伦贝尔市", "巴彦淖尔市", "乌兰察布市", "兴安盟", "锡林郭勒盟", "阿拉善盟", "沈阳市", "大连市",
    "鞍山市", "抚顺市", "本溪市", "丹东市", "锦州市", "营口市", "阜新市", "辽阳市", "盘锦市", "铁岭市", "朝阳市", "葫芦岛市",
    "长春市", "吉林市", "四平市", "辽源市", "通化市", "白山市", "松原市", "白城市", "延边朝鲜族自治州", "哈尔滨市", "齐齐哈尔市", "鸡西市",
    "鹤岗市", "双鸭山市", "大庆市", "伊春市", "佳木斯市", "七台河市", "牡丹江市", "黑河市", "绥化市", "大兴安岭地区", "南京市", "无锡市",
    "徐州市", "常州市", "苏州市", "南通市", "连云港市", "淮安市", "盐城市", "扬州市", "镇江市", "泰州市", "宿迁市", "杭州市",
    "宁波市", "温州市", "嘉兴市", "湖州市", "绍兴市", "金华市", "衢州市", "舟山市", "台州市", "丽水市", "合肥市", "芜湖市",
    "蚌埠市", "淮南市", "马鞍山市", "淮北市", "铜陵市", "安庆市", "黄山市", "滁州市", "阜阳市", "宿州市", "六安市", "亳州市",
    "池州市", "宣城市", "福州市", "厦门市", "莆田市", "三明市", "泉州市", "漳州市", "南平市", "龙岩市", "宁德市", "南昌市",
    "景德镇市", "萍乡市", "九江市", "新余市", "鹰潭市", "赣州市", "吉安市", "宜春市", "抚州市", "上饶市", "济南市", "青岛市",
    "淄博市", "枣庄市", "东营市", "烟台市", "潍坊市", "济宁市", "泰安市", "威海市", "日照市", "临沂市", "德州市", "聊城市",
    "滨州市", "菏泽市", "郑州市", "开封市", "洛阳市", "平顶山市", "安阳市", "鹤壁市", "新乡市", "焦作市", "濮阳市", "许昌市",
    "漯河市", "三门峡市", "南阳市", "商丘市", "信阳市", "周口市", "驻马店市", "武汉市", "黄石市", "十堰市", "宜昌市", "襄阳市",
    "鄂州市", "荆门市", "孝感市", "荆州市", "黄冈市", "咸宁市", "随州市", "恩施土家族苗族自治州", "长沙市", "株洲市", "湘潭市", "衡阳市",
    "邵阳市", "岳阳市", "常德市", "张家界市", "益阳市", "郴州市", "永州市", "怀化市", "娄底市", "湘西土家族苗族自治州", "广州市", "韶关市",
    "深圳市", "珠海市", "汕头市", "佛山市", "江门市", "湛江市", "茂名市", "肇庆市", "惠州市", "梅州市", "汕尾市", "河源市",
    "阳江市", "清远市", "东莞市", "中山市", "潮州市", "揭阳市", "云浮市", "南宁市", "柳州市", "桂林市", "梧州市", "北海市",
    "防城港市", "钦州市", "贵港市", "玉林市", "百色市", "贺州市", "河池市", "来宾市", "崇左市", "海口市", "三亚市", "三沙市",
    "儋州市", "成都市", "自贡市", "攀枝花市", "泸州市", "德阳市", "绵阳市", "广元市", "遂宁市", "内江市", "乐山市", "南充市",
    "眉山市", "宜宾市", "广安市", "达州市", "雅安市", "巴中市", "资阳市", "阿坝藏族羌族自治州", "甘孜藏族自治州", "凉山彝族自治州", "贵阳市", "六盘水市",
    "遵义市", "安顺市", "毕节市", "铜仁市", "黔西南布依族苗族自治州", "黔东南苗族侗族自治州", "黔南布依族苗族自治州", "昆明市", "曲靖市", "玉溪市", "保山市", "昭通市",
    "丽江市", "普洱市", "临沧市", "楚雄彝族自治州", "红河哈尼族彝族自治州", "文山壮族苗族自治州", "西双版纳傣族自治州", "大理白族自治州", "德宏傣族景颇族自治州", "怒江傈僳族自治州", "迪庆藏族自治州", "拉萨市",
    "日喀则市", "昌都市", "林芝市", "山南市", "那曲市", "阿里地区", "西安市", "铜川市", "宝鸡市", "咸阳市", "渭南市", "延安市",
    "汉中市", "榆林市", "安康市", "商洛市", "兰州市", "嘉峪关市", "金昌市", "白银市", "天水市", "武威市", "张掖市", "平凉市",
    "酒泉市", "庆阳市", "定西市", "陇南市", "临夏回族自治州", "甘南藏族自治州", "西宁市", "海东市", "海北藏族自治州", "黄南藏族自治州", "海南藏族自治州", "果洛藏族自治州",
    "玉树藏族自治州", "海西蒙古族藏族自治州", "银川市", "石嘴山市", "吴忠市", "固原市", "中卫市", "乌鲁木齐市", "克拉玛依市", "吐鲁番市", "哈密市", "昌吉回族自治州",
    "博尔塔拉蒙古自治州", "巴音郭楞蒙古自治州", "阿克苏地区", "克孜勒苏柯尔克孜自治州", "喀什地区", "和田地区", "伊犁哈萨克自治州", "塔城地区", "阿勒泰地区",
)


PROV_NAMES = ("北京", "天津", "上海", "重庆", "河北", "山西", "辽宁", "吉林", "黑龙江",
              "江苏", "浙江", "安徽", "福建", "江西", "山东", "河南", "湖北", "湖南",
              "广东", "海南", "四川", "贵州", "云南", "陕西", "甘肃", "青海", "台湾")


def match_city_prefix(s):
    """返回 s 开头能匹配到的最长地级行政区名(只在开头匹配, 避免把"杭州市南京路"误判成南京市)。
    地级市名"长春市"也要能匹配地址里的"长春净月高新技术产业开发区"(不带"市"字)。"""
    best = ""
    for c in CITY_PREFIX:
        cands = (c, c[:-1]) if c.endswith("市") and len(c) > 2 else (c,)
        for cand in cands:
            if len(cand) > len(best) and s.startswith(cand):
                best = cand
    return best


def city_from_rest(rest):
    """从"省名之后"的地址片段切出城市名: 清掉括号/自贸区前缀噪声 → 取到第一个行政区后缀
    (市/县/镇/区/园/盟/州/旗)为止的一段 → 从尾部反复剥离园区/片区噪声词。"""
    s = re.sub(r"^[)）(（,，、\s]+", "", rest or "")
    s = re.sub(r"^(自由贸易试验区|自由贸易区|自贸试验区|自贸区)", "", s)
    # 兵团写法"博州第五师双河市"→ 切掉到"第X师"为止, 否则城市会被切成"博州第五师双河市"
    s = re.sub(r"^.*?第[\u4e00-\u9fa5]{1,3}师", "", s)
    hit = match_city_prefix(s)  # 地级市名在前 → 直接用它(园区/片区名不会污染)
    if hit:
        return hit
    m = re.search(r"[市县镇区园盟州旗]", s)
    if not m:
        return ""
    seg = s[:m.start() + 1]
    changed = True
    while changed:
        changed = False
        for noise in CITY_NOISE:
            if seg.endswith(noise) and len(seg) > len(noise):
                seg = seg[:-len(noise)]
                changed = True
                break
    seg = seg.strip()
    # 城市名必须整段是 2-10 个汉字: 地址缺省/市前缀时会一路吃到街道("张杨路707号二层西区")
    if not re.fullmatch(r"[\u4e00-\u9fa5]{2,10}", seg):
        return ""
    return seg


def norm_city(prov, city):
    """城市名显示归一: 直辖市只显省名; 缺后缀的补"市"(成都→成都市, 昆明→昆明市, 丹阳→丹阳市),
    否则同一城市在 sheet3 会被拆成两列。注意 州 只认"自治州"(广州/常州/福州这类州字结尾的市
    不能当成已有后缀, 否则漏掉"市"字)。"""
    if not city:
        return ""
    if city == prov:
        return city
    if city in CITY_ALIAS:
        return CITY_ALIAS[city]
    if re.search(r"(市|县|区|镇|园|盟|旗|自治州|地区)$", city):
        return city
    return city + "市"


def parse_region(address, fallback_prov):
    """从注册地址同时解析(省, 市)。以东财 PROVINCE 兜底(该字段可能与地址不一致,
    如注册地/办公地分离: 融发核电 PROVINCE=四川 但地址在山东烟台)。
    规则: 直辖市/自治区前缀 → 省; 找'XX省' → 省; 无省字 → 用兜底省;
    城市取省后第一个'市'/'县', 无则取地址开头地名(如'哈尔滨经开区'→哈尔滨)。
    """
    if not address:
        return fallback_prov or "", ""
    # 去掉"中国/中华人民共和国"前缀, 否则"中国上海市徐汇区..." 的直辖市判定会落到省名分支,
    # 城市被错切成"市徐汇"(2026-09-22 龙旗科技实测)
    a = re.sub(r"^(中华人民共和国|中国)", "", address)
    # 直辖市
    for muni in ("北京", "上海", "天津", "重庆"):
        if a.startswith(muni):
            return muni, muni
    # 自治区/特别行政区(地址常直接写"新疆库尔勒..."不带"自治区"后缀)
    for name in ("内蒙古", "广西", "西藏", "宁夏", "新疆", "香港", "澳门"):
        if a.startswith(name):
            rest = re.sub(r"^(壮族|维吾尔|回族|蒙古)?自治区|特别行政区", "", a[len(name):])
            return name, norm_city(name, city_from_rest(rest) or (name if a[len(name):] and not rest else ""))
    # 地址开头就是地级市名(如"长春市净月区…吉林省金融大厦…")→ 城市以开头这个为准;
    # 后面的"吉林省金融大厦/吉林大学"这类词会让省扫描取到错误的省位置 → 城市被切空(2026-10-09 金圆股份实测)
    lead = match_city_prefix(a)
    if lead and lead not in PROV_NAMES:  # "吉林省…" 会被去掉"市"的候选"吉林"命中 → 必须排除省名
        nxt = a[len(lead):len(lead) + 1]
        if lead.endswith(("市", "盟", "地区", "自治州")) or nxt not in ("路", "街", "道", "巷", "村"):
            return fallback_prov or "", norm_city(fallback_prov or "", lead)
    # "XX省" → 省, 取省后第一个市/县 (用省级行政区名单匹配, 避免"中华人民共和国江西省"被
    # 正则吞成"共和国江西省"; 多省名并存时取地址中最靠前的, 如凯瑞德"湖北省荆门市...,北京市..."
    # 注册主体是湖北, 北京只是后补办公地址)
    m = None
    for pn in PROV_NAMES:
        idx = a.find(pn)
        if idx >= 0 and (m is None or idx < m.start()):
            m = re.search(re.escape(pn), a)
    if m:
        prov = m.group(0)
        if prov in ("北京", "天津", "上海", "重庆"):  # 直辖市只显省名(含"中国(上海)自由贸易试验区…"这类写法)
            return prov, prov
        rest_raw = a[m.end():]
        # 省名本身就是地级市名(吉林市…)时, 后面的"市"属于城市名, 不能当省后缀吞掉,
        # 否则 rest 变"经济技术开发区…" → 城市被切成"经济市"(2026-10-09 吉林化纤实测)
        if rest_raw.startswith("市") and (prov + "市") in CITY_PREFIX:
            return prov, prov + "市"
        rest = re.sub(r"^(省|市|壮族自治区|维吾尔自治区|回族自治区|自治区|特别行政区)", "", rest_raw)
        return prov, norm_city(prov, city_from_rest(rest))
    # 无省字: 用兜底省, 提取地址开头城市名
    return fallback_prov or "", norm_city(fallback_prov or "", city_from_rest(a))


def fetch_regions(codes):
    """批量拉取地域(省/市)。东财 F10 接口, 每次最多约 50 个代码, 分批。返回 {code: (省, 市)}。
    注意: 用 REG_ADDRESS(注册地址)而非 ADDRESS(办公地址)解析——楚天龙 ADDRESS=北京
    (办公地)但 REG_ADDRESS=广东东莞(注册地), 用户要注册地归属。
    """
    import urllib.parse
    result = {}
    for i in range(0, len(codes), 40):
        chunk = codes[i:i + 40]
        flt = urllib.parse.quote('(SECURITY_CODE in ("' + '","'.join(chunk) + '"))')
        try:
            d = fetch(REGION_API.format(flt=flt), referer="https://quote.eastmoney.com/")
            rows = (d.get("result") or {}).get("data") or []
            for r0 in rows:
                code = r0.get("SECURITY_CODE", "")
                addr = r0.get("REG_ADDRESS") or r0.get("ADDRESS") or ""
                prov, city = parse_region(addr, r0.get("PROVINCE", "") or "")
                result[code] = (prov, city)
        except Exception:
            pass
        time.sleep(0.2)
    return result


# 东财二级行业(hybk) → 申万一级大行业 映射 (2026-08-26, 覆盖涨停池常见值)
HYBK2BIG = {
    "中药Ⅱ": "医药生物", "化学制药": "医药生物", "医疗器械": "医药生物",
    "医疗服务": "医药生物", "医药商业": "医药生物", "生物制品": "医药生物",
    "化学原料": "基础化工", "化学制品": "基础化工", "化学纤维": "基础化工",
    "塑料": "基础化工", "橡胶": "基础化工", "农化制品": "基础化工",
    "非金属材料": "基础化工", "电子化学": "基础化工",
    "半导体": "电子", "消费电子": "电子", "光学光电": "电子",
    "元件": "电子", "其他电子": "电子",
    "计算机设": "计算机", "软件开发": "计算机", "IT服务": "计算机",
    "通信设备": "通信", "通信服务": "通信",
    "工业金属": "有色金属", "贵金属": "有色金属", "小金属": "有色金属",
    "能源金属": "有色金属", "金属新材料": "有色金属",
    "工程机械": "机械设备", "专用设备": "机械设备", "通用设备": "机械设备",
    "自动化设备": "机械设备", "轨交设备": "机械设备", "仪器仪表": "机械设备",
    "能源设备": "机械设备",
    "汽车零部": "汽车", "乘用车": "汽车", "商用车": "汽车", "汽车服务": "汽车",
    "摩托车": "汽车",
    "电池": "电力设备", "光伏设备": "电力设备", "风电设备": "电力设备",
    "电网设备": "电力设备", "电机": "电力设备", "其他电源": "电力设备",
    "电力": "公用事业", "燃气Ⅱ": "公用事业", "水务Ⅱ": "公用事业",
    "煤炭开采": "煤炭", "焦炭Ⅱ": "煤炭",
    "石油开采": "石油石化", "油服工程": "石油石化", "炼化及贸易": "石油石化",
    "普钢": "钢铁", "特钢Ⅱ": "钢铁", "冶钢原料": "钢铁",
    "基础建设": "建筑装饰", "专业工程": "建筑装饰", "房屋建设": "建筑装饰",
    "装修装饰": "建筑装饰", "工程咨询": "建筑装饰",
    "水泥": "建筑材料", "玻璃玻纤": "建筑材料", "装修建材": "建筑材料",
    "白酒Ⅱ": "食品饮料", "非白酒": "食品饮料", "饮料乳品": "食品饮料",
    "食品加工": "食品饮料", "休闲食品": "食品饮料", "调味发酵品": "食品饮料",
    "预加工食品": "食品饮料",
    "种植业": "农林牧渔", "渔业": "农林牧渔", "林业": "农林牧渔",
    "饲料": "农林牧渔", "农产品加工": "农林牧渔", "养殖业": "农林牧渔",
    "动物保健": "农林牧渔",
    "纺织制造": "纺织服饰", "服装家纺": "纺织服饰", "饰品": "纺织服饰",
    "家居用品": "轻工制造", "造纸": "轻工制造", "包装印刷": "轻工制造",
    "文娱用品": "轻工制造",
    "白色家电": "家用电器", "黑色家电": "家用电器", "小家电": "家用电器",
    "厨卫电器": "家用电器", "家电零部": "家用电器",
    "游戏Ⅱ": "传媒", "广告营销": "传媒", "影视院线": "传媒",
    "数字媒体": "传媒", "出版": "传媒", "社交Ⅱ": "传媒",
    "航天装备": "国防军工", "航空装备": "国防军工", "地面兵装": "国防军工",
    "航海装备": "国防军工", "军工电子": "国防军工",
    "物流": "交通运输", "铁路公路": "交通运输", "航空机场": "交通运输",
    "航运港口": "交通运输", "公交": "交通运输",
    "证券Ⅱ": "非银金融", "保险Ⅱ": "非银金融", "多元金融": "非银金融",
    "国有大型银行": "银行", "股份制银行": "银行", "城商行": "银行", "农商行": "银行",
    "房地产开发": "房地产", "房地产服务": "房地产",
    "一般零售": "商贸零售", "专业连锁": "商贸零售", "贸易Ⅱ": "商贸零售",
    "互联网电商": "商贸零售",
    "旅游及景区": "社会服务", "酒店餐饮": "社会服务", "教育": "社会服务",
    "专业服务": "社会服务", "体育Ⅱ": "社会服务",
    "环境治理": "环保", "环保设备": "环保",
    "个护用品": "美容护理", "化妆品": "美容护理", "医疗美容": "美容护理",
    "综合Ⅱ": "综合",
}


def big_industry(hybk):
    """hybk(东财二级行业, 可能带Ⅱ/截断) → 申万一级大行业; 未知归'其他'"""
    if not hybk:
        return "其他"
    if hybk in HYBK2BIG:
        return HYBK2BIG[hybk]
    # 尝试去掉 Ⅱ/Ⅲ 后缀再查
    for suf in ("Ⅱ", "Ⅲ", "I", "II", "III"):
        if hybk.endswith(suf) and hybk[:-len(suf)] in HYBK2BIG:
            return HYBK2BIG[hybk[:-len(suf)]]
    return "其他"


def fetch(url, referer=None, retries=3):
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Referer": referer or REF,
                "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=15) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    import gzip as _gzip
                    raw = _gzip.decompress(raw)
                return json.loads(raw.decode("utf-8", "replace"))
        except Exception as e:
            if i == retries - 1:
                raise
            time.sleep(1.0 + i)
    return None


def to_qq_code(c):
    if c.startswith(("6", "9")):
        return "sh" + c
    if c.startswith(("8", "4", "92")):
        return "bj" + c
    return "sz" + c


def fmt_hms(v):
    """92500 -> '09:25'  (涨停池 fbt/lbt 是 HHMMSS 数字)"""
    s = str(int(v)).zfill(6)
    return f"{s[0:2]}:{s[2:4]}"


def fmt_min(t):
    """'0930' -> '09:30'"""
    return f"{t[0:2]}:{t[2:4]}"


def to_minutes(hhmm):
    """'09:58' -> 598"""
    return int(hhmm[0:2]) * 60 + int(hhmm[3:5])


def add_minutes(hhmm, delta):
    """'10:21' + 1 -> '10:22'"""
    h, m = int(hhmm[0:2]), int(hhmm[3:5])
    total = h * 60 + m + delta
    return f"{total // 60:02d}:{total % 60:02d}"


ZT_EPS = 0.011  # 涨停价容差(东财/腾讯涨停价可能差1分钱)
BIG_LEAK_MIN = 10000  # 大漏单阈值(手): 分时背离里漏单量≥10000手才计入资金流出


def analyze_minute(code, zt_price, fbt_min, zbc=0, rows=None):
    """腾讯分时分析, 返回事件列表 [(HH:MM, 类型), ...]
    类型: 封板/炸板/漏单/回封
    rows: 可选, 外部传入的历史分时行(新浪格式), 缺省时实时拉取腾讯分时
    (注意: 腾讯分时接口不支持回看历史日期, 回看历史必须用 fetch_sina_minute)
    漏单屏蔽窗口(窗口内的放量不算漏单, 也不参与最大漏单量选取):
      - 首封后 2 分钟(T+1、T+2, T=接口 fbt 分钟)
      - 回封后 2 分钟(T+1、T+2)
      - 炸板前 2 分钟(T-1、T-2)与炸板后 2 分钟(T+1、T+2)
    """
    if rows is None:
        try:
            d = fetch(MINUTE.format(code=to_qq_code(code)), referer="https://gu.qq.com/")
            rows = d["data"][to_qq_code(code)]["data"]["data"]
        except Exception:
            return [(fbt_min, "封板")]  # 分时获取失败, 至少保留接口封板时间

    # 第一遍: 解析 + 收集全天分钟量(漏单阈值用全天活跃度)
    parsed = []  # (t, price, vol_delta)
    all_vols = []
    prev_price = None
    prev_vol = None
    for r in rows:
        parts = r.split()
        if len(parts) < 4:
            continue
        t, price = parts[0], float(parts[1])
        cum_vol = float(parts[2])
        vol_delta = (cum_vol - prev_vol) if prev_vol is not None else 0.0
        parsed.append((t, price, vol_delta))
        all_vols.append(vol_delta)
        prev_price, prev_vol = price, cum_vol

    leak_th = (statistics.median(all_vols) * 20) if all_vols else 0.0
    LEAK_MAX = 3  # 每只股票最多记 3 个最大漏单

    # 预扫描: 收集所有炸板分钟(价格从涨停跌破)
    zb_list = []
    prev_price = None
    for t, price, _ in parsed:
        if t == "0930" or prev_price is None:
            prev_price = price
            continue
        if abs(price - zt_price) >= ZT_EPS and abs(prev_price - zt_price) < ZT_EPS:
            zb_list.append(to_minutes(fmt_min(t)))
        prev_price = price

    fbt_minute = to_minutes(fbt_min)

    def in_zb_window(m):
        """炸板前后 2 分钟内(T±1、T±2)"""
        for zb in zb_list:
            if 1 <= m - zb <= 2 or 1 <= zb - m <= 2:
                return True
        return False

    events = []
    leaks = []  # (HH:MM, 分钟量) 待截断
    # 首次封板直接用接口 fbt(含竞价封板, 分时看不到 9:25)
    events.append((fbt_min, "封板"))
    prev_price = None
    prev_vol = None
    first_price = parsed[0][1] if parsed else None
    # 开盘(9:30)即涨停 → 竞价已封板, 分时首分钟起就是封板状态
    has_sealed = first_price is not None and abs(first_price - zt_price) < ZT_EPS
    last_reseal = None  # 最近一次分时回封的分钟数
    for t, price, vol_delta in parsed:
        if t == "0930":
            prev_price, prev_vol = price, prev_vol  # 9:30 含竞价量不算漏单
            continue
        if prev_price is None:
            prev_price, prev_vol = price, prev_vol
            continue
        at_zt = abs(price - zt_price) < ZT_EPS
        was_at_zt = abs(prev_price - zt_price) < ZT_EPS
        if at_zt:
            if not has_sealed:
                has_sealed = True  # 首次封板确认, 时间以接口 fbt 为准
                # fbt 早于分时首次涨停且该股炸过(zbc>0) → 秒级封板被分钟价丢失, 实为回封;
                # zbc=0 是分钟价延迟确认封板, 不是回封, 不更新 last_reseal
                if zbc > 0 and to_minutes(fmt_min(t)) > fbt_minute:
                    events.append((fmt_min(t), "回封"))
                    last_reseal = to_minutes(fmt_min(t))
            elif not was_at_zt:
                events.append((fmt_min(t), "回封"))
                last_reseal = to_minutes(fmt_min(t))
            elif vol_delta > leak_th and vol_delta >= 10000:
                m = to_minutes(fmt_min(t))
                # 三个屏蔽窗口: 首封后2分钟 / 回封后2分钟 / 炸板前后2分钟
                if m > fbt_minute + 2 \
                        and (last_reseal is None or m - last_reseal > 2) \
                        and not in_zb_window(m):
                    leaks.append((fmt_min(t), vol_delta))
        else:
            if was_at_zt:
                events.append((fmt_min(t), "炸板"))
        prev_price, prev_vol = price, vol_delta
    # 漏单: 相邻分钟(差≤1)合并为一个聚合点, 取组内量最大的分钟为代表;
    # 合并后的聚合点按量降序取前 LEAK_MAX 个, 再按时间还原顺序
    leaks.sort()  # 按时间升序
    merged = []
    for t, v in leaks:
        if merged and to_minutes(t) - to_minutes(merged[-1][0]) <= 1:
            if v > merged[-1][1]:  # 组内保留量最大的分钟
                merged[-1] = (t, v)
        else:
            merged.append((t, v))
    merged.sort(key=lambda x: -x[1])
    # 剔除 < 该股最大漏单量一半的节点(只保留显著漏单)
    if merged:
        max_v = merged[0][1]
        merged = [m for m in merged if m[1] >= max_v * 0.5]
    for t, v in sorted(merged[:LEAK_MAX]):
        # 大漏单(量≥10000手)单独标橙, 分时背离里也当日资金流出信号
        events.append((t, "大漏单" if v >= BIG_LEAK_MIN else "漏单"))
    events.sort()
    return events


def build_divergence(records, window=5):
    """分时背离(资金卡位): 下跌股(炸板/大漏单)资金流出 → 上涨股(封板/回封)资金流入。
    **全局配对(2026-08-26 用户要求)**: 每只股票在整个 sheet 中只出现一次;
    每只上涨股只归给时间最接近的下跌股(|Δt| ≤ window, 默认±5分钟),
    下跌股行列出所有归给它的上涨股(按时间接近度升序)。
    例: 迪阿股份封板, 益佰制药炸板比汉森制药更接近它 → 迪阿只出现在益佰制药行。
    返回 [(时间, [(下跌股, 行业, 类型)...], [(上涨股, 类型, 分钟)...]), ...] 按时间升序。
    规则: 同股自我拉锯剔除(上涨股不配给自己); 下跌股多事件取最早、类型合并;
    上涨股多事件(封板+回封)取差最小的那个(如万泰生物 09:37封板+09:38回封,
    日盈电子 09:38 炸板 → 显示回封@09:38); 无上涨股配对的下跌股不显示。
    """
    ev_idx = {}  # 分钟 -> [(名称, 行业, 类型)]
    for code, name, hybk, result, evs, lbc in records:
        for t, typ in evs:
            if typ in ("封板", "炸板", "回封", "大漏单"):
                ev_idx.setdefault(to_minutes(t), []).append((name, hybk, typ))
    # 下跌股聚合: 名称 -> [最早分钟, 行业, 类型集合] (按分钟升序遍历, 首见即最早)
    down_stock = {}
    for m in sorted(ev_idx):
        if m < 570:  # 9:30 前(竞价一字板)不算盘中背离
            continue
        for n, h, typ in ev_idx[m]:
            if typ in ("炸板", "大漏单"):
                if n not in down_stock:
                    down_stock[n] = [m, h, {typ}]
                else:
                    down_stock[n][2].add(typ)
    if not down_stock:
        return []
    # 上涨事件全列表: (名称, 类型, 分钟)
    up_events = []
    for m in sorted(ev_idx):
        if m < 570:
            continue
        for n, h, typ in ev_idx[m]:
            if typ in ("封板", "回封"):
                up_events.append((n, typ, m))
    # 每只上涨股: 选差最小的下跌股(≤window, 排除同股拉锯)
    up_match = {}  # 名称 -> (下跌股名, 类型, 分钟, dist)
    for n, typ, mm in up_events:
        best = None
        for dn, (dm, dh, dt) in down_stock.items():
            if dn == n:  # 自己流出自己回封 = 拉锯, 非资金切换
                continue
            dist = abs(mm - dm)
            if dist <= window and (best is None or dist < best[0]):
                best = (dist, dn, typ, mm)
        if best:
            dist, dn, typ, mm = best
            if n not in up_match or dist < up_match[n][3]:
                up_match[n] = (dn, typ, mm, dist)
    # 下跌股 -> 归来的上涨股列表
    down_up = {dn: [] for dn in down_stock}
    for n, (dn, typ, mm, dist) in up_match.items():
        down_up[dn].append((n, typ, mm, dist))
    rows = []
    for dn in sorted(down_stock, key=lambda x: (down_stock[x][0], x)):
        m, h, typs = down_stock[dn]
        ups = sorted(down_up[dn], key=lambda x: (x[3], x[0]))
        if not ups:
            continue  # 无上涨股配对, 不显示该下跌股
        down_u = [(dn, h, "+".join(sorted(typs)))]
        up = [(n, typ, mm) for n, typ, mm, _ in ups]
        rows.append((m, down_u, up))
    return rows


def main():
    date = sys.argv[1] if len(sys.argv) > 1 else datetime.date.today().strftime("%Y%m%d")
    date_dash = f"{date[0:4]}-{date[4:6]}-{date[6:8]}"

    d_zt = fetch(PUSH2EX.format(pool="ZT", date=date))["data"]
    d_zb = fetch(PUSH2EX.format(pool="ZB", date=date))["data"]
    zt = (d_zt or {}).get("pool") or []
    zb = (d_zb or {}).get("pool") or []
    # 无参(默认)跑法 = "今天": 接口对非交易日的请求会回退到最近交易日(返回 qdate),
    # 若 qdate != 请求日说明今天不是交易日 → 直接退出, 否则会生成一个"文件名是周末、
    # 内容却是上一个交易日"的假文件(2026-09-12 周六实测踩到)
    qdate = str((d_zt or {}).get("qdate") or "")
    if len(sys.argv) == 1 and qdate and qdate != date:
        print(f"今天({date})非交易日(接口回退到最近交易日 {qdate}), 不生成文件", file=sys.stderr)
        sys.exit(1)
    if not zt and not zb:
        print("涨停池/炸板池均为空, 可能非交易日或接口异常", file=sys.stderr)
        sys.exit(1)
    print(f"涨停池 {len(zt)} 只, 炸板池 {len(zb)} 只")

    records = []  # (代码, 名称, 行业, 结果, 事件list, 连板数)
    codes = []    # 与 records 顺序一致的代码列表(用于区域分类)
    code_info = {}  # code -> (名称, 行业, 连板数)  (区域 sheet 用, 不受排序影响)
    minute_rows = {}   # code -> 分时原始行(联动表用)
    prev_closes = {}   # code -> 昨收(联动表红绿判定的基准)
    limit_prices = {}  # code -> 涨停价×1000(联动表反推跌停价用)
    # ZT_LIVE_DATE: 盘前/收盘后重跑上一交易日时，用它把该日当作「当天」走腾讯实时通道
    today = os.environ.get("ZT_LIVE_DATE") or datetime.date.today().strftime("%Y%m%d")
    use_history = (date != today)  # 历史日期: 腾讯分时不支持回看, 走新浪1分钟K线
    for s in zt:
        zt_price = s["p"] / 1000.0  # 东财池 p 是价格×1000
        fbt_min = fmt_hms(s["fbt"])
        lbc = s.get("lbc", 1)
        result = f"封住 {lbc} 板" + (f"(炸{s['zbc']}次)" if s.get("zbc") else "")
        pc = None
        if use_history:
            hist = fetch_sina_minute(s["c"], date)
            events = analyze_minute(s["c"], zt_price, fbt_min, s.get("zbc", 0), rows=hist)
        else:
            try:
                hist, pc = zt_linkage.qq_minute(s["c"])
            except Exception:  # noqa: BLE001 - 分时失败退回脚本内原有拉取
                hist = None
            events = analyze_minute(s["c"], zt_price, fbt_min, s.get("zbc", 0), rows=hist)
        minute_rows[s["c"]] = hist or []
        prev_closes[s["c"]] = pc if pc else round(
            s["p"] / 1000.0 / (1 + (s.get("zdp") or 0.0) / 100.0), 2)
        limit_prices[s["c"]] = s["p"]  # 封住股最新价即涨停价
        # 秒板秒炸: 分钟价捕捉不到炸板, 用 lbt(最后封板时间)补回封
        if s.get("zbc") and "回封" not in [t for _, t in events] and s.get("lbt"):
            events.append((fmt_hms(s["lbt"]), "回封"))
            events.sort()
        records.append((s["c"], s["n"], s.get("hybk", ""), result, events, lbc))
        codes.append(s["c"])
        code_info[s["c"]] = (s["n"], s.get("hybk", ""), lbc)
        time.sleep(0.15)
    for s in zb:
        zt_price = s.get("ztp", 0) / 1000.0 or s.get("p", 0) / 1000.0
        fbt_min = fmt_hms(s["fbt"])
        lbc = 0  # 炸板池: 今天没封住, 连板已断, 统一排底部
        result = f"炸板(炸{s.get('zbc', 0)}次)"
        pc = None
        if use_history:
            hist = fetch_sina_minute(s["c"], date)
            events = analyze_minute(s["c"], zt_price, fbt_min, s.get("zbc", 0), rows=hist)
        else:
            try:
                hist, pc = zt_linkage.qq_minute(s["c"])
            except Exception:  # noqa: BLE001
                hist = None
            events = analyze_minute(s["c"], zt_price, fbt_min, s.get("zbc", 0), rows=hist)
        minute_rows[s["c"]] = hist or []
        prev_closes[s["c"]] = pc if pc else round(
            s["p"] / 1000.0 / (1 + (s.get("zdp") or 0.0) / 100.0), 2)
        limit_prices[s["c"]] = s.get("ztp") or s.get("p")  # 炸板池 ztp 才是涨停价
        # 秒板秒炸: 无炸板事件时, 在 fbt 后 1 分钟补近似炸板
        if s.get("zbc") and "炸板" not in [t for _, t in events]:
            events.append((add_minutes(fbt_min, 1), "炸板"))
            events.sort()
        records.append((s["c"], s["n"], s.get("hybk", ""), result, events, lbc))
        codes.append(s["c"])
        code_info[s["c"]] = (s["n"], s.get("hybk", ""), lbc)
        time.sleep(0.15)

    # 区域分类: 拉取所有上板股的 省/市
    regions = fetch_regions(codes)  # {code: (省, 市)}

    # 排序: 连板数降序, 同连板内按首次封板时间升序
    records.sort(key=lambda r: (-r[5], r[4][0][0] if r[4] else ""))

    # 时间列: 所有事件分钟(排除失败占位), 按序去重
    time_cols = []
    for _, _, _, _, evs, _ in records:
        for t, typ in evs:
            if t and typ and t not in time_cols:
                time_cols.append(t)
    time_cols.sort()

    # ---- 写 Excel ----
    wb = Workbook()
    ws = wb.active
    ws.title = "封板时间线"

    thin = Side(style="thin", color="FFD0D0D0")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)

    # 注意: 所有颜色必须带 FF alpha 前缀, 否则 openpyxl 生成 00xxxxxx 透明色,
    # Excel 忽略 alpha 位, 但 Numbers/WPS/LibreOffice 严格解析 → 显示为无填充/透明
    fill_styles = {
        "封板": PatternFill("solid", fgColor="FFC00000"),   # 红
        "炸板": PatternFill("solid", fgColor="FF2E7D32"),   # 绿
        "漏单": PatternFill("solid", fgColor="FFFFD966"),   # 黄
        "大漏单": PatternFill("solid", fgColor="FFFF8C00"),  # 深黄/橙 (量≥10000手)
        "回封": PatternFill("solid", fgColor="FF4472C4"),   # 蓝
    }
    font_styles = {
        "封板": Font(color="FFFFFFFF", bold=True, size=9),
        "炸板": Font(color="FFFFFFFF", bold=True, size=9),
        "漏单": Font(color="FF7F6000", bold=True, size=9),
        "大漏单": Font(color="FF7F3F00", bold=True, size=9),
        "回封": Font(color="FFFFFFFF", bold=True, size=9),
    }

    # 表头
    header = ["股票 (行业)", "地域", "结果"] + time_cols
    for ci, h in enumerate(header, 1):
        c = ws.cell(row=1, column=ci, value=h)
        c.font = Font(bold=True, color="FFFFFFFF", size=10)
        c.fill = PatternFill("solid", fgColor="FF404040")
        c.alignment = center
        c.border = border
    ws.row_dimensions[1].height = 22

    # 数据行
    ri = 2
    prev_lbc = None
    for code, name, hybk, result, evs, lbc in records:
        if prev_lbc is not None and lbc != prev_lbc:
            # 分组分隔行: 整行黑色, 首列标注连板数
            # 注意: fgColor 必须带 alpha(FF000000), 否则 openpyxl 生成透明黑不显示
            for ci in range(1, len(header) + 1):
                c = ws.cell(row=ri, column=ci)
                c.fill = PatternFill(patternType="solid", start_color="FF000000", end_color="FF000000")
                c.border = border
            lab = "— 炸板股 —" if lbc == 0 else f"— {lbc} 板 —"
            lc = ws.cell(row=ri, column=1, value=lab)
            lc.font = Font(color="FFFFFFFF", bold=True, size=10)
            ws.row_dimensions[ri].height = 16
            ri += 1
        ws.cell(row=ri, column=1, value=f"{name} {hybk}").font = Font(size=10)
        prov, city = regions.get(code, ("", ""))
        if prov and city and prov != city:
            region_str = f"{prov} {city}"
        elif prov:
            region_str = prov
        else:
            region_str = "未知"
        gc = ws.cell(row=ri, column=2, value=region_str)
        gc.font = Font(size=9)
        gc.alignment = center
        rc = ws.cell(row=ri, column=3, value=result)
        rc.font = Font(size=9, bold=True, color="FFC00000" if result.startswith("封住") else "FF2E7D32")
        rc.alignment = center
        ev_map = {}  # t -> [事件...], 同分钟多事件合并显示
        for t, typ in evs:
            if t and typ:
                ev_map.setdefault(t, []).append(typ)
        for ci, tcol in enumerate(time_cols, 4):
            typs = ev_map.get(tcol)
            if not typs:
                continue
            typ = "/".join(typs)
            c = ws.cell(row=ri, column=ci, value=typ)
            fill = fill_styles.get(typs[0])
            if fill:
                c.fill = fill
            c.font = font_styles.get(typs[0], Font(size=9))
            c.alignment = center
            c.border = border
        prev_lbc = lbc
        ri += 1

    # 列宽: 首列宽, 时间列窄
    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 14
    ws.column_dimensions["C"].width = 12
    for ci in range(4, len(header) + 1):
        ws.column_dimensions[ws.cell(row=1, column=ci).column_letter].width = 7.5
    ws.freeze_panes = "D2"

    # ---- Sheet2: 龙头联动 (龙头炸板后 / 老龙与历史高标翻红后的 2 分钟) ----
    moment_series = {c: zt_linkage.parse_series(r) for c, r in minute_rows.items()}
    link = zt_linkage.collect(date, records, moment_series, prev_closes,
                              is_today=not use_history, limit_prices=limit_prices)
    link_stat = zt_linkage.write_sheet(wb, date_dash, link)

    # ---- Sheet3: 分时背离(资金卡位) ----
    ws2 = wb.create_sheet("分时背离")
    div_rows = build_divergence(records)
    h2 = ["时间", "下跌股 (炸板/大漏单·资金流出)", "上涨股 (封板/回封·资金流入)"]
    for ci, h in enumerate(h2, 1):
        c = ws2.cell(row=1, column=ci, value=h)
        c.font = Font(bold=True, color="FFFFFFFF", size=10)
        c.fill = PatternFill("solid", fgColor="FF404040")
        c.alignment = center
        c.border = border
    ws2.row_dimensions[1].height = 22
    fill_down = PatternFill("solid", fgColor="FF2E7D32")   # 绿=跌
    fill_up = PatternFill("solid", fgColor="FFC00000")     # 红=涨
    for ri, (m, down, up) in enumerate(div_rows, 2):
        tc = ws2.cell(row=ri, column=1, value=f"{m // 60:02d}:{m % 60:02d}")
        tc.font = Font(bold=True, size=10)
        tc.alignment = center
        tc.border = border
        # 下跌股: 名称 行业 (类型 @HH:MM), 同分钟多只换行; 时间用该行的锚点分钟
        dc = ws2.cell(row=ri, column=2, value="\n".join(
            f"{n} {h} ({typ}@{m // 60:02d}:{m % 60:02d})" if h else f"{n} ({typ}@{m // 60:02d}:{m % 60:02d})"
            for n, h, typ in down))
        dc.font = Font(color="FFFFFFFF", size=9, bold=True)
        dc.fill = fill_down
        dc.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        dc.border = border
        # 上涨股: 名称(类型@HH:MM), 按时间接近度排序(最近的排最前), 同分钟多只换行
        uc = ws2.cell(row=ri, column=3, value="\n".join(
            f"{n}({typ}@{mm // 60:02d}:{mm % 60:02d})" for n, typ, mm in up))
        uc.font = Font(color="FFFFFFFF", size=9, bold=True)
        uc.fill = fill_up
        uc.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        uc.border = border
    ws2.column_dimensions["A"].width = 8
    ws2.column_dimensions["B"].width = 30
    ws2.column_dimensions["C"].width = 42
    ws2.freeze_panes = "A2"

    # ---- Sheet3: 地域分布 (仅区域分布) ----
    ws3 = wb.create_sheet("地域分布")

    def stock_counts(stocks):
        """统计 (封板数, 炸板数): 连板数≥1 = 封住(涨停池), 连板=0 = 炸板池"""
        fz = sum(1 for _, _, lbc in stocks if lbc >= 1)
        zb = sum(1 for _, _, lbc in stocks if lbc == 0)
        return fz, zb

    # 连板梯队: 从最高板到 1 板, 最后炸板(0)
    max_lbc = max((i[2] for v in code_info.values() for i in [v]), default=1)
    lbc_labels = [f"{n}板" for n in range(max_lbc, 1, -1)] + ["首板", "炸板"]

    # ========== 上部: 区域分布 (纵=连板天数, 一级=省份, 二级=城市) ==========
    prov_city = {}  # 省 -> 市 -> [(名称, 行业, 连板数)]
    for code, (name, hybk, lbc) in code_info.items():
        prov, city = regions.get(code, ("", ""))
        if not prov:
            prov, city = "未知", "未知"
        if not city:
            city = "其他"
        prov_city.setdefault(prov, {}).setdefault(city, []).append((name, hybk, lbc))
    provs = sorted(prov_city.keys())
    city_order = []  # [(省, 市)]
    for p in provs:
        for c in sorted(prov_city[p].keys()):
            city_order.append((p, c))
    # 表头: 第1行省份(合并), 第2行城市, 第1列"连板"
    hc = ws3.cell(row=1, column=1, value="连板天数")
    hc.font = Font(bold=True, color="FFFFFFFF", size=10)
    hc.fill = PatternFill("solid", fgColor="FF404040")
    hc.alignment = center
    hc.border = border
    # 省份合并单元格 (左右相邻省份颜色不同: 四色循环交替)
    PROV_FILLS = ["FF1F4E79", "FF7F6000", "FF375623", "FF7030A0"]  # 深蓝/棕/深绿/深紫
    CITY_FILLS = ["FFDDEBF7", "FFFFF2CC", "FFE2EFDA", "FFE4DFEC"]  # 浅蓝/浅黄/浅绿/浅紫
    col = 2
    for pi, p in enumerate(provs):
        ncity = len(prov_city[p])
        start = col
        end = col + ncity - 1
        fz, zb = stock_counts([s for cty in prov_city[p].values() for s in cty])
        c = ws3.cell(row=1, column=start, value=f"{p} (封{fz} 炸{zb})")
        c.font = Font(bold=True, color="FFFFFFFF", size=10)
        c.fill = PatternFill("solid", fgColor=PROV_FILLS[pi % len(PROV_FILLS)])
        c.alignment = center
        c.border = border
        if ncity > 1:
            ws3.merge_cells(start_row=1, start_column=start, end_row=1, end_column=end)
        col = end + 1
    # 城市行 (左右相邻城市颜色不同: 全局四色循环交替)
    col = 2
    ci = 0
    for p in provs:
        for cty in sorted(prov_city[p].keys()):
            fz, zb = stock_counts(prov_city[p][cty])
            c = ws3.cell(row=2, column=col, value=f"{cty} (封{fz} 炸{zb})")
            c.font = Font(bold=True, size=9, color="FF404040")
            c.fill = PatternFill("solid", fgColor=CITY_FILLS[ci % len(CITY_FILLS)])
            c.alignment = center
            c.border = border
            col += 1
            ci += 1
    ws3.cell(row=2, column=1, value="").fill = PatternFill("solid", fgColor="FF404040")
    ws3.cell(row=2, column=1).border = border
    # 数据行: 每行一个连板梯队, 每列一个城市
    for ri, lab in enumerate(lbc_labels, 3):
        lc = ws3.cell(row=ri, column=1, value=lab)
        lc.font = Font(bold=True, size=10)
        lc.alignment = center
        lc.border = border
        col = 2
        for p in provs:
            for cty in sorted(prov_city[p].keys()):
                cell = ws3.cell(row=ri, column=col)
                cell.border = border
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                stocks = prov_city[p][cty]
                if lab == "炸板":
                    items = [f"{n} {h}" for n, h, l in stocks if l == 0]
                elif lab == "首板":
                    items = [f"{n} {h}" for n, h, l in stocks if l == 1]
                else:
                    want = int(lab[:-1])
                    items = [f"{n} {h}" for n, h, l in stocks if l == want]
                if items:
                    cell.value = "\n".join(items)
                    cell.font = Font(size=9)
                col += 1
    ws3.row_dimensions[1].height = 22
    ws3.row_dimensions[2].height = 22
    ws3.column_dimensions["A"].width = 10
    for ci in range(2, 2 + len(city_order)):
        ws3.column_dimensions[ws3.cell(row=2, column=ci).column_letter].width = 20

    ws3.freeze_panes = "B3"

    out_dir = "/Users/limou/Documents/A/大A/每日复盘/{}/{}月/{}".format(
        date_dash[0:4], int(date_dash[5:7]), int(date_dash[8:10]))
    os.makedirs(out_dir, exist_ok=True)
    out = f"{out_dir}/封板时间线_{date_dash}.xlsx"
    wb.save(out)
    print(f"已生成 {out}  ({len(records)} 只股票, {len(time_cols)} 个时间列, 分时背离 {len(div_rows)} 分钟, 区域 {len(regions)} 只有效)")
    print(f"龙头联动: 今日龙头 {link_stat['top']} 炸板后上板 {link_stat['ups']}/炸板 {link_stat['downs']}; "
          f"翻绿/跌停后炸板 {link_stat.get('crash_downs', 0)}/骤跌 {link_stat.get('crash_drops', 0)}; "
          f"老龙 {link_stat['dragons']} 窗口内命中 {link_stat['dragon_hits']}; "
          f"历史高标 {link_stat['hist']} 翻红 {link_stat['anchor']} → 上板 {link_stat['hist_ups']}/"
          f"骤拉 {link_stat['surges']}/转绿炸板 {link_stat['greens']}")


if __name__ == "__main__":
    main()
