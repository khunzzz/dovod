"""R1 follow-up: explicitly verify the determinant coefficients, including saturation.
Use a separate log table for GF(4). No imports from other experiment scripts.
"""
from itertools import combinations
import json
if not __debug__:raise RuntimeError('Verification requires assert; run without -O')

def verify(q):
    K=range(q)
    def add(a,b):return a^b if q==4 else (a+b)%q
    def sub(a,b):return a^b if q==4 else (a-b)%q
    def mul(a,b):
        if not a or not b:return 0
        return 1+(a+b-2)%3 if q==4 else a*b%q
    def value(f,z):
        r=0
        for a in f[::-1]:r=add(mul(r,z),a)
        return r
    def roots(xs):
        a=[1]
        for x in xs:
            b=[0]*(len(a)+1)
            for j,c in enumerate(a):b[j]=sub(b[j],mul(x,c));b[j+1]=add(b[j+1],c)
            a=b
        return a
    def remainder(a,modulus):
        a=a.copy()
        while len(a)>=len(modulus):
            k=len(a)-len(modulus);lead=a[-1]
            for j,c in enumerate(modulus):a[j+k]=sub(a[j+k],mul(c,lead))
            assert a.pop()==0
        return a
    nreduced=nzero=columns=scalars=0
    for k in K:
        s=min(k,q-2)
        for d in range(1,q+1):
            m=min(s+d,q-1);index=[(i,j) for i in range(s+1) for j in range(i+1,m+1)]
            for size in range(k+1):
                for S in combinations(K,size):
                    g=roots(S);mod=roots(K)
                    for j0 in range(d+1):
                        columns+=1;f=[0]*j0+[1];gf=[0]*j0+g
                        if size>s:coeff=[0]*len(index);nzero+=1
                        else:
                            if len(gf)>q:nreduced+=1
                            h=remainder(gf,mod); gg=g+[0]*(m+1-len(g));hh=h+[0]*(m+1-len(h))
                            assert len(hh)==len(gg)==m+1
                            coeff=[sub(mul(gg[i],hh[j]),mul(gg[j],hh[i])) for i,j in index]
                        for u,v in combinations(K,2):
                            z=0;pu=[1];pv=[1]
                            for _ in range(m):pu.append(mul(pu[-1],u));pv.append(mul(pv[-1],v))
                            for c,(i,j) in zip(coeff,index):z=add(z,mul(c,sub(mul(pu[i],pv[j]),mul(pu[j],pv[i]))))
                            ref=mul(mul(value(g,u),value(g,v)),sub(value(f,v),value(f,u)))
                            assert z==ref and bool(z)==(u not in S and v not in S and value(f,u)!=value(f,v));scalars+=1
    return dict(q=q,monomial_columns=columns,reduced=nreduced,forced_zero=nzero,scalar_tests=scalars)
if __name__=='__main__':print(json.dumps([verify(q) for q in [2,3,4,5]],indent=1))
