"""A股五年日收盘区间位置（历史低位门槛：区间分位 ≤25%）。Python 3.9+ 标准库，输出 UTF-8 JSON。"""
import argparse, json, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal as D
from urllib.request import urlopen, Request

BASE = 'https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param='

def window(t):
    return t.replace(year=t.year-5, day=28 if (t.month,t.day)==(2,29) else t.day)

def load(s,a,b,adj):
    url = f'{BASE}{s},day,{a},{b},640,{adj}'
    for attempt in range(3):
        try:
            with urlopen(Request(url,headers={'User-Agent':'Mozilla/5.0'}), timeout=12) as r:
                j = json.load(r)['data'][s]
            rows = j[adj+'day']
            vals = {date.fromisoformat(k[0]):D(k[2]) for k in rows}
            if not vals or len(vals)!=len(rows) or len(rows)>=640 or min(vals)<a or max(vals)>b or not all(v.is_finite() for v in vals.values()):
                raise ValueError('空数据、截断、重复、越界或无效价格')
            return vals,url
        except Exception:
            if attempt==2: raise
            time.sleep(1+attempt)

def calc(p,l,h):
    if h<=l or not l<=p<=h: raise ValueError('无效区间')
    return 100*(p-l)/(h-l),l+(h-l)/4,4*(p-l)<=h-l

def scan(s,t):
    info={'code':s,'end':str(t),'status':'待核验','urls':[]}
    try:
        if not re.fullmatch(r'(?:sh60|sz00)\d{4}',s):raise ValueError('请输入带 sh/sz 前缀的主板代码')
        a=window(t); mid=a+(t-a)//2
        v={}
        for start,stop in [(a,mid+timedelta(days=14)),(mid-timedelta(days=14),t)]:
            w,url=load(s,start,stop,'qfq'); info['urls'].append(url)
            if v:
                common=v.keys() & w.keys()
                if not common or any(v[k]!=w[k] for k in common):raise ValueError('两段日线没有重合或复权基准不一致')
                info['overlap']=len(common)
            v.update(w)
        raw,url=load(s,t-timedelta(days=12),t,''); info['urls'].append(url)
        days=sorted(v);info.update(n=len(days),start=str(days[0]),last=str(days[-1]))
        if days[0]>a+timedelta(days=10) or t not in v or t not in raw or len(days)<1100 or max((j-i).days for i,j in zip(days,days[1:]))>40:
            raise ValueError('需复查上市期、停牌或日线缺口')
        lo=min(days,key=v.get); hi=max(days,key=v.get);p=v[t];l=v[lo];h=v[hi]
        if raw[t]<=0 or p<=0:raise ValueError('无效基准价')
        pct,cut,passed=calc(p,l,h)
        info.update(close=str(raw[t]),p=str(p),low=str(l),high=str(h),low_date=str(lo),high_date=str(hi),cut=str(cut),pct=str(pct),status='价格通过' if passed else '超线排除')
    except Exception as e:info['reason']=str(e)[:160]
    return info

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('asof',type=date.fromisoformat);p.add_argument('symbols',nargs='+');p.add_argument('--out',help='新建 JSON 文件，默认写标准输出')
    args=p.parse_args()
    with ThreadPoolExecutor(3) as pool:
        rows=list(pool.map(lambda s:scan(s,args.asof),dict.fromkeys(args.symbols)))
    data=json.dumps(rows,ensure_ascii=False,indent=2)
    if args.out:
        with open(args.out,'x',encoding='utf-8') as f:f.write(data+'\n')
        print('合计',len(rows),'价格通过',sum(i['status']=='价格通过' for i in rows),'待核验',sum(i['status']=='待核验' for i in rows))
    else:print(data)
if __name__=='__main__':main()
