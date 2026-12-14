"""Preregistered outcome gates. No measurement imports."""
from statistics import median
import random,math

def on_time(code,ns,seconds):
    return code=='ok' and type(ns) is int and 0<ns<=round(seconds*10**9)

def p95(v):return sorted(v)[math.ceil(len(v)*.95)-1]

def primary(rows,eligible):
    # series, block, direct-before-two, direct ns, two ns
    rows=sorted(rows)
    if eligible is not True or [(r[0],r[1]) for r in rows]!=[(i,j) for i in range(3) for j in range(6)]:return {'verdict':'incomplete'}
    if not all(on_time('ok',x,60) for r in rows for x in r[3:]):return {'verdict':'incomplete'}
    ratios=[a/b for i,j,f,a,b in rows];series=[ratios[i:i+6] for i in range(0,18,6)]
    order=[[a/b for i,j,f,a,b in rows if f==first] for first in (True,False)]
    if [len(v) for v in order]!=[9,9]:return {'verdict':'incomplete'}
    rng=random.Random(606013)
    boot=sorted(median([v for block in rng.choices(series,k=3) for v in rng.choices(block,k=6)]) for _ in range(10000))
    lo,hi=boot[249],boot[9749];s=list(map(median,series));o=list(map(median,order))
    verdict='gain' if min(s+o+[lo])>1 else 'slowdown' if max(s+o+[hi])<1 else 'undetermined'
    return dict(verdict=verdict,median=median(ratios),interval=[lo,hi],series=s,order=o,ratios=ratios,
                delta_ns=median(a-b for _,_,_,a,b in rows),wins=sum(a>b for _,_,_,a,b in rows),ties=sum(a==b for _,_,_,a,b in rows),
                leave_one_out=[median([a/b for i,_,_,a,b in rows if i!=k]) for k in range(3)])

def classification(packet,execution_complete,invalid_answers=False):
    if invalid_answers:return 'invalid'
    if not execution_complete or len(packet)!=216 or {r['index'] for r in packet}!=set(range(216)):return 'incomplete'
    for r in packet:
        if not r.get('complete') or not on_time('ok',r.get('wall_ns'),60):return 'incomplete'
        if len(r['jobs'])!=24 or {w['key'] for w in r['jobs']}!=set(range(24)):return 'incomplete'
        if not all(w['code']=='ok' for w in r['jobs']):return 'incomplete'
    return 'eligible'
