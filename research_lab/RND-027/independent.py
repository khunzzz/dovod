"""Counting via triangular block multiplicities. No Rust, compiler or report input."""
from math import prod
from collections import Counter

def blocks(n,m):
    if not (1<=n<=128 and 0<=m<1<<n):raise ValueError('width')
    cuts=[0]+[i for i in range(1,n) if m>>i&1]+[n]
    return [b-a for a,b in zip(cuts,cuts[1:])]

def counts(n,m):
    sizes=[1<<d for d in blocks(n,m)]
    return prod(2*b-1 for b in sizes),prod((2*b**3+b)//3 for b in sizes)

def evaluate(n,m,x,y):
    if not (0<=x<1<<n and 0<=y<1<<n):raise ValueError('input')
    s=t=c=i=0
    for d in blocks(n,m):
        b=1<<d;u,v=(x>>i)%b,(y>>i)%b
        c,z=divmod(u+v+c,b);s+=z<<i;t+=((u+v)%2)*(m&(1<<i));i+=d
    return s+(c<<n),t

def census():
    rows=[]
    for n in range(1,9):
        for m in range(1<<n):
            f=Counter((x+y,(x^y)&m) for x in range(1<<n) for y in range(1<<n))
            a,b=counts(n,m)
            if (len(f),sum(v*v for v in f.values()))!=(a,b):raise ValueError((n,m))
            rows.append((n,m,a,b))
    return rows
