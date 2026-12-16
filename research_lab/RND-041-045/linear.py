"""Linear algebra on finite tables; no program input."""
from itertools import product
from collections import Counter


def basis(rows,n,p):
    # Row reduction, then one null vector for each free coordinate.
    pivot={}
    for row in rows:
        if len(row)!=n: raise ValueError('width')
        r=[x%p for x in row]
        for i,v in pivot.items():
            if r[i]: r=[(x-r[i]*y)%p for x,y in zip(r,v)]
        j=next((j for j,x in enumerate(r) if x),None)
        if j is None: continue
        scale=pow(r[j],-1,p)
        r=[x*scale%p for x in r]
        for i,v in pivot.items():
            if v[j]: pivot[i]=[(x-v[j]*y)%p for x,y in zip(v,r)]
        pivot[j]=r
    return [[(-pivot[i][f])%p if i in pivot else int(i==f) for i in range(n)]
            for f in range(n) if f not in pivot]


def census():
    points=list(product(range(2),repeat=2))
    hist=Counter(); special=[]; local=0; partial=0
    for code in range(256):
        layers=[[pt for i,pt in enumerate(points) if code>>(4*x+i)&1] for x in range(2)]
        partial+=int(not all(layers))
        rows=[]; expected=set(points)
        for layer in layers:
            diff=[tuple(a-b for a,b in zip(t,layer[0])) for t in layer[1:]]
            rows.extend(diff)
            direct={(a,b) for a,b in points if len({(a*u+b*v)%2 for u,v in layer})<=1}
            if direct!={(a,b) for a,b in points if all((a*u+b*v)%2==0 for u,v in diff)}:
                raise ValueError(('layer',code))
            expected &= direct
            local+=len(points)
        ker=basis(rows,2,2)
        got={tuple(sum(s*w[i] for s,w in zip(weights,ker))%2 for i in range(2))
             for weights in product(range(2),repeat=len(ker))}
        if got!=expected: raise ValueError(code)
        hist[len(ker)]+=1
        if got=={(0,0),(1,1)}: special.append(code)
    return dict(relations=sum(hist.values()),dimension=dict(hist),only_sum=special,
                missing_layer=partial,local_checks=local)
