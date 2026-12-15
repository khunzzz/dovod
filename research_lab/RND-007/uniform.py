"""Small-field check of the common-node theorem. Only explicit polynomial spaces."""
from itertools import product,combinations
import json,math

def require(ok):
    if not ok:raise ValueError('rank check failed')

def rank(a,p):
    basis={}
    for v in a:
        row=[x%p for x in v]
        for i in range(len(row)):
            if row[i]==0:continue
            if i not in basis:
                c=pow(row[i],-1,p);basis[i]=[c*y%p for y in row];break
            row=[(x-row[i]*y)%p for x,y in zip(row,basis[i])]
    return len(basis)

def vector(kind,z,p):
    if kind=='empty':return ()
    if kind=='line':return ((z[0]**2-z[0])%p,)
    if kind=='squares':return tuple(x*x%p for x in z)
    if kind=='axis':
        # Two separate delta functions on a single coordinate line (not quadratic).
        return tuple(int(z==(a,)+(0,)*(len(z)-1)) for a in (1,2))
    raise ValueError(kind)

def row(pt,l,h,p,kind):
    z,u,y=pt[:-2],pt[-2],pt[-1];s=u-sum(x*a for x,a in zip(z,l));t=y-sum(x*a for x,a in zip(z,h))
    return tuple(v%p for v in (t,s,u*s,y*s,*(x*s for x in z),*vector(kind,z,p)))

def check(p,d,kind):
    vals=list(product(range(p),repeat=d));r=len(vector(kind,vals[0],p));R=lambda x:vector(kind,x,p)
    matching=next(g for i in range(min(r,d),-1,-1) for g in combinations(vals[1:],i) if rank(g,p)==rank(list(map(R,g)),p)==i)
    s=len(matching);b=list(matching);e=list(matching)
    for v in vals:
        if len(b)<d and rank(b+[v],p)>len(b):b.append(v)
        if len(e)<r and rank(list(map(R,e+[v])),p)>len(e):e.append(v)
    require(len(b)==d and len(e)==r and len(set(b)&set(e))==s)
    pts=[(0,)*d+t for t in ((0,1),(1,0),(p-1,0),(1,1))]+[x+(u,0) for x in b for u in [0,1]]+[x+(0,0) for x in e[s:]]
    require(len(pts)==len(set(pts))==4+2*d+r-s)
    count=0
    for l,h in product(vals,repeat=2):
        require(rank([row(pt,l,h,p,kind) for pt in pts],p)==4+d+r);count+=1
    return dict(p=p,d=d,r=r,kind=kind,s=s,N=4+d+r,m=len(pts),points=pts,pairs=count)

def small():
    # Discard a 5-subset at its first failed pair of linear forms.
    pts=list(product(range(3),repeat=3));subsets=list(combinations(range(len(pts)),5));survivors=list(subsets);trace=[]
    for l,h in product(range(3),repeat=2):
        mat=[row(pt,(l,),(h,),3,'empty') for pt in pts]
        survivors=[s for s in survivors if rank([mat[i] for i in s],3)==5];trace.append([l,h,len(survivors)])
    require(len(subsets)==math.comb(27,5) and not survivors)
    return dict(subsets=len(subsets),surviving_after=trace,universal_5=len(survivors),construction=check(3,1,'empty'))

def all_checks():
    rows=[check(p,d,k) for p,d in [(3,1),(3,2),(3,3),(5,2),(7,2)] for k in ('empty','line','squares','axis')]
    return dict(small=small(),experiments=rows,combinations=sum(x['pairs'] for x in rows))
if __name__=='__main__':print(json.dumps(all_checks(),indent=2))
