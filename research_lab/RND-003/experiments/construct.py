"""Scalar synthesis for given monic P,M without roots, using only K[z]/M.
Prime fields only in this program. A certificate has unrestricted mixed multipliers.
Sparse bivariate polynomials use (x power,z power); univariate lists are low first.
"""
from cert_min import plus,times,trim,divide,compose,split,roots,eval_at,coefficient_basis
import itertools as it, json
if not __debug__:raise ValueError('Run without -O')

def accumulate(A,i,j,c,p):
    v=(A.get((i,j),0)+c)%p
    if v:A[i,j]=v
    else:A.pop((i,j),None)

def product(U,V,p):
    A={}
    for (i,j),a in U.items():
        for (k,l),b in V.items():accumulate(A,i+k,j+l,a*b,p)
    return A

def gen(P,M):
    return ({**{(0,j):c for j,c in enumerate(P) if c},(1,0):-1},{(0,j):c for j,c in enumerate(M) if c})

def lhs(f,h,p):
    F={(0,j):c%p for j,c in enumerate(f) if c%p}
    for i,c in enumerate(h):accumulate(F,i,0,-c,p)
    return F

def verify(P,M,f,h,A,Q,p):
    G,J=gen(P,M);K=product(G,Q,p);T=product(J,A,p)
    deg=max([0]+[sum(e) for e in K]+[sum(e) for e in T])
    for (i,j),v in K.items():accumulate(T,i,j,v,p)
    if T!=lhs(f,h,p):raise ValueError('not a polynomial identity')
    return deg

class Engine:
    def __init__(self,P,M,p):
        assert P[-1]==M[-1]==1 and len(P)>=3
        self.P,self.M,self.p=P,M,p
        self.pivots=[]
        R=divide(P,M,p)[1];power=divide([1],M,p)[1]
        for k in range(len(M)):
            v,h=self.project(power,[0]*k+[1]);
            if not v:
                assert len(h)==k+1 and h[-1]==1
                self.B=h;return
            i=len(v)-1;inv=pow(v[i],-1,p)
            self.pivots.append((i,times(v,[inv],p),times(h,[inv],p)))
            power=divide(times(power,R,p),M,p)[1]
        raise ValueError('no dependence')
    def project(self,v,h):
        for i,b,u in self.pivots:
            if i<len(v) and v[i]:
                a=v[i];v=plus(v,b,self.p,-a);h=plus(h,u,self.p,-a)
        return v,h
    def lookup(self,f):
        v,w=self.project(divide(f,self.M,self.p)[1],[])
        if v:return None
        return plus([],w,self.p,-1)
    def prove(self,f):
        P,M,p=self.P,self.M,self.p;h=self.lookup(f)
        if h is None:return None
        a,r=divide(plus(f,compose(h,P,p),p,-1),M,p);assert not r
        A={(i,j):c for j,t in enumerate(split(a,P,p)) for i,c in enumerate(t) if c}
        G,J=gen(P,M);U=lhs(f,h,p);Q={};m=len(P)-1
        for (i,j),v in product(J,A,p).items():accumulate(U,i,j,-v,p)
        while U:
            i,j=max(U,key=lambda t:(t[1],t[0]));assert j>=m
            c=U[i,j];Q[i,j-m]=c
            for (a,b),v in G.items():accumulate(U,i+a,j-m+b,-c*v,p)
        return h,A,Q,verify(P,M,f,h,A,Q,p)

def check(p,m,d):
    stats=dict(p=p,m=m,d=d,producers=0,queries=0,yes=0,no=0,tamper_rejections=0)
    for coeff in it.product(range(p),repeat=m):
        P=list(coeff)+[1]
        for mask in range(1<<p):
            S=[z for z in range(p) if mask>>z&1];M=roots(S,p);E=Engine(P,M,p);stats['producers']+=1
            Y={z:eval_at(P,z,p) for z in S};assert E.B==roots(set(Y.values()),p)
            for fc in it.product(range(p),repeat=d+1):
                f=trim(list(fc));res=E.prove(f);stats['queries']+=1
                good=len(set(Y.values()))==len({(Y[z],eval_at(f,z,p)) for z in S})
                assert good==(res is not None)
                if not good:stats['no']+=1;continue
                stats['yes']+=1;h,A,Q,cost=res
                assert len(h)<len(E.B) and all(eval_at(f,z,p)==eval_at(h,Y[z],p) for z in S)
                altered=plus(h,[1],p)
                try:verify(P,M,f,altered,A,Q,p)
                except ValueError:stats['tamper_rejections']+=1
                else:raise AssertionError('missed constant shift')
    return stats

def example():
    p=5;P=[0,0,0,1];M=[0,2,2,1];f=[0,0,1];E=Engine(P,M,p);h,A,Q,cost=E.prove(f)
    assert cost==5 and h==[0,0,1] and not coefficient_basis(P,M,p,4,True)(f,[])
    return dict(p=p,P=P,M=M,f=f,h=h,B=E.B,A=sorted([i,j,a] for (i,j),a in A.items()),Q=sorted([i,j,c] for (i,j),c in Q.items()),degree=cost)

if __name__=='__main__':
    print(json.dumps(dict(sweeps=[check(*c) for c in [(2,2,3),(2,3,3),(3,2,3),(3,3,2),(3,4,1)]],example=example()),indent=2))
