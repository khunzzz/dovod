from math import prod,comb
from fractions import Fraction
from collections import Counter

def law(pairs):
    """Each class contributes (inconclusive count, confirmed count)."""
    if not pairs or any(type(q)is not int or q<0 for p in pairs for q in p) or any(u+v==0 for u,v in pairs):raise ValueError('empty or invalid class')
    ways=[1]
    for u,v in pairs:
        ways=[u*a+v*b for a,b in zip(ways+[0],[0]+ways,strict=True)]
    # Second derivation: multiply closed binomial factors by multiplicity.
    group=Counter(pairs);alt={0:1}
    for (u,v),n in group.items():
        next_=Counter()
        for i,w in alt.items():
            for j in range(n+1):next_[i+j]+=w*comb(n,j)*u**(n-j)*v**j
        alt=next_
    total=prod(u+v for u,v in pairs);expect=sum(Fraction(v,u+v)for u,v in pairs)
    moment=sum(i*w for i,w in enumerate(ways));good=[i for i,w in enumerate(ways)if w]
    if sum(ways)!=total or expect!=Fraction(moment,total) or [alt[i]for i in range(len(ways))]!=ways:raise ValueError('different distributions')
    if good[0]!=sum(u==0 for u,v in pairs) or good[-1]!=sum(v>0 for u,v in pairs):raise ValueError('bounds')
    return dict(ways=ways,minimum=good[0],maximum=good[-1],expectation=str(expect),expected_rate=str(expect/len(pairs)),total=total,composition=[[u,v,n]for (u,v),n in sorted(group.items())])
