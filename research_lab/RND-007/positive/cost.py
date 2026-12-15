"""Post-hoc wall-time accounting; intervals include waiting, not CPU time."""
import gzip,json,random,statistics as st
from pathlib import Path

def cover(a,b,intervals):
    if not intervals or any(not a<=x<y<=b for x,y in intervals):raise ValueError('bounds')
    active=work=union=0;last=a
    for t,delta in sorted((t,d) for x,y in intervals for t,d in [(x,1),(y,-1)]):
        work+=(t-last)*active
        if active:union+=t-last
        active+=delta;last=t
        if active not in (0,1,2):raise ValueError('concurrency')
    return work,union,work-union,b-a-union

def compute():
    rng=random.Random(7102);data={};out={}
    with gzip.open(Path(__file__).parent/'series/raw.jsonl.gz','rb') as f:
        for line in f:
            x=json.loads(line);w,j,t=x['job']
            if j<0:continue
            a=x['start'];b=x['end'];intervals=[(v['start'],v['end']) for v in x['rows']]
            if len(intervals)!=57 or (w,j,t) in data:raise ValueError('schedule')
            data[w,j,t]=(b-a,*cover(a,b,intervals))
    if len(data)!=48:raise ValueError('incomplete')
    for w in [1,2]:
        pairs=[];rat=[]
        for j in range(12):
            base,x,_,over,b=data[w,j,1];alt,y,_,o,c=data[w,j,2]
            if over!=0 or base-alt!=o-(y-x)-(c-b):raise ValueError('time identity')
            pairs.append(dict(block=j,save=base-alt,overlap=o,extra_work=y-x,extra_gap=c-b));rat.append(base/alt)
        bootstrap=sorted(st.median(rng.choices(rat,k=12)) for _ in range(10000))
        modes=[]
        for t in [1,2]:
            times=sorted(data[w,j,t][0] for j in range(12))
            modes.append(dict(mode=t,p50_ms=st.median(times)/1e6,p95_nearest_rank_ms=times[11]/1e6,per_second=12*57*1e9/sum(times)))
        out[str(w)]=dict(modes=modes,median=st.median(rat),bounds=[bootstrap[249],bootstrap[9749]],means_ms={k:st.mean(p[k] for p in pairs)/1e6 for k in ('save','overlap','extra_work','extra_gap')},pairs_ns=pairs)
    return out
if __name__=='__main__':print(json.dumps(compute(),indent=2))
