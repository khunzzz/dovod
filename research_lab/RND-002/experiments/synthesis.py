"""Reconstruct M's examples, demonstrate synthesis, check sharpness and graph semantics. Python >=3.10."""
if not __debug__:
    raise RuntimeError('Verification requires assert; run without -O')
from edges import Field,basis
from itertools import product,combinations
from collections import Counter
import json,math

def rref_kernel(F,rows,n):
    A=[list(r) for r in rows]; pivot=[]
    for i in range(n):
        j=len(pivot); k=next((p for p in range(j,len(A)) if A[p][i]),None)
        if k is None:continue
        A[j],A[k]=A[k],A[j];a=F.inv(A[j][i]);A[j]=[F.mul(a,x) for x in A[j]]
        for l in range(len(A)):
            if j==l:continue
            c=A[l][i];A[l]=[F.sub(x,F.mul(c,y)) for x,y in zip(A[l],A[j])]
        pivot.append(i)
    ker=[]
    for l in range(n):
        if l in pivot:continue
        v=[0]*n;v[l]=1
        for j,i in enumerate(pivot):v[i]=F.sub(0,A[j][l])
        ker.append(v)
    assert all(dot(F,r,v)==0 for r in rows for v in ker)
    assert len(basis(F,rows))+len(ker)==n and len(basis(F,ker))==len(ker)
    return ker

def dot(F,v,w):
    a=0
    for u,t in zip(v,w):a=F.add(a,F.mul(u,t))
    return a

def synth(F,S,labels,d):
    exps=[e for e in product(range(min(F.q,d+1)),repeat=len(S[0])) if sum(e)<=d];exps.sort(key=lambda e:(sum(e),e[::-1]))
    E=[]
    for z in S:
        row=[]
        for e in exps:
            a=1
            for v,k in zip(z,e):a=F.mul(a,F.pow(v,k))
            row.append(a)
        E.append(row)
    D=[[F.sub(u,v) for u,v in zip(E[i],E[j])] for i,j in combinations(range(len(S)),2) if labels[i]==labels[j]]
    V=rref_kernel(F,D,len(exps));ims=[[dot(F,row,v) for row in E] for v in V]; keep=basis(F,ims)
    sep=len(set(zip(*ims)));rE=len(basis(F,E));rD=len(basis(F,D));assert len(keep)==rE-rD
    return dict(d=d,rank_E=rE,rank_D=rD,dim=len(keep),separated=sep,exps=exps,generators=[V[i] for i in keep])

def partitions(n):
    if n==1:yield (0,);return
    for t in partitions(n-1):
        for a in range(max(t)+2):yield t+(a,)

def partition_test(q):
    F=Field(q);count=Counter();S=[(i,) for i in F.A]
    for P in partitions(q):
        c=len(set(P));r=q-c;table=[synth(F,S,P,d) for d in range(q)]
        if c>1:assert next(t['d'] for t in table if t['dim']>1)<=r+1
        first=next(t['d'] for t in table if t['separated']==c);assert first<=min(q-1,2*r+1)
        assert all(t['dim']>=max(1,min(q,t['d']+1)-r) for t in table)
        count[first]+=1
    return dict(q=q,partitions=sum(count.values()),least_generating_degree=dict(count))

def scalar():
    F=Field(5);S=[(1,),(4,),(2,),(3,)];P=[0,0,1,2];out=[]
    for d in range(4):
        good=[c for c in product(F.A,repeat=d+1) if F.eval(c,1)==F.eval(c,4)]
        C=len({tuple(F.eval(c,t[0]) for c in good) for t in S});t=synth(F,S,P,d)
        assert C==t['separated'] and len(good)==5**t['dim'];out.append((len(good),C))
    assert out==[(5,1),(5,1),(25,2),(125,3)];return out

def joint():
    F=Field(5);S=list(product(F.A,repeat=2));P=[(a-b)**2%5 for a,b in S];t=[synth(F,S,P,d) for d in range(5)]
    assert [(u['rank_E'],u['rank_D'],u['separated']) for u in t]==[(1,0,1),(3,2,1),(6,4,3),(10,8,3),(15,12,3)]
    return t

def sharp(q,d,k):
    F=Field(q);fib={i:[x for x in F.A if F.pow(x,d)==i] for i in F.A};blocks=[B for a,B in fib.items() if a and len(B)==d][:k+1]
    assert len(blocks)==k+1;C=[B[0] for B in blocks];E=list(combinations(C,2))+[(B[0],t) for B in blocks for t in B[1:]+[0]]
    for u,v in E:
        if v in C:S=(set(C)-{u,v})|{0}; f=lambda t:F.pow(t,d)
        else:
            S=set(C)-{u};roots=([t for t in blocks[C.index(u)]+[0] if t!=v]);assert len(roots)==d
            def f(t):
                a=1
                for z in roots:a=F.mul(a,F.sub(t,z))
                return a
        assert len(S)==k and [(x,y) for x,y in E if x not in S and y not in S and f(x)!=f(y)]==[(u,v)]
    assert len(E)==(k+1)*d+math.comb(k+1,2)
    return [q,d,k,len(E)]

def graph_reduction(q):
    F=Field(q);rows=list(product(F.A,repeat=2));N=tot=0
    qs=[(s,f) for s in [None,*F.A] for f in product(F.A,repeat=3)]
    for mask in range(1<<len(rows)):
        R=[r for i,r in enumerate(rows) if mask>>i&1];E={(a,b) for (x,a),(y,b) in combinations(R,2) if x==y and a!=b};N+=1
        for s,f in qs:
            Y={x:set() for x in F.A}
            for x,z in R:
                if z!=s:Y[x].add(F.eval(f,z))
            assert all(len(y)<=1 for y in Y.values())==all(s in (a,b) or F.eval(f,a)==F.eval(f,b) for a,b in E);tot+=1
    return dict(q=q,relations=N,comparisons=tot)

if __name__=='__main__':
    print(json.dumps(dict(partitions=[partition_test(q) for q in (2,3,4,5,7)],scalar=scalar(),joint=joint(),sharp=[sharp(q,d,k) for q in (2,3,4,5,7) for d in range(1,q) if (q-1)%d==0 for k in range((q-1)//d)],project=[graph_reduction(q) for q in (2,3)]),indent=1))
