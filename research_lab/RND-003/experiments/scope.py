"""Counterexample for global vs fiberwise preservation. Exact bit sets only."""
from itertools import product
import json

def evaluate():
    bit=(0,1)
    # z is constant. A_{0,h}={h}, A_{1,h}=F_2. Merged key is constant.
    def left(x,h):return [h] if x==0 else bit
    pairs=list(product(bit,repeat=2));total=0;local=0;support=0
    for mask in range(16):
        right=[t for i,t in enumerate(pairs) if mask>>i&1]
        exact=[{(a,b) for h,b in right for a in left(x,h)} for x in bit]
        merged=[{(a,b) for h,b in right for k in bit for a in left(x,k)} for x in bit]
        if [bool(S) for S in exact]!=[bool(S) for S in merged]:raise ValueError('domain')
        support+=exact!=merged
        for code in range(16):
            def U(S):return len({code>>(2*a+b)&1 for a,b in S})<=1
            v,w=tuple(map(U,exact)),tuple(map(U,merged))
            if all(v)!=all(w):raise ValueError('global')
            local+=v!=w;total+=1
    return dict(right_relations=16,domain_disagreements=0,support_disagreements=support,boolean_queries=total,local_disagreements=local,global_disagreements=0)
if __name__=='__main__':print(json.dumps(evaluate(),indent=2))
