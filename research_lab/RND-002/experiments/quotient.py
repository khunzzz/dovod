"""Exact finite-field quotient experiment. Python stdlib; no analyzer.
Polynomial exponents are in (x,u,v). C(x,z)=0 is a synthetic relation.
Polynomial side uses multiplication and reduction, not the relation table.
"""
if not __debug__:
    raise RuntimeError('Verification requires assert; run without -O')
from itertools import product,combinations
from edges import Field,basis
import json

def add(F,a,b):
    z=dict(a)
    for i,c in b.items():
        y=F.add(z.get(i,0),c)
        if y:z[i]=y
        else:z.pop(i,None)
    return z

def mul(F,a,b):
    z={}
    def reduce_power(k):return (k-1)%(F.q-1)+1 if k else 0
    for i,x in a.items():
        for j,y in b.items():
            h=tuple(reduce_power(v+w) for v,w in zip(i,j))
            t=F.add(z.get(h,0),F.mul(x,y))
            if t:z[h]=t
            else:z.pop(h,None)
    return z

def valid(F,C,pos):
    z={(i,j,0) if pos==1 else (i,0,j):v for (i,j),v in C.items()}
    r={(0,0,0):F.sub(0,1)}
    for _ in range(F.q-1):r=mul(F,r,z)
    return add(F,{(0,0,0):1},r)

def matrix(F,C,co):
    prod=mul(F,valid(F,C,1),valid(F,C,2))
    cols=[mul(F,prod,{(0,i,j):1,(0,j,i):F.sub(0,1)}) for i,j in co]
    return [[col.get(a,0) for col in cols] for a in set().union(*[c.keys() for c in cols])]

def graph(F,C):
    def ok(x,z):
        v=0
        for (i,j),a in C.items():v=F.add(v,F.mul(a,F.mul(F.pow(x,i),F.pow(z,j))))
        return v==0
    return sorted(set(e for x in F.A for e in combinations([z for z in F.A if ok(x,z)],2)))

def check(q):
    F=Field(q);exps=[(0,0),(1,0),(0,1),(2,0),(1,1),(0,2)]
    tests=[(k,d) for k in range(q-1) for d in range(1,q)]
    total=0;empty=0;hist={};polys=0
    for a in product(F.A,repeat=len(exps)):
        C={z:v for z,v in zip(exps,a) if v};G=graph(F,C);polys+=1;empty+=not G
        for k,d in tests:
            m=min(k+d,q-1);co=[(i,j) for i in range(k+1) for j in range(i+1,m+1)]
            explicit=[[F.sub(F.mul(F.pow(u,i),F.pow(v,j)),F.mul(F.pow(u,j),F.pow(v,i))) for i,j in co] for u,v in G]
            symbolic=matrix(F,C,co)
            rank=len(basis(F,explicit));assert rank==len(basis(F,symbolic))==len(basis(F,explicit+symbolic))
            total+=1;hist[rank]=hist.get(rank,0)+1
    return dict(q=q,formal_polynomials=polys,empty_edge_graph=empty,space_equalities=total,ranks=hist)

if __name__=='__main__':print(json.dumps([check(2),check(3)],indent=1))
