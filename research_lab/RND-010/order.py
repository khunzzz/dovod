"""Strict AB/BA sensitivity test; does not modify the original schedule or files."""
from pathlib import Path
from fractions import Fraction as Q
from collections import Counter
from statistics import median
import json,csv,os,subprocess as sp,sys,hashlib
D=Path(__file__).resolve().parent
S=D/'results/sensitivity'
BIN='66d14217e7ef35480aeecdf0274b039260ed7c23332042cf9d3c009183fb589f'
def need(x):
    if not x:raise ValueError('order contract')
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def encode(rows):return ''.join(','.join(map(str,x))+'\n' for x in rows).encode()
def plan(m):
    need(m in (1,2));rows=[]
    for b in range(-1,20):
        for r in ([1,256] if b<0 or b%4<2 else [256,1]):
            for w in ([1,2] if b<0 or b%2==m-1 else [2,1]):rows.append([b,132,r,3,w])
    return rows

def validate(rows,m):
    need(rows==plan(m));scored=rows[4:]
    for r in [1,256]:
        a=[(i%4//2,t[-1]) for i,t in enumerate(scored) if t[2]==r and i%2==0]
        need(len(a)==20 and set(Counter(a).values())=={5} and all(u[1]!=v[1] for u,v in zip(a,a[1:])))
        need(sum(v==1 for _,v in a[:10])==sum(v==1 for _,v in a[10:])==5)

def stats(rows):
    need(len(rows)==20 and all(p[2]!=r[2] for p,r in zip(rows,rows[1:])))
    values=[Q(x,y) for x,y,k in rows];w=sum(v>1 for v in values);m=median(values)
    order=[median(Q(x,y) for x,y,k in rows if k==i) for i in (0,1)]
    return dict(ratio=float(m),wins=w,ms=[float(median(Q(r[i],10**6) for r in rows)) for i in (0,1)],orders=list(map(float,order)),halves=[float(median(values[:10])),float(median(values[10:]))],saving=float(median(100*(1-1/v) for v in values)),passed=(m>=Q(11,10) and w>=16 and min(order)>1))

def generate(exe):
    need(sha(exe)==BIN and os.sched_getaffinity(0)=={0,1});S.mkdir()
    for m in [1,2]:
        rows=plan(m);validate(rows,m);b=encode(rows);(S/f'{m}.plan').open('xb').write(b)
        with (S/f'{m}.csv').open('xb') as out,(S/f'{m}.err').open('xb') as err:
            sp.run(['taskset','-c','0' if m==1 else '0,1',str(exe)],input=b,stdout=out,stderr=err,check=True,timeout=120)
        need(sha(exe)==BIN)
    with (S/'coefficients.csv').open('xb') as out:sp.run([str(exe),'dump'],stdout=out,check=True,timeout=20)
    need(sha(exe)==BIN)

def derive():
    need((S/'coefficients.csv').read_bytes()==(D/'results/coefficients.csv').read_bytes());out={}
    need(json.loads((D/'results/meta.json').read_bytes())['binary']==BIN)
    for m in [1,2]:
        t=[list(map(int,x)) for x in csv.reader((S/f'{m}.csv').read_text().splitlines())];rows=[r[:5] for r in t];validate(rows,m)
        need((S/f'{m}.plan').read_bytes()==encode(rows) and not (S/f'{m}.err').read_bytes());d={}
        for i,(b,n,r,mode,w,elapsed,num,probes,cpu) in enumerate(t):
            need(num==132*r and probes==300*r and cpu==m and elapsed>0);d[b,r,w]=(elapsed,i)
        for r in [1,256]:
            pairs=[(d[b,r,1],d[b,r,2]) for b in range(20)];out[f'{m}_{r}']=stats([(x,y,int(i>j)) for (x,i),(y,j) in pairs])
    return (json.dumps(dict(binary=BIN,files={f:sha(D/f) for f in ['ORDER_PLAN.md','order.py','test_order.py']},pairs=out),indent=2,sort_keys=True)+'\n').encode()
if __name__=='__main__':
    need(sys.argv[1] in ['run','check']);f=S/'summary.json'
    if sys.argv[1]=='run':generate(Path(sys.argv[2]).resolve(strict=True));f.open('xb').write(derive())
    need(f.read_bytes()==derive());print(json.loads(f.read_bytes())['pairs'])
