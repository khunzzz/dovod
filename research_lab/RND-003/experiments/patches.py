"""Small-field regression for P. Compares rows of all same-input differences vs node forest.
Not the independent held-out test. Pure Python 3.10+, stdlib.
"""
from itertools import product, combinations_with_replacement
from functools import lru_cache
import json
if not __debug__: raise RuntimeError('Do not disable checks')

@lru_cache(None)
def lower(p,s,d):
    if not s:return ((),)
    return tuple((x,)+e for x in range(min(p,d+1)) for e in lower(p,s-1,d-x))

def row(p,x,idx):
    out=[]
    for t in idx:
        v=1
        for a,k in zip(x,t):v=v*pow(a,k,p)%p
        out.append(v)
    return out

def rank(p,rows):
    basis={}
    for v in rows:
        for j in range(len(v)):
            if not v[j]:continue
            if j in basis:v=[(x-v[j]*b)%p for x,b in zip(v,basis[j])]
            else:
                basis[j]=[x*pow(v[j],-1,p)%p for x in v];break
    return len(basis)

def delta(p,a,b):return [(x-y)%p for x,y in zip(a,b)]

def test(p,a,d,branches):
    idx=[lower(p,len(J)+r,d) for J,r in branches];L=sum(map(len,idx));T={};nodes={};base=0;E=set()
    for i,(J,r) in enumerate(branches):
        J=sorted(J);s=len(J)
        for y in product(range(p),repeat=s+r):
            x=[0]*a
            for j,t in zip(J,y):x[j]=t
            v=[0]*L;v[base:base+len(idx[i])]=row(p,y,idx[i]);T.setdefault(tuple(x),[]).append(v)
            if sum(y)<=d:nodes.setdefault(tuple(x),[]).append(v)
        for e in lower(p,s,d):
            t=[0]*a
            for j,v in zip(J,e):t[j]=v
            E.add(tuple(t))
        base+=len(idx[i])
    assert len(nodes)==len(E)
    def edges(groups):return [delta(p,row,rows[0]) for rows in groups.values() for row in rows[1:]]
    full=edges(T);forest=edges(nodes);N=L-len(E)
    assert len(forest)==N==rank(p,forest)==rank(p,full)==rank(p,full+forest)
    assert rank(p,[row(p,x,tuple(E)) for x in T])==len(E)
    return [len(full),N]

def all_cases(p):
    b=[(tuple(i for i in range(2) if m>>i&1),r) for m in range(4) for r in range(2)]
    count=ef=es=0
    for patches in combinations_with_replacement(b,3):
        for d in range(4):
            f,s=test(p,2,d,patches);ef+=f;es+=s;count+=1
    return dict(p=p,triples_with_degree=count,full_star_checks=ef,node_forest_checks=es)

def lines(p):
    data={}
    for x in range(p):
        for z,y in [((x,0),0),((0,x),0),((x,x),x)]:
            assert data.setdefault(z,y)==y
    deg=[]
    for d in range(4):
        A=[row(p,z,lower(p,2,d)) for z in data];B=[v+[y] for v,y in zip(A,data.values())];deg.append(rank(p,A)==rank(p,B))
    assert deg[0:2]==[False,False];return dict(p=p,extension_d0_3=deg)

def jump(p):
    data={k:v for x in range(p) for k,v in [((x,0),0),((0,x),0),((x,x),x)]}
    verdict=[]
    for d in [p-1,p]:
        A=[row(p,x,lower(p,2,d)) for x in data];B=[v+[y] for v,y in zip(A,data.values())]
        a,b=rank(p,A),rank(p,B);assert (a==b)==(d==p)
        verdict.append([d,a,b])
    return dict(p=p,degree_rank_augmented=verdict)

if __name__=='__main__':print(json.dumps(dict(patches=[all_cases(p) for p in (2,3)],lines=[lines(p) for p in (2,3,5,7)],jump=[jump(p) for p in (2,3,5,7,11,13)]),indent=2))
