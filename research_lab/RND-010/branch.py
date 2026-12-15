"""Closed arithmetic experiment: three or four evaluation requests, no coefficient hints."""
from pathlib import Path
from itertools import product
from collections import Counter
import csv,json,sys
D=Path(__file__).resolve().parent
P=21888242871839275222246405745257275088548364400416034343698204186575808495617

def need(ok):
    if not ok:raise ValueError('query contract')
def solve(query,q):
    need(q in (5,7,11,13,17,P));a=query(0);z=(query(2)-a)%q
    if z==4:
        t=(query(1)-a)%q
        if z==4*t%q:return (a,0,t,0),3
        w=(query(q-2)-a)%q
    else:
        w=(query(q-2)-a)%q
        if z!=w:return (a,(z-w)*pow(4,-1,q)%q,(z+w)*pow(8,-1,q)%q,0),3
        t=(query(1)-a)%q
    b=(z-w)*pow(4,-1,q)%q;d=(z+2*b-4*t)*pow(12,-1,q)%q
    need(b*d%q==0);return (a,b,(t-b-d)%q,d),4

def run(rows,q):
    counts=Counter();n=0
    for a,b,c,d in rows:
        points=[]
        def query(x):points.append(x);return (a+b*x+c*x*x+d*x**4)%q
        out,k=solve(query,q);need(len(set(points))==len(points)==k and out==(a,b,c,d));counts[k]+=1;n+=k
    return dict(queries=n,early=counts[3],late=counts[4])

def study():
    fields={}
    for q in [5,7,11,13,17]:
        u=[(a,b,c,0) for a,b,c in product(range(q),repeat=3)]+[(a,0,c,d) for a,c,d in product(range(q),repeat=3) if d]
        r=run(u,q);need(r['early']==q*(q-1)**2+q);fields[str(q)]=r
    archive=[]
    for row in csv.reader((D/'records.csv').read_text().splitlines()):
        a,b,c,z,d=map(int,row[5:]);need(z==0 and b*d==0);archive.append((a,b,c,d))
    return dict(fields=fields,archive={str(len(rs)):run(rs,P) for rs in (archive,list(dict.fromkeys(archive)))})
if __name__=='__main__':
    a=study();b=(json.dumps(a,indent=2,sort_keys=True)+'\n').encode();dest=D/'results/branch.json'
    if sys.argv[1:]==['--freeze']:dest.open('xb').write(b)
    need(dest.read_bytes()==b);print(a)
