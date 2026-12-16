from itertools import product


def shared(p):
    return [len({(t-t)%p for t in range(p)}),len({(t-s)%p for t,s in product(range(p),repeat=2)})]


def compose(steps,p):
    A,B=1,0
    for a,b,k in steps:
        A,B=a*A%p,(a*B+b)%p
    return [A,B]


def trial(p,n):
    steps=[(1+i%(p-1),(2*i+1)%p,1+i%(p-1)) for i in range(n)]
    A,B=compose(steps,p)
    reverse=compose(reversed(steps),p)
    checks=0
    for x in range(p):
        for ts in product(range(p),repeat=n):
            z=x
            for t,(a,b,k) in zip(ts,steps,strict=True):
                u,v=(a*z+b+t**k)%p,t
                z=(u-pow(v,k,p))%p
            if z!=(A*x+B)%p: raise ValueError((p,n,x,ts))
            checks+=1
    return dict(p=p,n=n,steps=steps,summary=[A,B],reverse=reverse,checks=checks,
                order_matters=reverse!=[A,B],shared_split=shared(p))


def run():
    trials=[trial(p,n) for p in (3,5,7,11) for n in (1,2,3)]
    return dict(trials=trials,total=sum(r['checks'] for r in trials),
                order_changes=sum(r['order_matters'] for r in trials))
