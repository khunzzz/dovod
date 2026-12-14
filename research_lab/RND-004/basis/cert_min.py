"""One-column shifted reduction vs independent coefficient-space membership. Prime fields, Python 3.10+."""
import itertools as it, json
if not __debug__:raise ValueError('Run without -O')

def trim(v):
    while v and not v[-1]:v.pop()
    return v

def plus(a,b,p,c=1):
    w=list(a)+[0]*max(0,len(b)-len(a))
    for i,y in enumerate(b):w[i]=(w[i]+c*y)%p
    return trim(w)

def times(a,b,p):
    w=[0]*(len(a)+len(b))
    for i,x in enumerate(a):
        for j,y in enumerate(b):w[i+j]=(w[i+j]+x*y)%p
    return trim(w)

def divide(a,b,p,stats=None):
    if not b or b[-1]%p==0:raise ValueError('nonzero normalized divisor required')
    r=trim(list(a));h=[0]*max(0,len(r)-len(b)+1);inv=pow(b[-1],-1,p)
    while len(r)>=len(b):
        i=len(r)-len(b);h[i]=r[-1]*inv%p
        for j,c in enumerate(b):
            r[i+j]=(r[i+j]-h[i]*c)%p
            if stats is not None:stats['updates']+=1
        trim(r)
    return trim(h),r

def compose(a,b,p):
    z=[]
    for x in reversed(a):z=plus(times(z,b,p),[x],p)
    return z

def roots(S,p):
    z=[1]
    for x in sorted(S):z=times(z,[(-x)%p,1],p)
    return z

def eval_at(a,t,p):
    v=0
    for x in reversed(a):v=(x+t*v)%p
    return v

def split(a,P,p):
    w=[[] for _ in P[1:]]
    while a:
        a,r=divide(a,P,p)
        for i,t in enumerate(w):t.append(r[i] if i<len(r) else 0)
    return [trim(x) for x in w]

def reduce_one(P,M,B,f,h,p):
    n=len(M)-1;m=len(P)-1
    a,r=divide(plus(f,compose(h,P,p),p,-1),M,p);assert not r
    b,r=divide(compose(B,P,p),M,p);assert not r
    v=[h]+split(a,P,p);w=[B]+[plus([],s,p,-1) for s in split(b,P,p)]
    weights=[0]+list(range(n,n+m))
    def score(t):return max([0,len(f)-1]+[len(y)-1+s for y,s in zip(t,weights) if y])
    lead=max((len(y)-1+s,i) for i,(y,s) in enumerate(zip(w,weights)) if y)[1]
    c,_=divide(v[lead],w[lead],p);reduced=[plus(x,times(c,y,p),p,-1) for x,y in zip(v,w)]
    # C: canonical h is already optimal, and every other lift obeys the exact filtration.
    if len(h)<len(B):
        assert score(v)==score(reduced)
        gap=max(len(y)-1+s for y,s in zip(w,weights) if y)
        for l in [[1],[1,1],[0,0,1]]:
            z=[plus(x,times(l,y,p),p) for x,y in zip(v,w)]
            assert score(z)==max(score(v),gap+len(l)-1)
    return score(v),score(reduced),reduced[0],lead

def coefficient_basis(P,M,p,D,free):
    # Dense bivariate coefficient test by sparse elimination. x,z exponents are pairs.
    rows={}
    def insert(r):
        while r:
            i=max(r);a=r[i]
            if i not in rows:
                rows[i]={j:v*pow(a,-1,p)%p for j,v in r.items()};return
            for j,v in rows[i].items():
                b=(r.get(j,0)-a*v)%p
                if b:r[j]=b
                else:r.pop(j,None)
    for poly,with_x in [(P,True),(M,False)]:
        for i in range(D-len(poly)+2):
            for j in range(D-len(poly)+2-i):
                v={(i,j+k):t for k,t in enumerate(poly) if t}
                if with_x:v[i+1,j]=p-1
                insert(v)
    if free:
        for i in range(D+1):insert({(i,0):1})
    def check(f,h):
        r={(0,j):x for j,x in enumerate(f) if x}
        for i,x in enumerate(h):r[i,0]=(r.get((i,0),0)-x)%p
        r={i:a for i,a in r.items() if a}
        if any(i+j>D for i,j in r):return False
        while r:
            i=max(r);a=r[i]
            if i not in rows:return False
            for j,v in rows[i].items():
                b=(r.get(j,0)-a*v)%p
                if b:r[j]=b
                else:r.pop(j,None)
        return True
    return check

def sweep(p,m,d):
    count=better=zero=0;example=None;fixed_count=0
    for co in it.product(range(p),repeat=m):
        P=list(co)+[1]
        for mask in range(1<<p):
            S=[i for i in range(p) if mask>>i&1]; M=roots(S,p);X={z:eval_at(P,z,p) for z in S};B=roots(set(X.values()),p);cache={}
            def oracle(D,free):
                if (D,free) not in cache:cache[D,free]=coefficient_basis(P,M,p,D,free)
                return cache[D,free]
            for t in it.product(range(p),repeat=d+1):
                f=trim(list(t));y={z:eval_at(f,z,p) for z in S};xs=set(X.values())
                if len(set((X[z],y[z]) for z in S))!=len(xs):continue
                h=[]
                for x in xs:
                    b=roots(xs-{x},p);v=next(y[z] for z in S if X[z]==x);h=plus(h,b,p,v*pow(eval_at(b,x,p),-1,p))
                fixed,opt,H,lead=reduce_one(P,M,B,f,h,p);count+=1;zero+=opt==0
                assert oracle(opt,True)(f,[]) and (not opt or not oracle(opt-1,True)(f,[]))
                assert oracle(opt,False)(f,H)
                for h1 in (h,plus(h,B,p)):
                    v,u,_,_=reduce_one(P,M,B,f,h1,p);fixed_count+=1
                    assert oracle(v,False)(f,h1) and (v==0 or not oracle(v-1,False)(f,h1)) and u==opt
                if fixed>opt:
                    better+=1
                    if example is None:example=dict(P=P,S=S,M=M,f=f,h=h,H=H,fixed=fixed,opt=opt,pivot=lead)
    return dict(p=p,m=m,d=d,valid=count,all_formal=(p**m)*(1<<p)*(p**(d+1)),fixed_checks=fixed_count,zeros=zero,improved=better,example=example)

def explore():
    import random
    r=random.Random(78);wins=0;good=0
    for p in (5,7,11):
        for _ in range(400):
            m=r.randrange(2,7);P=[r.randrange(p) for i in range(m)]+[1];S=r.sample(range(p),r.randrange(1,p+1));M=roots(S,p)
            B=roots({eval_at(P,z,p) for z in S},p);h=trim([r.randrange(p) for i in B[1:]]);f=divide(compose(h,P,p),M,p)[1]
            fixed,opt,H,j=reduce_one(P,M,B,f,h,p);good+=1;wins+=opt<fixed
    return dict(seed=78,trials=good,improvements=wins)

if __name__=='__main__':print(json.dumps(dict(exhaustive=[sweep(*v) for v in [(2,2,3),(2,3,3),(3,2,3),(3,3,2),(3,4,1)]],exploration=explore()),indent=2))