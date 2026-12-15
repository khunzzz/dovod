"""Exact size extrema for k comptime choices, one source per paired input."""
from fractions import Fraction
from math import comb


def choose(d,k,high):
    if not 0<=k<=len(d):
        raise ValueError('quota')
    if not k:
        return 0,1,[]
    ranked=sorted(range(len(d)),key=d.__getitem__,reverse=high)
    ids=ranked[:k]
    edge=d[ids[-1]]
    ways=comb(d.count(edge),sum(d[i]==edge for i in ids))
    return sum(d[i] for i in ids),ways,sorted(ids)


def count(d,k):
    if not 0<=k<=len(d):
        raise ValueError('quota')
    # subsets, sum across subsets, minimum, its count, maximum, its count
    states={0:(1,0,0,1,0,1)}
    for delta in d:
        updated=states.copy()
        for j,(n,s,lo,a,hi,b) in states.items():
            if j>=k:
                continue
            candidate=(n,s+n*delta,lo+delta,a,hi+delta,b)
            if j+1 not in states:
                updated[j+1]=candidate
                continue
            m,t,l,c,h,e=states[j+1]
            low=min(l,lo+delta)
            high=max(h,hi+delta)
            updated[j+1]=(m+n,t+s+n*delta,low,c*(l==low)+a*(lo+delta==low),
                          high,e*(h==high)+b*(hi+delta==high))
        states=updated
    return states[k]


def profile(normal,comptime):
    if len(normal)!=len(comptime) or not normal:
        raise ValueError('pair count')
    base=sum(normal)
    d=[b-a for a,b in zip(normal,comptime,strict=True)]
    quotas=[]
    for k in range(len(d)+1):
        n,s,lo,a,hi,b=count(d,k)
        x,c,left=choose(d,k,False)
        y,e,right=choose(d,k,True)
        if (lo,a,hi,b)!=(x,c,y,e) or n!=comb(len(d),k) or s*len(d)!=n*k*sum(d):
            raise ValueError('inconsistent quotas')
        quotas.append(dict(k=k,ways=n,minimum=base+lo,maximum=base+hi,
                           min_count=a,max_count=b,min_ids=left,max_ids=right,
                           mean=str(base+Fraction(s,n))))
    return quotas
