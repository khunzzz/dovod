"""Exact distributions of archive coverage under two selection policies."""
from collections import Counter, defaultdict
from math import comb
from fractions import Fraction


def all_counts(rows, old, hints):
    params={}
    blocks=defaultdict(Counter)
    for hint,wire,has in rows:
        if wire is not None and params.setdefault(wire,has)!=has:
            raise ValueError('inconsistent parameters')
        blocks[wire][int(hint and hints)]+=1
    states=Counter({(0,0,0,0,0):1})
    for wire,counts in blocks.items():
        after=Counter()
        for a in range(counts[1]+1):
            for b in range(counts[0]+1):
                weight=comb(counts[1],a)*comb(counts[0],b)
                gain=int(wire is not None and wire not in old and a+b>0)
                for (u,v,t,d,p),mult in states.items():
                    key=(u+a,v+b,t+(a+b)*(wire is not None),d+gain,p+gain*params.get(wire,False))
                    after[key]+=weight*mult
        states=after
    m=sum(h for h,_,_ in rows) if hints else 0
    out=[Counter() for _ in range(len(rows)+1)]
    for (u,v,t,d,p),mult in states.items():
        if v==0 or u==m:
            out[u+v][t,d,p]+=mult
    for k,dist in enumerate(out):
        if sum(dist.values())!=comb(m,min(k,m))*comb(len(rows)-m,max(k-m,0)):
            raise ValueError('incomplete distribution')
    return out


def distribution(rows,old,k,hints):
    if not 0<=k<=len(rows):raise ValueError('budget')
    return all_counts(rows,old,hints)[k]


def profiles(pairs):
    old={r['standard'] for r in pairs if r['standard']}
    rows=[(r['hint'],r['enums'] or None,r['has_args']) for r in pairs if not r['standard']]
    flat=[];stats=[]
    for policy in ('uniform','hints_first'):
        counts=all_counts(rows,old,policy=='hints_first')
        goal,=counts[-1].keys()
        for k,d in enumerate(counts):
            total=sum(d.values())
            flat.extend((policy,k,*q,n)for q,n in sorted(d.items()))
            mean=[str(Fraction(sum(q[i]*n for q,n in d.items()),total))for i in range(3)]
            full=[str(Fraction(sum(n for q,n in d.items() if q[i]==v),total))for i,v in enumerate(goal)]
            stats.append((policy,k,total,*mean,*full))
    return stats,flat
