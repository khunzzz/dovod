"""Exact query counts for two families of univariate polynomials. No program analysis."""
from itertools import combinations,product
from collections import Counter
from pathlib import Path
import csv,json,sys
D=Path(__file__).resolve().parent
P=21888242871839275222246405745257275088548364400416034343698204186575808495617

def need(b):
    if not b:raise ValueError('sampling property failed')
def value(v,x,p):
    a,b,c,d=v;return (a+x*(b+x*(c+x*x*d)))%p

def restore(fn,p,opposite=False):
    need(p in (5,7,11,13,17,P));a=fn(0);t=(fn(1)-a)%p
    if opposite:
        n=(fn(p-1)-a)%p;b=(t-n)*pow(2,-1,p)%p
        if b:return (a,b,(t-b)%p,0),3
        z=(fn(2)-a)%p
    else:
        z=(fn(2)-a)%p
        if (z-4*t)%p==0:return (a,0,t,0),3
        n=(fn(p-1)-a)%p;b=(t-n)*pow(2,-1,p)%p
    d=(z-4*t+2*b)*pow(12,-1,p)%p
    need(b*d%p==0);return (a,b,(t-b-d)%p,d),4

def exhaust(q):
    items=[(a,b,c,0) for a,b,c in product(range(q),repeat=3)]+[(a,0,c,d) for a,c,d in product(range(q),repeat=3) if d]
    need(len(set(items))==len(items)==2*q**3-q**2);early=[0,0];words=[]
    for v in items:
        words.append([value(v,x,q) for x in range(q)])
        for mode in [0,1]:
            asked=[]
            def query(z):asked.append(z);return words[-1][z]
            w,n=restore(query,q,mode);need(w==v and len(asked)==len(set(asked))==n);early[mode]+=int(n==3)
    need(early==[q*q,q*q*(q-1)])
    kinds=Counter();instances=0
    for i,j,k in combinations(range(q),3):
        counts=Counter((r[i],r[j],r[k]) for r in words);opposite=len({i*i%q,j*j%q,k*k%q})<3
        expect=q*q*(q-1) if opposite else q*q
        need(sum(m==1 for m in counts.values())==expect)
        need(Counter(counts.values())==(Counter({1:q*q*(q-1),q:q*q}) if opposite else Counter({1:q*q,2:q*q*(q-1)})))
        kinds['opposite' if opposite else 'distinct_squares']+=1;instances+=len(words)
    return dict(union=len(items),early=early[0],early_opposite=early[1],triples=dict(kinds),instances=instances)

def summary():
    fields={str(q):exhaust(q) for q in (5,7,11,13,17)};archive=[]
    for r in csv.reader((D/'records.csv').read_text().splitlines()):
        a,b,c,z,d=map(int,r[5:]);need(z==0 and b*d==0);archive.append((a,b,c,d))
    results={}
    for group in [archive,list(dict.fromkeys(archive))]:
        counts=[]
        for t in [False,True]:
            calls=0
            for v in group:
                w,n=restore(lambda x:value(v,x,P),P,t);need(w==v);calls+=n
            counts.append(calls)
        results[str(len(group))]=counts
    return dict(fields=fields,archive=results)
if __name__=='__main__':
    a=summary();b=(json.dumps(a,indent=2,sort_keys=True)+'\n').encode();dest=D/'results/adaptive.json'
    if sys.argv[1:]==['--freeze']:dest.open('xb').write(b)
    need(dest.read_bytes()==b);print(a['archive']);print('polys',sum(d['union'] for d in a['fields'].values()),'triples',sum(sum(d['triples'].values()) for d in a['fields'].values()),'instances',sum(d['instances'] for d in a['fields'].values()))
