"""Fixed, positive arithmetic examples only. Reuses the exact RND-003 mathematics."""
from pathlib import Path
import sys, math
sys.path.insert(0,str(Path(__file__).resolve().parent/'basis'))
from construct import Engine,verify,divide
from weighted import universal
p=21888242871839275222246405745257275088548364400416034343698204186575808495617
if not __debug__:raise RuntimeError('Do not disable checks')

def design():
    for group,values in [('I',(2,5,7)),('II',(2,4,8))]:
        for a in values:
            for family in ('mono','sym'):
                for j in (1,2,4,8,16):yield group,a,family,j

def points(group,a):
    order=2*a-(group=='I');assert (p-1)%order==0
    for t in range(2,1000):
        w=pow(t,(p-1)//order,p);roots={pow(w,j,p) for j in range(order)}
        if len(roots)==order:break
    else:raise ValueError('root of unity not found')
    for z in sorted(roots|{0}):
        x=z*z%p
        assert (pow(x,a,p)==z if group=='I' else pow(x,a,p)*z%p==z)
        yield x,z

def direct(family,j,z):
    return pow(z,2*j,p) if family=='mono' else (pow(z+1,2*j,p)+pow(z-1,2*j,p))%p

def evaluate(c,x):
    out=0
    for k in reversed(c):out=(out*x+k)%p
    return out

def horner(c):
    out=str(c[-1])
    for v in c[-2::-1] if len(c)>1 else []:
        out='x' if out=='1' else f'({out} * x)'
        if v:out=f'({out} + {v})'
    return out

def power(t,d):
    if d==1:return t
    s=power(t,d//2);u=f'({s} * {s})'
    return f'({u} * {t})' if d%2 else u

def prepare(group,a,family,j):
    n=2*a+(group=='II');M=[0,p-1]+[0]*(n-2)+[1];P=[0,0,1]
    even=([0]*j+[1]) if family=='mono' else [2*math.comb(2*j,2*i)%p for i in range(j+1)]
    f=[0]*(2*j+1);f[::2]=even
    E=Engine(P,M,p);h=E.lookup(f);assert h
    A,Q=universal(f,h,P,M,p);cost=verify(P,M,f,h,A,Q,p)
    b=2*a if group=='I' else a+1
    B=[0,p-1]+[0]*(b-2)+[1];assert E.B==B
    ordinary=divide(even,B,p)[1];assert ordinary==h
    if group=='I':
        prefix='fn main(x: pub Field) -> pub Field {\n    let z = '+power('x',a)+';\n    assert(z*z == x);\n'
    else:
        prefix='fn main(x: pub Field, z: Field) -> pub Field {\n    assert(z*z == x);\n    assert('+power('x',a)+' * z == z);\n'
    raw=power('z',2*j) if family=='mono' else power('(z + 1)',2*j)+' + '+power('(z - 1)',2*j)
    sources={k:prefix+'    '+v+'\n}\n' for k,v in zip('ABC',(raw,horner(even),horner(h)))}
    def terms(u):return sorted([[i,j,c] for (i,j),c in u.items()])
    return dict(id=f'{group}_{a}_{family}_{j}',group=group,a=a,family=family,j=j,holdout=(group,a) in [('I',7),('II',8)],P=P,M=M,B=B,h=h,ordinary=ordinary,even=even,f=f,cost=cost,A=terms(A),Q=terms(Q),sources=sources)
