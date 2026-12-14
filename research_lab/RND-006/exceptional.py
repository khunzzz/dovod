"""Independent integer Walsh numerators, grouped by degree, before all solver timings."""
from itertools import product
from math import gcd,prod,lcm
from fractions import Fraction
import json
from holdout import W

def factors(n):
    if n<1:raise ValueError(n)
    i=2
    while i*i<=n:
        if n%i==0:yield i
        while n%i==0:n//=i
        i+=1
    if n>1:yield n

def profile(w,T):
    n=len(w);cube=list(product((-1,1),repeat=n));N=len(cube)
    values=[sum(a*b for a,b in zip(w,u))-T for u in cube]
    if 0 in values:raise ValueError('not invertible')
    L=lcm(*values);g=[0]*(n+1);nums=[];floor=max(max(map(abs,values)),2)
    for mask in range(N):
        b=sum((L//v)*prod(x for i,x in enumerate(u) if mask>>i&1) for u,v in zip(cube,values))
        k=mask.bit_count();g[k]=gcd(g[k],b);nums.append(b)
    for u,v in zip(cube,values):
        assert v*sum(a*prod(x for i,x in enumerate(u) if mask>>i&1) for mask,a in enumerate(nums))==L*N
    degree=1+max(k for k,x in enumerate(g) if x)
    primes=list(factors(g[degree-1]));exceptions=[]
    for p in primes:
        if p<=floor:continue
        d=1+max(k for k,x in enumerate(g) if x%p)
        assert d<degree
        exceptions.append([p,d])
    return dict(weights=list(w),T=T,floor=floor,lcm=L,gcd_by_degree=g,degree_Q=degree,top_primes=primes,exceptions=exceptions,
                coefficients=[str(Fraction(x,N*L)) for x in nums])

def study():return [profile(w,1-sum(w)%2) for w in (*W,(1,2,3,4,11))]
if __name__=='__main__':print(json.dumps(study(),indent=2))
