"""Post-plan mathematical controls. Not an ACIR loader."""
from itertools import product
from collections import Counter
from math import comb
from pairs import folded
from archive40 import expected,grid


def support(m,k,l):
    origin=folded(m,k,l,0,0)
    masks=[0,0]
    for i in range(16):
        t=1<<i
        result=folded(m,k,l,t%256,t//256)
        for c in (0,1):
            if result[c]!=origin[c]: masks[c]|=t
    for z in range(65536):
        out=expected(m,k,l,z%256,z//256)
        for c,mask in enumerate(masks):
            small=z&mask
            if out[c]!=expected(m,k,l,small%256,small//256)[c]:
                raise ValueError((m,k,l,c,z))
    return masks


def supports():
    items=[dict(pair=[m,k,l],masks=support(m,k,l)) for m,k,l,f in grid() if not f]
    return dict(rows=items,bits=Counter(mask.bit_count() for r in items for mask in r['masks']))


def profile(p,g):
    # Lagrange functions delta_t(v) = 1-(v-t)^(p-1).
    coefficients=[[((a==0)-comb(p-1,a)*(-t)**(p-1-a))%p for t in range(p)] for a in range(p)]
    degrees=[]
    for i in range(p):
        values=[pow(t,i,p) for t in g]
        power_degree=max((a for a,row in enumerate(coefficients)
                          if sum(x*y for x,y in zip(values,row))%p),default=-100)
        degrees.append(max(degrees[-1]+1 if i else 0,power_degree))
    return degrees


def direct(p,g):
    # Numerical column ranks on anchored differences. Use the true anchor g(0).
    columns=sorted(product(range(p),repeat=2),key=sum)
    pivots={}; jumps=[]
    for a,b in columns:
        col=[((x+g[t])**a*t**b-(x+g[0])**a*0**b)%p
             for t in range(1,p) for x in range(p)]
        while any(col):
            i=next(i for i,c in enumerate(col) if c)
            if i not in pivots:
                scale=pow(col[i],-1,p)
                pivots[i]=[c*scale%p for c in col]
                break
            col=[(v-col[i]*w)%p for v,w in zip(col,pivots[i])]
        else: jumps.append(a+b)
    return jumps


def general():
    data=[]
    for p in (2,3,5):
        counts=Counter()
        for g in product(range(p),repeat=p):
            ds=profile(p,g)
            if ds!=direct(p,g): raise ValueError((p,g,ds))
            counts[tuple(ds)]+=1
        data.append(dict(p=p,functions=sum(counts.values()),spectra=sorted(counts.items())))
    return dict(rows=data,functions=sum(r['functions'] for r in data),
                budgets=sum(r['functions']*(2*r['p']-1) for r in data))
