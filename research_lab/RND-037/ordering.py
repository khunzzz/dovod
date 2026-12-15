"""Count adjacent root hits for disjoint directed paths; arbitrary root orders only."""
from math import comb,factorial,prod
from fractions import Fraction as F
import cost
from cost import need


def count(roots,arcs):
    n=len(roots);m=len(arcs);nodes=set(roots)
    need(n>=2 and n==len(nodes),'root set')
    after={};before=set();weight=0
    for u,v,c in arcs:
        need(u in nodes and v in nodes and u not in after and v not in before and c>0,'not positive paths')
        after[u]=v;before.add(v);weight+=c
    lengths=[]
    for first in sorted(nodes-before):
        u=first;size=1
        while u in after:size+=1;u=after[u]
        lengths.append(size)
    need(sum(lengths)==n,'cycle')
    # Mark j of the actual adjacencies, then invert the binomial transform.
    marked=[comb(m,j)*factorial(n-j)for j in range(m+1)]
    hist=[0]*(m+1)
    for j in range(m,-1,-1):
        hist[j]=marked[j]-sum(comb(k,j)*hist[k]for k in range(j+1,m+1))
    total=factorial(n)
    need(min(hist)>=0 and sum(hist)==total and hist[-1]==factorial(n-m),'histogram')
    need(sum(k*w for k,w in enumerate(hist))==m*factorial(n-1),'first moment')
    need(sum(k*(k-1)*w for k,w in enumerate(hist))==m*(m-1)*factorial(n-2),'second moment')
    return dict(roots=n,edges=m,lengths=sorted(lengths),maximum=weight,counts=hist,
                adjacent_expected=str(F(weight,n)),all_past_expected=str(F(weight,2)),
                optimal_adjacent=hist[-1],optimal_all_past=total//prod(factorial(k)for k in lengths))


def study():
    data=cost.data();rules=data['graph.json']['rules'];out=[]
    prices=[]
    for k,r in enumerate(rules):
        prices.append(1+sum(prices[op['rule']] for op in r['steps'] if 'rule' in op))
    for n,g in enumerate(data['packet.json']['groups'],1):
        roots=sorted({x['rule'] for x in g['rows']})
        arcs=[]
        for parent in roots:
            for op in rules[parent]['steps']:
                child=op.get('rule')
                if child in roots and op['args']==list(range(n)):
                    need(rules[child]['arity']==rules[parent]['arity']==n,'arity')
                    arcs.append((child,parent,prices[child]))
        q=count(roots,arcs)
        need(all(roots.index(u)+1==roots.index(v) for u,v,c in arcs),'missed adjacency')
        out.append(q)
    return dict(groups=out,maximum=sum(g['maximum'] for g in out),
        expected={k:str(sum(F(g[k]) for g in out))for k in ('adjacent_expected','all_past_expected')},
        optimum_counts={k:prod(g[k]for g in out)for k in ('optimal_adjacent','optimal_all_past')})
