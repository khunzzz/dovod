"""A one-witness test for 06. Pure formal polynomials; arbitrary monic M, possibly non-split.
Confirm weighted optimality by direct membership of truncated bivariate coefficient spaces.
"""
from construct import Engine,gen,product,accumulate,lhs,plus,times,trim,divide,split,compose,verify
from itertools import product as cart
from functools import lru_cache
import json
if not __debug__:raise ValueError('Run without -O')

def T(a,P,p):return {(i,j):v for j,r in enumerate(split(a,P,p)) for i,v in enumerate(r) if v}

def sub(U,V,p):
    R=U.copy()
    for (i,j),v in V.items():accumulate(R,i,j,-v,p)
    return R

def universal(f,h,P,M,p):
    G,J=gen(P,M);F,_=divide(f,M,p);H,_=divide(compose(h,P,p),M,p)
    A=sub({(0,j):a for j,a in enumerate(F) if a},T(H,P,p),p)
    U=sub(lhs(f,h,p),product(J,A,p),p);Q={}
    # Division by x-P, ordering by x; independent of order used in construct.py.
    while U:
        i,j=max(U);assert i>=1
        c=-U[i,j]%p;Q[i-1,j]=c
        for (a,b),v in G.items():accumulate(U,i-1+a,j+b,-c*v,p)
    verify(P,M,f,h,A,Q,p);return A,Q

def wt(U,u,v):return max((u*i+v*j for i,j in U),default=-10**6)

def bound(P,M,p,u,v,D,free):
    # Independent membership oracle using the original two generators, no normal form.
    if D<0:return lambda r:False
    R={}
    def reduce(r,save=False):
        r=r.copy()
        while r:
            i=max(r);c=r[i]
            if i not in R:
                if save:R[i]={k:x*pow(c,-1,p)%p for k,x in r.items()}
                return False
            for (a,b),w in R[i].items():accumulate(r,a,b,-w*c,p)
        return True
    for poly in gen(P,M):
        space=D-wt(poly,u,v)
        for i in range(space//u+1):
            for j in range((space-i*u)//v+1):reduce({(i+a,j+b):c%p for (a,b),c in poly.items()},True)
    if free:
        for i in range(D//u+1):reduce({(i,0):1},True)
    return reduce

def sweep(p,m,n,d):
    W=[(1,2),(1,1),(m,1),(m+1,1),(2*m+1,2)]
    q=dict(p=p,m=m,n=n,d=d,cases=0,feasible=0,weight_tests=0,profile_tests=0,naive_worse=0)
    def polys(k):return (list(a)+[1] for a in cart(range(p),repeat=k))
    for P in polys(m):
        for M in polys(n):
            E=Engine(P,M,p);B=E.B;r=len(B)-1;G,J=gen(P,M);b,rem=divide(compose(B,P,p),M,p);assert not rem
            @lru_cache(None)
            def oracle(u,v,D,free):return bound(P,M,p,u,v,D,free)
            for co in cart(range(p),repeat=d+1):
                f=trim(list(co));h=E.lookup(f);q['cases']+=1
                if h is None:continue
                q['feasible']+=1;A,Q=universal(f,h,P,M,p);MA=product(J,A,p);GQ=product(G,Q,p)
                a,_=divide(plus(f,compose(h,P,p),p,-1),M,p);naive=product(J,T(a,P,p),p)
                for u,v in W:
                    D=max(0,wt(MA,u,v),wt(GQ,u,v));D0=max(0,(len(f)-1)*v,(len(h)-1)*u);L=u*r
                    if u<=m*v:D0=max(D0,wt(naive,u,v));L=max(L,v*n+wt(T(b,P,p),u,v))
                    assert D==D0 and oracle(u,v,D,True)(lhs(f,[],p)) and not oracle(u,v,D-1,True)(lhs(f,[],p))
                    q['weight_tests']+=1;q['naive_worse']+=wt(naive,u,v)>D
                    for ell in ([1],[1,1]):
                        hh=plus(h,times(B,ell,p),p);J0=lhs(f,hh,p);D1=max(D,L+u*(len(ell)-1))
                        assert oracle(u,v,D1,False)(J0) and not oracle(u,v,D1-1,False)(J0)
                        q['profile_tests']+=1
    return dict(q,weights=W)
if __name__=='__main__':
    print(json.dumps([sweep(*v) for v in [(2,2,0,3),(2,2,1,3),(2,2,2,3),(2,2,3,3),(2,3,2,2),(3,2,2,2)]],indent=1))
