"""Formal polynomial replay of the fixed printed triples, independent of VM sampling."""
from collections import Counter, defaultdict
from itertools import combinations
import json
from math import prod
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect
import series as s

X = ({(1,0,0):1}, {(0,1,0):1}, {(0,0,1):1})


def constant(k):
    return {(0,0,0):k%s.P} if k%s.P else {}


def add(*terms):
    out = defaultdict(int)
    for term in terms:
        for e,c in term.items():
            out[e] += c
    return {e:c%s.P for e,c in out.items() if c%s.P}


def mul(left,right):
    out = defaultdict(int)
    for a,c in left.items():
        for b,d in right.items():
            out[tuple(i+j for i,j in zip(a,b,strict=True))] += c*d
    return {e:c%s.P for e,c in out.items() if c%s.P}


def compose(outer,inner):
    def substitute(poly):
        result = {}
        for exponent,coefficient in poly.items():
            term = constant(coefficient)
            for var,n in zip(inner,exponent,strict=True):
                for _ in range(n):
                    term = mul(term,var)
            result = add(result,term)
        return result
    return tuple(substitute(q) for q in outer)


def elementary(op,k):
    x,y,z = X
    if op=='T':
        return y,z,add(x,mul(y,z),constant(k))
    s.need(op=='U','letter')
    return add(z,mul(constant(-1),mul(x,y)),constant(-k)),x,y


def inverse(case):
    word,a,b = case
    opposite = {'T':'U','U':'T'}
    return compose(elementary(opposite[word[0]],a),elementary(opposite[word[1]],b))


def formula(case):
    # Independent coefficient lists in ascending variable order (x,y,z).
    w,a,b = case
    x,y,z = X
    if w=='TT':
        return z,add(x,{(0,1,1):1},constant(a)),add(y,{(1,0,1):1,(0,1,2):1,(0,0,1):a},constant(b))
    if w=='TU':
        return add(x,constant(a-b)),y,z
    if w=='UT':
        return x,y,add(z,constant(b-a))
    s.need(w=='UU','word')
    return (add(y,{(1,0,1):-1,(2,1,0):1,(1,0,0):a},constant(-b)),
            add(z,{(1,1,0):-1},constant(-a)),x)


MAIN = '''Compiled ACIR for main:
func 0
private parameters: []
public parameters: [w0, w1, w2]
return values: [w3, w4, w5]
CALL func: 1, predicate: 1, inputs: [w0, w1, w2], outputs: [w6, w7, w8]
CALL func: 2, predicate: 1, inputs: [w6, w7, w8], outputs: [w9, w10, w11]
ASSERT w3 = w9
ASSERT w4 = w10
ASSERT w5 = w11'''
HEAD = '''func {}
private parameters: [w0, w1, w2]
public parameters: []
return values: [w3, w4, w5]
'''


def parse(text,index):
    header = HEAD.format(index)
    s.need(text.startswith(header),'function layout')
    rows = text[len(header):]
    t = re.fullmatch(r'ASSERT w3 = w1\nASSERT w4 = w2\nASSERT w5 = w1\*w2 \+ w0 \+ (3|11)',rows)
    u = re.fullmatch(r'ASSERT w3 = -w0\*w1 \+ w2 - (3|11)\nASSERT w4 = w0\nASSERT w5 = w1',rows)
    if t:
        return 'T',int(t[1])
    if u:
        return 'U',int(u[1])
    raise ValueError('unrecognized local equations')


def pair(text):
    s.need(text.endswith('\n\n\n'),'print suffix')
    parts = text[:-3].split('\n\n')
    s.need(len(parts)==3 and parts[0]==MAIN,'main layout')
    return parse(parts[1],1),parse(parts[2],2)


def from_print(text):
    first,second = pair(text)
    return compose(elementary(*second),elementary(*first))


def record(case):
    return json.loads((s.D/'data'/(s.name(*case)+'.json')).read_bytes())


def evaluate(f,pt):
    return tuple(sum(c*prod(pow(x,n,s.P) for x,n in zip(pt,e,strict=True))
                     for e,c in poly.items())%s.P for poly in f)


def encode(f):
    return [[[i,j,k,c if c<=s.P//2 else c-s.P] for (i,j,k),c in sorted(poly.items())]
            for poly in f]


def audit():
    s.need(s.sha(s.dump(s.plan()))==collect.PIN==s.sha((s.D/'design.json').read_bytes()),'design')
    classes = defaultdict(list)
    degrees = Counter()
    rows = []
    total = 0
    for case in s.cases():
        row = record(case)
        wire = collect.check(row,case)
        text = row['build']['out']
        first,second = pair(text)
        w,a,b = case
        s.need((first,second)==((w[0],a),(w[1],b)),'mapping')
        f = from_print(text)
        g = inverse(case)
        degree = max(sum(e) for poly in f for e in poly)
        s.need(degree<=3 and f==formula(case),'coefficients')
        s.need(compose(f,g)==X and compose(g,f)==X,'inverse identities')
        for run in row['vm']:
            s.need(evaluate(f,run['point'])==collect.decode(run['process']['out']),'numerical cross-check')
            total += 1
        degrees[degree] += 1
        classes[s.dump(encode(f))].append(row['id'])
        rows.append(dict(id=row['id'],wire=wire,degree=degree,forward=encode(f),inverse=encode(g)))
    s.need(len({r['wire'] for r in rows})==len(rows),'distinct artifacts')
    return dict(count=len(classes),degrees=dict(degrees),coordinates=sum(len(r['forward']) for r in rows),
                same=sorted(sorted(v) for v in classes.values() if len(v)>1),vm=total,records=rows)


if __name__=='__main__':
    report=audit()
    if sys.argv[1:]==['freeze']:
        (s.D/'identities.json').open('xb').write(s.dump(report))
    s.need((s.D/'identities.json').read_bytes()==s.dump(report),'identity replay')
    del report['records']
    print(report)
