"""Scope lemma of R1; independent reproduction on all bit relations."""
from itertools import product
import json
if not __debug__:raise ValueError('Run without -O')

def subsets(S):
    L=list(S)
    return [set(t for j,t in enumerate(L) if m>>j&1) for m in range(1<<len(L))]

def run():
    F=range(2); outputs=subsets(product(F,repeat=2));profiles=extra=lost=0
    def summary(rows):
        return {x for x,a,b in rows}, [all(len({(a,b) in blue for i,a,b in rows if i==x})<=1 for x in F) for blue in outputs]
    for L in subsets(product(F,repeat=3)):
        eq=all({a for y,h,a in L if y==x and h==0}=={a for y,h,a in L if y==x and h==1} for x in F)
        passed={}
        for R in outputs:
            triples={(x,a,b) for x,h,a in L for k,b in R if h==k}
            merged={(x,a,b) for x,h,a in L for k,b in R}
            passed[frozenset(R)]=summary(triples)==summary(merged)
        ok=all(passed.values());assert ok==all(v for k,v in passed.items() if len(k)==1)
        if eq:assert ok
        profiles+=eq;extra+=ok and not eq;lost+=not ok
    return dict(profiles_equal=profiles,strictly_more_preserved=extra,lost=lost,pairs=(profiles+extra+lost)*len(outputs))
if __name__=='__main__':print(json.dumps(run(),indent=2))
