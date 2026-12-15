"""Independent combinatorial check specific to the archived outcome categories."""
from math import comb
from itertools import product
from journal import need


def derive(pairs):
    old={r['standard'] for r in pairs if r['standard']}
    failed=[r for r in pairs if not r['standard']]
    eligible=[r for r in failed if r['hint']]
    other=len(failed)-len(eligible)
    need(all(not r['enums'] or r['hint'] for r in failed),'success without hint')
    novel=[r for r in eligible if r['enums'] and r['enums'] not in old]
    need(len({r['enums'] for r in novel})==len(novel),'new duplicate needs different formula')
    x=sum(r['has_args'] for r in novel);y=len(novel)-x
    z=sum(r['enums'] in old for r in eligible)
    u=len(eligible)-x-y-z
    result=[]
    for name,w in [('uniform',u+other),('hints_first',u)]:
        for i,j,b,c in product(*(range(n+1) for n in (x,y,z,w))):
            weight=comb(x,i)*comb(y,j)*comb(z,b)*comb(w,c)
            result.append((name,i+j+b+c,i+j+b,i+j,i,weight))
    for k in range(1,other+1):
        result.append(('hints_first',len(eligible)+k,x+y+z,x+y,x,comb(other,k)))
    return sorted(result)
