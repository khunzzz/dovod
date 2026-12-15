"""Pair counts from the mathematical specification only, without any artifact input."""
from collections import Counter
from math import gcd,comb,prod
from itertools import product,combinations
from pathlib import Path
import json

def canon(m,s,j):
    h=[0]*(j+1)
    if s:h=[2*comb(2*j,2*i)for i in range(j+1)]
    else:h[j]=1
    # Long division by X^(m+1)-X. Positive powers never map to the constant term.
    while len(h)>m+1:
        a=h.pop();h[len(h)-m]+=a
    return tuple(h+[0]*(m+1-len(h)))

def analytic():
    rows=list(product((2,4,8,3,9,13),(False,True),(1,2,4,8,16)));c=Counter()
    for (m,s,j),(n,t,k) in combinations(rows,2):
        d=gcd(m,n)
        if canon(d,s,j)!=canon(d,t,k):c['common']+=1
        elif m!=n:c['domain']+=1
        else:c['same']+=1
    c['classes']=len({(m,canon(m,s,j))for m,s,j in rows});return dict(c)

def check():
    src=json.loads((Path(__file__).parent/'summary.json').read_bytes());d=src['design'];v=analytic();sizes=(1,2,2,4,6,12)
    if not (v['same']==d['equal_pairs'] and v['classes']==d['classes'] and v['domain']==src['domain_only'] and v['common']==d['pairs']-v['same']-v['domain'] and prod(sizes)==d['minimum_count'] and prod(2**k-1 for k in sizes)*4==src['all_covers'] and sum(src['distance'].values())+v['same']==d['pairs']):raise ValueError('specification mismatch')
if __name__=='__main__':check();print(analytic())
