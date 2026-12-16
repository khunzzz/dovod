"""Full-grid comparison on the closed shear family only."""
from itertools import product
from math import comb
from linear import basis

PRIMES=(2,3,5,7,11,13)


def power(p,k,j):
    return {(j-i,1+(i*k-1)%(p-1) if i else 0):((-1)**i*comb(j,i))%p for i in range(j+1)}


def graph_kernel(p,k,terms):
    # Eliminate columns from low to high degree. Each dependence remains
    # valid at all later budgets. Never use a polynomial expansion here.
    pts=[(x,(x+pow(t,k,p))%p,t) for x in range(p) for t in range(1,p)]
    pivots={}; relations=[]
    for j,(a,b) in enumerate(terms):
        col=[(pow(u,a,p)*pow(t,b,p)-(0 if b else pow(x,a,p)))%p for x,u,t in pts]
        tag=[0]*len(terms);tag[j]=1
        for i,(v,h) in pivots.items():
            c=col[i]
            if not c: continue
            col=[(x-c*y)%p for x,y in zip(col,v)]
            tag=[(x-c*y)%p for x,y in zip(tag,h)]
        left=next((i for i,x in enumerate(col) if x),None)
        if left is None:
            relations.append((a+b,tag))
        else:
            s=pow(col[left],-1,p)
            pivots[left]=([s*x%p for x in col],[s*x%p for x in tag])
    return relations


def spectrum(p,k):
    terms=sorted(product(range(p),repeat=2),key=sum)
    table=graph_kernel(p,k,terms)
    polys=[power(p,k,j) for j in range(p)]
    degrees=[max(map(sum,q)) for q in polys]
    if not all(x<y for x,y in zip(degrees,degrees[1:])): raise ValueError('nonmonotone')
    dimensions=[]
    for d in range(2*p-1):
        alg=[[q.get(t,0) for t in terms] for j,q in enumerate(polys) if degrees[j]<=d]
        tab=[v for e,v in table if e<=d]
        # rank via dimension of the orthogonal complement
        ranks=[len(terms)-len(basis(R,len(terms),p)) for R in [tab,alg,tab+alg]]
        if ranks!=[len(tab)]*3 or len(tab)!=len(alg): raise ValueError((p,k,d,ranks))
        dimensions.append(len(tab))
    return dict(p=p,k=k,degrees=degrees,dimensions=dimensions,
                drops=[j for j,v in enumerate(degrees) if v<k*j])


def run():
    rows=[spectrum(p,k) for p in PRIMES for k in range(1,p)]
    return dict(rows=rows,profiles=len(rows),budgets=sum(len(r['dimensions']) for r in rows),
                terms=sum(len(r['degrees']) for r in rows),drops=sum(len(r['drops']) for r in rows),
                held_out_budgets=sum(len(r['dimensions']) for r in rows if r['p']>=11))
