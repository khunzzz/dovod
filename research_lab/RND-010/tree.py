"""Direct maximization over adaptive three-query decision trees, small fields."""
import itertools,json,sys
from pathlib import Path
from collections import Counter,defaultdict
D=Path(__file__).resolve().parent

def enumerate_choices(p):
    V=range(p);words=set()
    for a,b,c in itertools.product(V,repeat=3):
        for e in [1,2]:
            words.add(tuple((a+b*x**e+c*x**(2*e))%p for x in V))
    if len(words)!=2*p**3-p**2:raise ValueError('not enough distinct words')
    def partition(rs,j):
        buckets=defaultdict(list)
        for r in rs:buckets[r[j]].append(r)
        if min(map(len,buckets.values()))<2:raise ValueError('early singleton')
        return buckets.values()
    def best3(rs,i,j):
        return max(sum(v==1 for v in Counter(r[k] for r in rs).values()) for k in V if k not in (i,j))
    def best2(rs,i):
        return max(sum(best3(chunk,i,j) for chunk in partition(rs,j)) for j in V if i!=j)
    maxima=[sum(best2(chunk,i) for chunk in partition(words,i)) for i in V]
    # Upper bound on worst case witnessed by one fixed set. Lower follows from non-singletons.
    if max(maxima)>=len(words) or len({(w[0],w[1],w[2],w[-1]) for w in words})!=len(words):raise ValueError('depth bound')
    return dict(union=len(words),early_by_first=maxima,early_max=max(maxima),early_min_by_first=min(maxima),max_cost_optimal=4)
if __name__=='__main__':
    d={p:enumerate_choices(p) for p in [5,7,11,13,17]};print([(p,r['early_max'],r['early_min_by_first']) for p,r in d.items()]);b=(json.dumps(d,indent=2)+'\n').encode();f=D/'results/tree.json'
    if sys.argv[1:]==['--freeze']:f.open('xb').write(b)
    if any(v['early_max']!=p**2*(p-1) for p,v in d.items()) or f.read_bytes()!=b:raise ValueError('mismatch')
