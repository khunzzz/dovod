"""Extremal common rank. Enumerate subspaces by canonical RREF, not generating lists."""
from itertools import product,combinations
from math import prod
from collections import Counter
import json
from uniform import require

def capacity(q,d,e):
    if e<=0:return 0
    a=[1]
    for _ in range(d):
        b=[0]*(len(a)+q-1)
        for k,t in enumerate(a):
            for j in range(q):b[k+j]+=t
        a=b
    return sum(a[1:e+1])

def extreme(q,d,r,e):
    require(r<=capacity(q,d,e))
    return min(h+max(0,r-capacity(q,h,e-(d-h)*(q-1))) for h in range(d+1))

def grassmann(q,k,r):return prod(q**k-q**i for i in range(r))//prod(q**r-q**i for i in range(r))

def rref(k,r):
    for pivots in combinations(range(k),r):
        slots=[(i,j) for i,col in enumerate(pivots) for j in range(col+1,k) if j not in pivots]
        a=[[int(j==col) for j in range(k)] for col in pivots]
        for digits in product(range(3),repeat=len(slots)):
            for (i,j),t in zip(slots,digits):a[i][j]=t
            yield tuple(tuple(row) for row in a)

def census(e,r):
    # F3^2: 4 projective lines, each with exactly two nonzero points.
    pts=[(1,0),(2,0),(0,1),(0,2),(1,1),(2,2),(1,2),(2,1)]
    cols=[(i,j) for i,j in product(range(3),repeat=2) if 1<=i+j<=e];k=len(cols)
    # Precompute the values of each polynomial, independent of the chosen basis.
    mono=[[pow(x,i,3)*pow(y,j,3)%3 for i,j in cols] for x,y in pts]
    code={w:tuple(sum(a*b for a,b in zip(v,w))%3 for v in mono) for w in product(range(3),repeat=k)}
    require(len(set(code.values()))==len(code)==3**k)
    edges=[(a,b) for a,b in combinations(range(8),2) if a//2!=b//2]
    hist=Counter();first=None
    mask={w:sum(1<<(j//2) for j in range(0,8,2) if v[j] or v[j+1]) for w,v in code.items()}
    for w in rref(k,r):
        if r==1:
            direct=int(any(code[w[0]]));dual=int(mask[w[0]]!=0)
        else:
            u,v=code[w[0]],code[w[1]]
            # Enumerate pairs of independent domain points, test their image determinant.
            direct=1+int(any((u[i]*v[j]-u[j]*v[i])%3 for i,j in edges))
            # Alternate min-max: for rank two the only obstruction is support on a line.
            dual=1+int((mask[w[0]]|mask[w[1]]).bit_count()>1)
        require(direct==dual);hist[direct]+=1
        if direct<r and first is None:first=w
    require(sum(hist.values())==grassmann(3,k,r) and min(hist)==extreme(3,2,r,e))
    return dict(degree=e,rank=r,monomials=cols,spaces=sum(hist.values()),profile={str(i):hist[i] for i in sorted(hist)},exception=first)

def main():
    data=[census(e,r) for e in range(1,5) for r in (1,2)]
    return dict(total=sum(row['spaces'] for row in data),rows=data,exceptions=sum(row['profile'].get('1',0) for row in data if row['rank']==2))
if __name__=='__main__':print(json.dumps(main(),indent=2))
