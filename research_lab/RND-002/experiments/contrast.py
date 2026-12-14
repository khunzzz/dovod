"""Independent set-cover oracle for the smallest Boolean cases; no Gaussian elimination.
Also exercises the contrast of arbitrary features versus monomials explicitly.
"""
if not __debug__:
    raise RuntimeError('Verification requires assert; run without -O')
import itertools as it, json, math

def unordered(n):
    # d >= 2, k=n-3: three vertices can survive. Every edge may be tested against any coloring of any triple.
    # Include deletions of fewer vertices and all binary colorings (not just polynomials): an upper check and a lower one.
    A=list(range(n));E=list(it.combinations(A,2));ans=[]
    for all_sizes in [False,True]:
        masks=set()
        for j in range(3,n+1 if all_sizes else 4):
            for P in it.combinations(A,j):
                for colors in it.product([0,1],repeat=j):
                    f=dict(zip(P,colors));masks.add(sum(1<<i for i,(x,y) in enumerate(E) if x in f and y in f and f[x]!=f[y]))
        # Each edge brings in a set of queries; union is the truth signature. DP over all subsets gives the exact minimum subcover for each graph.
        edge=[sum(1<<i for i,col in enumerate(sorted(masks)) if col>>j&1) for j in range(len(E))]
        sig=[0];opt=[0]
        for g in range(1,1<<len(E)):
            low=g&-g;sig.append(sig[g^low]|edge[low.bit_length()-1]);best=g.bit_count();e=g
            while e:
                low=e&-e;e-=low
                if sig[g^low]==sig[g]:best=min(best,opt[g^low])
            opt.append(best)
        ans.append(max(opt))
    target=math.comb(n,2)-math.ceil((n-1)/2)
    assert ans==[target]*2
    return dict(n=n,graphs=len(opt),triples=ans[0],full=ans[1],formula=target)

def features(r,k):
    p=11; assert r*(k+2)<=p
    blocks=[list(range(i*(k+2),(i+1)*(k+2))) for i in range(r)]
    E=[e for B in blocks for e in it.combinations(B,2)]; hits=0
    for e in E:
        B=next(B for B in blocks if e[0] in B);S=set(B)-set(e)
        def val(z):return z%p if z in B else 0
        assert len(S)==k and [f for f in E if not set(f)&S and val(f[0])!=val(f[1])]==[e];hits+=1
    assert hits==r*math.comb(k+2,2)
    return r,k,hits

def reencode(S):
    return sum(all((a*(x*x-y*y)+b*(x-y))%5==0 for x,y in S) for a,b in it.product(range(5),repeat=2))

if __name__=='__main__':
    c=[reencode(S) for S in [[(1,4),(2,3)],[(0,4),(2,3)]]];assert c==[5,1]
    print(json.dumps(dict(no_order=[unordered(n) for n in range(3,7)],coefficients_excluding_constant=c,dictionaries=[features(r,k) for r in range(1,6) for k in range(10) if r*(k+2)<=11]),indent=1))
