"""Exhaustive mathematical tests. Python 3.10+, stdlib. No ACIR input.
Fields of order 2,3,4,5. GF(4) uses bits for 1,a with a^2=a+1.
"""
if not __debug__:
    raise RuntimeError('Verification requires assert; run without -O')
from itertools import combinations, permutations, product
import json

class Field:
    def __init__(self,q):
        assert q in (2,3,4,5,7)
        self.q=q
        self.A=range(q)
    def add(self,x,y):return x^y if self.q==4 else (x+y)%self.q
    def sub(self,x,y):return x^y if self.q==4 else (x-y)%self.q
    def mul(self,x,y):
        if self.q!=4:return x*y%self.q
        z=(x if y&1 else 0)^((x<<1) if y&2 else 0)
        return z^7 if z&4 else z
    def pow(self,x,n):
        z=1
        for _ in range(n):z=self.mul(z,x)
        return z
    def inv(self,x):return next(y for y in self.A if self.mul(x,y)==1)
    def eval(self,f,x):
        a=0
        for b in reversed(f):a=self.add(self.mul(a,x),b)
        return a

def basis(F,rows):
    piv={};take=[]
    for i,r in enumerate(rows):
        v=list(r)
        for j,x in enumerate(v):
            if not x:continue
            if j not in piv:
                piv[j]=[F.mul(t,F.inv(x)) for t in v];take.append(i);break
            for h in range(j,len(v)):v[h]=F.sub(v[h],F.mul(x,piv[j][h]))
    return take

def checks(q,k,d):
    F=Field(q);A=F.A; E=list(combinations(A,2)); N=len(E)
    h=min(k,q-2);m=min(h+d,q-1);b=m-h
    co=[(i,j) for i in range(h+1) for j in range(i+1,m+1)]
    D=(h+1)*m-h*(h+1)//2
    rows=[[F.sub(F.mul(F.pow(u,i),F.pow(v,j)),F.mul(F.pow(u,j),F.pow(v,i))) for i,j in co] for u,v in E]
    assert len(basis(F,rows))==D==len(co)
    # Every polynomial modulo constants and nonzero scalar. Each class has unique monic representative.
    polynomials=[(0,)]+[(0,)+x+(1,) for j in range(1,d+1) for x in product(A,repeat=j-1)]
    queries={};query_basis=[];total=0
    for j in range(min(k,q)+1):
        for S in combinations(A,j):
            g=[]
            for z in A:
                a=1
                for s in S:a=F.mul(a,F.sub(z,s))
                g.append(a)
            for f in polynomials:
                total+=1;y=[F.eval(f,z) for z in A]
                # Direct comparison is independent of determinant factorization.
                mask=sum(1<<i for i,(u,v) in enumerate(E) if u not in S and v not in S and y[u]!=y[v])
                w=[F.mul(F.mul(g[u],g[v]),F.sub(y[v],y[u])) for u,v in E]
                assert mask==sum(1<<i for i,v in enumerate(w) if v)
                queries.setdefault(mask,(S,f))
                query_basis.append(w)
                if len(query_basis)>20:query_basis=[query_basis[i] for i in basis(F,query_basis)]
    query_basis=[query_basis[i] for i in basis(F,query_basis)]
    # Recompute numerical rank directly on all queries for small cases; the next witness proves the lower bound in all cases.
    C=list(range(h+1));B=list(range(h+1,m+1))
    order=[E.index(x) for x in combinations(C,2)]+[E.index((c,t)) for c in C for t in B]
    assert len(order)==D and len(basis(F,[rows[i] for i in order]))==D
    prev=0
    for i in order:
        assert any(mask&(prev|(1<<i))==1<<i for mask in queries)
        prev|=1<<i
    assert len(query_basis)==D
    # For all graphs, all distinct truth masks, and all possible next edges: is e ever first?
    max_bool=0;strict=None;example=None;trans=0;greedy_extra=None
    for G in range(1<<N):
        idx=[i for i in range(N) if G>>i&1];r=len(basis(F,[rows[i] for i in idx]))
        essential=0;next_mask=0
        for mask in queries:
            meet=mask&G
            if not meet:next_mask|=mask
            elif meet.bit_count()==1:essential|=meet
        if essential==G and G.bit_count()>max_bool:
            max_bool=G.bit_count();example=[E[i] for i in idx]
        if essential!=G and r==len(idx) and strict is None:strict=[E[i] for i in idx]
        for i in range(N):
            if G>>i&1:continue
            trans+=1;rise=len(basis(F,[rows[j] for j in idx]+[rows[i]]))>r
            assert not(next_mask>>i&1) or rise
            if rise and not(next_mask>>i&1) and greedy_extra is None:greedy_extra=([E[j] for j in idx],E[i])
    assert max_bool<=D
    if h==0 or d==1:assert max_bool==D
    return dict(q=q,k=k,d=d,D=D,numerical_rank=len(query_basis),monic_queries=total,masks=len(queries),graphs=1<<N,prefix_transitions=trans,max_boolean=max_bool,boolean_example=example,rank_vs_minimal_boolean=strict,rank_greedy_extra=greedy_extra)

if __name__=='__main__':
    out=[checks(q,k,d) for q in (2,3,4,5) for k in range(q) for d in range(1,q+1)]
    print(json.dumps({'cases':len(out),'sum_transitions':sum(t['prefix_transitions'] for t in out),'sum_queries':sum(t['monic_queries'] for t in out),'rows':out},indent=1))
