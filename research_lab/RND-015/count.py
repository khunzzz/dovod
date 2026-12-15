"""Expand only the depth-one maps over Z; finite differences by monomials."""
from itertools import product
from run import need
import json

def add(a,b):
    v=a.copy()
    for k,c in b.items():v[k]=v.get(k,0)+c
    return {k:c for k,c in v.items() if c}
def neg(a):return {k:-v for k,v in a.items()}
def mul(a,b):
    v={}
    for (i,j),c in a.items():
        for (k,l),e in b.items():v[i+k,j+l]=v.get((i+k,j+l),0)+c*e
    return {k:c for k,c in v.items()if c}
def expand(w,a):
    x,y={(1,0):1},{(0,1):1}
    for op,n in zip(w,(a,14-a),strict=True):
        if op=='H':x,y=y,add(add(mul(y,y),{(0,0):n}),neg(x))
        else:x,y=add(add(mul(x,x),{(0,0):n}),neg(y)),x
    return x,y

def sec(n,x,u):return sum(x**i*u**(n-1-i) for i in range(n))
def row(poly,x,y,u,v):
    return (sum(c*sec(i,x,u)*y**j for (i,j),c in poly.items()),sum(c*u**i*sec(j,y,v) for (i,j),c in poly.items()))
def census(w,a,q):
    f,g=expand(w,a);zeros=axis=seen=0
    for x,y,u,v in product(range(q),repeat=4):
        i,j=row(f,x,y,u,v);k,l=row(g,x,y,u,v);det=(i*l-j*k)%q
        goal={'HH':1+(y+v)*(y*y-x-v*v+u),'KK':1+(x+u)*(u*u-v-x*x+y),'HK':1,'KH':1}[w]
        need(det==goal%q,'polynomial path');seen+=1
        if not det:zeros+=1;axis+=int(x==u or y==v)
    need(zeros==(q*q*(q-1) if w[0]==w[1] else 0),'census')
    return dict(w=w,a=a,q=q,seen=seen,zeros=zeros,axis=axis)
def all_counts():return [census(w,a,p)for p in (2,3,5,7) for w in ('HH','HK','KH','KK')for a in (3,11)]
if __name__=='__main__':print(json.dumps(all_counts(),indent=2,sort_keys=True))
