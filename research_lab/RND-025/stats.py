"""Recompute the paired experiment from physical log rows, not from the schedule generator."""
import json,sys,csv,io,hashlib
from fractions import Fraction
from itertools import groupby
from pathlib import Path
D=Path(__file__).resolve().parent
def need(b,k='audit'):
    if not b:raise ValueError(k)
def sha(b):return hashlib.sha256(b).hexdigest()
def median(v):
    x=sorted(Fraction(item)for item in v);need(x);n=len(x);return (x[n//2]+x[(n-1)//2])/2
def parse(raw):
    need(len(raw)==352,'row count');plan=json.loads((D/'timing/plan.json').read_bytes());blob=(D/'timing/receipts.json').read_bytes();pin=sha(blob);mask=plan['cpu'];need(len(set(mask))==len(mask)==2 and plan['visible'][:2]==mask and plan['warmup']==4);need(plan['protocol']==sha((D/'PLAN.md').read_bytes())and plan['script']==sha((D/'timed.py').read_bytes()))
    need(len(plan['schedule'])==352);pairs=[];end=0
    for i,t in enumerate(raw):
        b,loc=divmod(i,8);letter='ABCD'[(loc//2+b)%4];ncpu=2 if letter in 'BD'else 1;rounds=32 if letter in 'CD'else 1;first=1 if ((b%2==0)==(letter in 'AC'))else 2;jobs=first if i%2==0 else 3-first
        need(t['order']==i and t['block']==b and t['group']==letter and t['cpus']==mask[:ncpu]and t['jobs']==jobs and t['warmup']is(b<4) and t['rounds']==rounds,(i,'order'))
        need(plan['schedule'][i]==[b,letter,ncpu,rounds,jobs]);need(t['args']==['proof-batch','--jobs',str(jobs),'--rounds',str(rounds),'--measure'])
        need(t['rc']==0 and t['size']==len(blob)and t['sha']==pin and t['stderr']=='kernel_ns='+str(t['kernel'])+'\n',i)
        need(all(type(t[k])is int for k in ('start','end','kernel','wall')) and t['start']>=end and t['end']-t['start']==t['wall']>=t['kernel']>0,(i,'clock'));end=t['end']
        if i%2 and b>=4:
            a,c=sorted(raw[i-1:i+1],key=lambda r:r['jobs']);pairs.append(dict(group=letter,block=b,first=first,row1=a['order'],row2=c['order'],k1=a['kernel'],k2=c['kernel'],w1=a['wall'],w2=c['wall']))
    need(len(set((r['block'],r['group'])for r in pairs))==len(pairs)==160);return pairs

def summarize(rows,what):
    a=[r[what+'1'] for r in rows];b=[r[what+'2']for r in rows];ratio=[Fraction(x,y) for x,y in zip(a,b,strict=True)];savings=[1-Fraction(y,x)for x,y in zip(a,b,strict=True)];win=sum(v>1 for v in ratio);m=median(ratio)
    parts={}
    for j,test in [('one_first',lambda r:r['first']==1),('two_first',lambda r:r['first']==2),('early',lambda r:r['block']<24),('late',lambda r:r['block']>=24)]:
        q=[v for r,v in zip(rows,ratio,strict=True)if test(r)];need(len(q)==20);parts[j]=median(q)
    stable=m>=Fraction(11,10)and win>30 and min(parts.values())>1
    return dict(n=len(rows),speed=str(m),saving=str(median(savings)),win=win,ties=ratio.count(Fraction(1)),one_ns=str(median(a)),two_ns=str(median(b)),slices={k:str(v)for k,v in parts.items()},stable=stable)

def results():
    rows=parse([json.loads(l)for l in (D/'timing/raw.jsonl').read_text().splitlines()]);d={}
    for g in 'ABCD':
        rr=[r for r in rows if r['group']==g];need(len(rr)==40)
        order=[r['first']for r in rr];need(max(len(list(x)) for _,x in groupby(order))==1);need(all(order[i:i+20].count(1)==10 for i in (0,20)))
        d[g]={k:summarize(rr,k[0])for k in ('kernel','wall')}
    f=io.StringIO();w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n');w.writeheader();w.writerows(rows)
    return {'pairs.csv':f.getvalue().encode(),'summary.json':(json.dumps(d,sort_keys=True,indent=2)+'\n').encode()}
if __name__=='__main__':
    for k,data in results().items():
        if sys.argv[1:]==['freeze']:(D/k).open('xb').write(data)
        need(data==(D/k).read_bytes(),k)
    for g,p in json.loads(data).items():
        for k,x in p.items():print(g,k,*(round(float(Fraction(x[n]))/1e6,4) for n in ['one_ns','two_ns']),round(float(Fraction(x['speed'])),4),round(100*float(Fraction(x['saving'])),2),x['win'],x['ties'],x['stable'],[round(float(Fraction(i)),4)for i in x['slices'].values()])
