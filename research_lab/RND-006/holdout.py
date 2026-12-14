"""Weighted signed sums: independent family withheld from solver until the main run."""
from systems import generate,norm,valid
import itertools
W=((1,1,1,1,2),(1,1,1,2,3),(1,1,2,2,3),(1,1,1,1,1,2),(1,1,1,2,2,3),(1,1,2,2,3,4))

def make(p,w,seed,sat):
    n=len(w)
    if p<=2*sum(w):raise ValueError('wraparound')
    for off in range(500):
        t=generate(p,n,'tree','sum',seed+off,True);a,b,par=t['a'],t['b'],t['par']
        linear=[w[i]+sum(a[j]*w[j] for j in range(n) if par[j]==i) for i in range(n)]
        shift=sum(x*y for x,y in zip(b,w));c=sum(w)%2
        if all(v%p for v in linear) and all((shift-r)%p for r in (c,1-c)):break
    else:raise RuntimeError('cannot avoid cancellation')
    target=c if sat else 1-c
    t['eq'][-1]=norm(p,[[z,i] for i,z in enumerate(linear)]+[[shift-target]])
    t.update(id='W.%d.%s.%d.%d'%(p,'-'.join(map(str,w)),seed,int(sat)),target=target,w=list(w),law='weighted')
    return t

def cases():
    for i,w in enumerate(W):
        for p in (101,65537):
            for sat in (True,False):yield make(p,w,63101+1000*i,sat)

def oracle(t):
    p,n=t['p'],t['n'];sol=[];d={}
    for z in itertools.product([0,1],repeat=n):
        value=(sum((1-2*b)*c for b,c in zip(z,t['w']))-t['target'])%p
        if not value:sol.append(z)
        else:d[z]=pow(value,-1,p)
    if sol:
        x=[]
        for i,j in enumerate(t['par']):x.append((1-2*sol[0][i]-t['b'][i]-(0 if j is None else t['a'][i]*x[j]))%p)
        if not valid(t,x):raise ValueError('invalid model')
        return dict(status='sat',count=len(sol),witness=x)
    for i in range(n):
        for z in d:
            if z[i]:d[z]=(d[z]-d[z[:i]+(0,)+z[i+1:]])%p
    return dict(status='unsat',count=0,witness=None,degree=1+max(sum(z) for z,a in d.items() if a),top=d[(1,)*n])
