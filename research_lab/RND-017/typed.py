"""Typed ABI values for the reviewed, fixed return shapes."""
import ast,re
from batch import P,need

def answer(i,t):
    if i==13:
        b,n=t;need(type(b)is bool and type(n)is int and 0<n<2**128)
        return (-int(b)*pow(n,-1,P)%P,b,'OLET',False)
    if i==17:return -(79%6)
    if i==32:return ('YSN','EAR')
    need(i==49);return ((('RSRG',-1386375159,'B'),318820015,18669600558756424318081027371862772794,(True,-8125551272153357260)),1938724158,'Y')

def flat(t,x):
    k=t['kind']
    if k=='tuple':
        need(type(x)is tuple and len(x)==len(t['fields']));return [n for a,v in zip(t['fields'],x,strict=True) for n in flat(a,v)]
    if k=='string':
        need(type(x)is str and len(x.encode())==t['length']);return list(x.encode())
    if k=='boolean':need(type(x)is bool);return [int(x)]
    need(type(x)is int)
    if k=='field':need(0<=x<P);return [x]
    need(k=='integer' and t['sign'] in ('signed','unsigned'));m=1<<t['width'];lo=-(m//2) if t['sign']=='signed' else 0;need(lo<=x<lo+m);return [x%m]

def width(t):
    k=t['kind']
    if k=='tuple':return sum(map(width,t['fields']))
    if k=='array':return t['length']*width(t['type'])
    if k=='string':return t['length']
    need(k in ('boolean','integer','field'));return 1

def parsed(s):
    m=re.fullmatch(r'\[native\] Circuit witness successfully solved\n\[native\] Circuit output: ([^\n]+)\n',s)
    if m is None:raise ValueError('VM framing')
    t=re.sub(r'\b(true|false)\b',lambda z:z[1].capitalize(),m[1]);return ast.literal_eval(t)
