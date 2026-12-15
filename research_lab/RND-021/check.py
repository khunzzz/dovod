"""Analytic predictions and independent integer orbit checks, not ACIR execution."""
from frozen import D,project,archive,need,dump,sha
from collections import Counter
import json,sys

def digits(n,b):
    need(n>=0 and 2<=b<=256);out=[]
    while n:
        n,r=divmod(n,b);out.append(r)
    return out or [0]

def values(k,b):
    family,n,tag=k.split('_');c=int(n);need(tag=='fold');u=b*b+c;leaf=[b,u]
    if family=='one':return [[b,u+1,u],leaf]
    if family=='parallel':return [[b,2*u+2*b+1,u,b+1,u+2*b+1],leaf]
    if family=='nested':return [[b,u+3,u+2],[b,u+2,u],leaf]
    need(family=='twice');v=b**4+2*c*b*b+c*c+c;return [[b,v+1,u,v],leaf]

def limit(k):
    family,n,tag=k.split('_');c=int(n);need(tag=='fold')
    return dict(one=c+2,parallel=2*c+2,nested=c+4,twice=c*c+c+2)[family]

def read_bits(text):
    lines=[x.split(',')for x in text.splitlines()];need(len(lines)==24 and [r[0]for r in lines]==[r['id']for r in project()]);need(all(len(r)==2 and len(r[1])==255 and set(r[1])<={'0','1'} for r in lines),'missing bases');return dict(lines)

def summary():
    a=archive();old=json.loads(a['catalog.json']);bits=read_bits((D/'observations.csv').read_text());counts=Counter();ans=[];high=0
    for r in old:
        k=r['id'];ref=r['coefficients'];bound=limit(k);need(bound==1+max(c for group in ref for p in group for c in p))
        for b in range(2,257):
            assignments=values(k,b);actual=[[digits(y,b)for y in f] for f in assignments]
            need((actual==ref)==(b>=bound)==(bits[k][b-2]=='1'),(k,b,'control'))
            for ps,vs in zip(ref,assignments,strict=True):
                for p,n in zip(ps,vs,strict=True):need(sum(c*b**i for i,c in enumerate(p))==n,k);high=max(n,high)
            if actual==ref:counts[b]+=1
        ans.append(dict(id=k,threshold=bound,accepted=bits[k].count('1'),rejected=bits[k].count('0')))
    need(sum(counts.values())==sum(r['accepted']for r in ans));need(high<2**64)
    return dict(records=ans,programs=len(ans),bases=len(range(2,257)),attempts=sum(len(x)for x in bits.values()),accepted=sum(counts.values()),rejected=sum(r['rejected']for r in ans),minimum_all=min(b for b,n in counts.items() if n==len(ans)),by_base={str(b):counts[b] for b in range(2,257)},max_value=high,catalog_bytes=[len(a['catalog.json']),len(dump(project()))],slots=sum(len(r['trace'])for r in old),different_outputs=len({tuple(r['coefficients'][0][1]) for r in old}))
if __name__=='__main__':
    x=summary();b=dump(x);p=D/'summary.json'
    if sys.argv[1:]==['freeze']:p.open('xb').write(b)
    need(p.read_bytes()==b);print({k:v for k,v in x.items()if k not in ('records','by_base')});print([(k,x['by_base'][str(k)])for k in (2,3,4,8,16,32,64,128,133,134,256)])
