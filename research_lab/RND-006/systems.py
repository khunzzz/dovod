"""Own synthetic systems in triangular affine coordinates over odd prime fields."""
from math import prod,comb
from random import Random

def parents(n,shape):
    if shape=='blocks':return [None if i%2==0 else i-1 for i in range(n)]
    return [None]+[{'path':i-1,'star':0,'tree':(i-1)//2}[shape] for i in range(1,n)]

def norm(p,terms):
    d={}
    for c,*indices in terms:
        m=tuple(sorted(indices));d[m]=(d.get(m,0)+c)%p
    return [[c,*ix] for ix,c in sorted(d.items()) if c]

def generate(p,n,shape,law,seed,sat,unit=False):
    if law not in ('line','square','sum') or p<5 or n<2 or (law=='sum' and p<=2*n):raise ValueError('field, size or law')
    rng=Random(seed);par=parents(n,shape);a=[rng.randrange(1,p) for _ in par]
    # Disallow structural cancellation in the checksum of sum/line. The same
    # edge coefficients are reused across graph types on a matched seed.
    if law!='square':
        def admissible():
            for h in ['path','star','tree','blocks']:
                g=parents(n,h)
                if any((1+sum(a[j] for j in range(n) if g[j]==i))%p==0 for i in range(n)):return False
            return True
        for _ in range(500):
            if admissible():break
            a=[rng.randrange(1,p) for _ in par]
        else:raise RuntimeError('no noncancelling edge coefficients')
    b=[rng.randrange(2,p-1) for _ in par]
    # A direct coordinate obstruction is used only in square; sum has a
    # global obstruction while every individual square equation has roots.
    non=next(t for t in range(2,p) if pow(t,(p-1)//2,p)==p-1)
    rhs=[1]*n
    if law=='square' and not sat:rhs[-1]=non
    for i in range(n):
        if b[i]*b[i]%p==non and i==n-1 and law=='square':b[i]=next(j for j in range(2,p-1) if j*j%p!=non)
    k=n//2;target=None
    if law=='sum':target=n-2*k if sat else 1-(n%2)
    if law=='line':target=n if sat else n-1
    if target is not None:
        options=(n,n-1) if law=='line' else (n-2*k,1-(n%2))
        candidates=list(range(2,min(100,p-1)))
        b[-2:]=next([u,v] for u in [b[-2]]+candidates for v in [b[-1]]+candidates
                    if all((sum(b[:-2])+u+v-t)%p for t in options))
    coords=[[[1,i],[b[i]]]+([[a[i],j]] if j is not None else []) for i,j in enumerate(par)]
    eq=[]
    for terms,r in zip(coords,rhs):
        e=terms if law=='line' else [[x*y,*u,*v] for x,*u in terms for y,*v in terms]
        eq.append(norm(p,e+[[-r]]))
    if target is not None:eq.append(norm(p,[term for terms in coords for term in terms]+[[-target]]))
    return dict(id=f'{p}.{n}.{shape}.{law}.{seed}.{int(sat)}',p=p,n=n,shape=shape,law=law,seed=seed,par=par,a=a,b=b,rhs=rhs,target=target,eq=eq)

def weights(t):return [len(e) for e in t['eq'][:t['n']]]

def valid(t,x):
    if x is None or len(x)!=t['n'] or any(type(v)!=int or not 0<=v<t['p'] for v in x):return False
    return all(sum(c*prod(x[i] for i in m) for c,*m in e)%t['p']==0 for e in t['eq'])

def proof(t):
    n,p=t['n'],t['p'];law=t['law'];target=t['target'];k=0
    if law=='line':count=int((target-n)%p==0)
    elif law=='square':count=prod(1 if v==0 else 2 if pow(v,(p-1)//2,p)==1 else 0 for v in t['rhs'])
    elif law=='sum':
        choices=[j for j in range(n+1) if (n-2*j-target)%p==0];count=sum(comb(n,j) for j in choices)
        if choices:k=choices[0]
    else:raise ValueError(law)
    xs=[]
    if count:
        for i,j in enumerate(t['par']):xs.append(((-1 if i<k else 1)-t['b'][i]-(t['a'][i]*xs[j] if j!=None else 0))%p)
        if not valid(t,xs):raise ValueError('bad construction')
    return dict(count=count,status='sat' if count else 'unsat',witness=xs if count else None)
