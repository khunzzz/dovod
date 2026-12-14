"""Fixed RND-004 polynomial equality dataset. No ACIR, queries or solver."""
from pathlib import Path
import hashlib,json
P=21888242871839275222246405745257275088548364400416034343698204186575808495617
PIN='2be24205c89eef3b821194dadc1b343b22607bf75b191e2b0068e57ba277f4e9'

def corpus():
    raw=(Path(__file__).parent/'data/certificates.json').read_bytes()
    if hashlib.sha256(raw).hexdigest()!=PIN:raise ValueError('Changed dataset')
    data=json.loads(raw)
    if len(data)!=60 or len({r['id'] for r in data})!=60:raise ValueError('Wrong inventory')
    return data

def add(d,k,x):
    y=(d.get(k,0)+x)%P
    if y:d[k]=y
    else:d.pop(k,None)

def conv(m,terms):
    d={}
    for i,j,c in terms:
        for k,v in enumerate(m):
            if v:add(d,(i,j+k),c*v)
    return d

def first(t):return conv(t['M'],t['A'])

def second(t):
    d=conv(t['P'],t['Q'])
    for i,j,c in t['Q']:add(d,(i+1,j),-c)
    return d

def join(t,a,b):
    d=a.copy()
    for k,v in b.items():add(d,k,v)
    for j,v in enumerate(t['f']):add(d,(0,j),-v)
    for i,v in enumerate(t['h']):add(d,(i,0),v)
    return not d

def check(t):return join(t,first(t),second(t))

def reference(t):
    # Independent dense arrays, z-degree bounds from all formal product terms.
    nx=max([len(t['h'])]+[i+2 for i,j,c in t['A']+t['Q']]);nz=max([len(t['f'])]+[j+len(t[g]) for g,k in [('M','A'),('P','Q')] for i,j,c in t[k]])
    lhs=[[0]*nz for _ in range(nx)];rhs=[[0]*nz for _ in range(nx)]
    for j,c in enumerate(t['f']):lhs[0][j]+=c
    for i,c in enumerate(t['h']):lhs[i][0]-=c
    for g,k in [('M','A'),('P','Q')]:
        for d,v in enumerate(t[g]):
            for i,j,c in t[k]:rhs[i][j+d]+=v*c
    for i,j,c in t['Q']:rhs[i+1][j]-=c
    return all((x-y)%P==0 for u,v in zip(lhs,rhs) for x,y in zip(u,v))

def lhs(t):
    d={}
    for j,c in enumerate(t['f']):add(d,(0,j),c)
    for i,c in enumerate(t['h']):add(d,(i,0),-c)
    return tuple(sorted(d.items()))

def combine(t,a,b):
    d=a.copy()
    for k,v in b.items():add(d,k,v)
    result=tuple(sorted(d.items()))
    return result==lhs(t),result

def payload(t):return combine(t,first(t),second(t))

def confirm(keys,responses,ref=None):
    expected=set(keys);observed={}
    if len(keys)!=len(expected):raise ValueError('Repeated task')
    for k,v in responses:
        if k not in expected or k in observed or (v is not True if ref is None else v!=(True,ref[k[1]])):raise ValueError(('Bad result',k))
        observed[k]=v
    if len(observed)!=len(expected):raise ValueError('Missing task')
    return tuple((k,observed[k]) for k in keys)
