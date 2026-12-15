"""Independent subset-count and profile-multiplicity calculations for the archived proof list."""
import json,sys,math,itertools
from collections import Counter
from fractions import Fraction
from pathlib import Path
D=Path(__file__).resolve().parent
def headers():return json.loads((D/'timing/receipts.json').read_bytes())
def total(rows):return tuple(map(sum,zip(*rows,strict=True)))
def count(rows):
    sums=total(rows)
    if any(z%2 for z in sums):return 0
    goal=tuple(z//2 for z in sums);d=Counter({(0,)*len(goal):1})
    for row in rows:
        nxt=d.copy()
        for v,n in d.items():
            w=tuple(x+y for x,y in zip(v,row,strict=True))
            if all(a<=b for a,b in zip(w,goal,strict=True)):nxt[w]+=n
        d=nxt
    return d[goal]
def weighted(rows):
    kinds=Counter(rows);groups=list(kinds);sizes=[kinds[k]for k in groups];answer=0
    for pick in itertools.product(*(range(n+1)for n in sizes)):
        if sum(pick)*2!=len(rows):continue
        if all(sum((2*k-n)*x for k,n,x in zip(pick,sizes,col,strict=True))==0 for col in zip(*groups,strict=True)):
            answer+=math.prod(math.comb(n,k)for n,k in zip(sizes,pick,strict=True))
    return answer
def solve(rows):
    if len(rows)!=len({r['id']for r in rows})or len(rows)!=len({r['sha']for r in rows}) or len(rows)!=36:raise ValueError('ID')
    features=[('row',2),('row',3),('row',5),('apply',3),('apply',5)];vs=[]
    for r in rows:
        cnt=Counter((t['step'],len(t['coefficients']))for t in r['checks'])
        if set(cnt)-set(features):raise ValueError('shape')
        vs.append((1,*(cnt[f]for f in features)))
    left=total(vs[::2]);right=total(vs[1::2]);a=count(vs);b=weighted(vs);groups=Counter(vs);c=math.prod(math.comb(n,n//2)for n in groups.values());universe=math.comb(len(vs),len(vs)//2)
    if a!=b or c!=a or a%2 or left!=right:raise ValueError('inconsistent balance')
    return dict(features=['id']+[s+str(n)for s,n in features],left=left,right=right,profiles=[dict(vector=k,n=v)for k,v in sorted(groups.items())],named=a,unnamed=a//2,total=universe,fraction=str(Fraction(a,universe)))
def data():return (json.dumps(solve(headers()),indent=2,sort_keys=True)+'\n').encode()
if __name__=='__main__':
    b=data();p=D/'balance.json'
    if sys.argv[1:]==['freeze']:p.open('xb').write(b)
    if b!=p.read_bytes():raise ValueError('balance.json')
    print(json.loads(b))
