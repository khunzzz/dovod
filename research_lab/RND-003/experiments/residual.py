"""Cross-check quotient Q by Horner and direct weighted bounds against the witness in 06."""
from weighted import universal,wt
from construct import Engine,verify,gen,product,trim,plus,divide,times
from itertools import product as cart
import json
if not __debug__: raise ValueError('Assertions required')

def run(p,m,n,d):
    count=checked=0
    for c in cart(range(p),repeat=m):
        P=list(c)+[1]
        for g in cart(range(p),repeat=n):
            M=list(g)+[1]; E=Engine(P,M,p); K=[];a=[1]
            for j in range(n+3):
                a=divide(a,M,p)[1];K.append(len(a)-1 if a else None);a=times(a,P,p)
            for fc in cart(range(p),repeat=d+1):
                f=trim(list(fc));h0=E.lookup(f)
                if h0 is None:continue
                for l in ([],[1],[1,1]):
                    h=plus(h0,times(E.B,l,p),p);A,Q=universal(f,h,P,M,p)
                    Q2={};r=[];k=max(0,len(h)-1)
                    for i in range(k,0,-1):
                        r=divide(plus(times(P,r,p),[h[i]],p),M,p)[1]
                        for j,v in enumerate(r):
                            if v:Q2[i-1,j]=v
                    assert Q2==Q;G,Z=gen(P,M);V=product(Z,A,p);U=product(G,Q,p);count+=1
                    for u,v in [(1,2),(1,1),(m,1),(m+1,1),(2*m+1,2)]:
                        J=0
                        if n==0:J=k*u
                        elif k>0:J=max(m*v,u)+u*(k-1)+max(v*t-u*j for j,t in enumerate(K[:k]) if t is not None)
                        cost=max(0,v*(len(f)-1),J);assert cost==max(0,wt(V,u,v),wt(U,u,v));checked+=1
    return dict(p=p,m=m,n=n,d=d,Q_matches=count,profile_matches=checked)

if __name__=='__main__':print(json.dumps([run(*v) for v in [(2,2,0,3),(2,2,1,3),(2,2,2,3),(2,2,3,3),(2,3,2,2),(3,2,2,2)]],indent=2))
