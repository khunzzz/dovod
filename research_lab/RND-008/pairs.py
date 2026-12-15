"""Paired accounting of previously observed counts. Never executes any input."""
from collections import Counter
from pathlib import Path
import csv,io,itertools,sys
D=Path(__file__).resolve().parent

def contrast(rows,left,right):
    if left==right or not rows:raise ValueError('invalid comparison')
    units={};cost={}
    for r in rows:
        v=r['variant'];k=r['id'];h=r['raw_sha'];n=int(r['new'])
        if not k or not h or n<1 or cost.setdefault(h,n)!=n:raise ValueError('inconsistent unit')
        u=units.setdefault(k,{})
        if v in u:raise ValueError('duplicate observation')
        u[v]=h
    if not all(left in u and right in u for u in units.values()):raise ValueError('unpaired')
    raw=[(u[left],u[right]) for u in units.values()];edges=set(raw)
    def sumdiff(pairs):return sum(cost[b]-cost[a] for a,b in pairs)
    deg_a=Counter(a for a,b in edges);deg_c=Counter(b for a,b in edges)
    def excess(deg):return sum((m-1)*cost[h] for h,m in deg.items())
    def hits(deg):return sum(cost[h] for h in deg)
    matched=sumdiff(edges);unique=hits(deg_c)-hits(deg_a);extra_left=excess(deg_a);extra_right=excess(deg_c)
    if matched!=unique+extra_right-extra_left:raise ValueError('cost balance')
    return dict(left=left,right=right,ids=len(raw),pairs=len(edges),left_distinct=len(deg_a),right_distinct=len(deg_c),per_id_delta=sumdiff(raw),matched_delta=matched,unique_delta=unique,extra_left=extra_left,extra_right=extra_right,reversal=int(matched*unique<0))

def build():
    rows=list(csv.DictReader((D/'counts.csv').read_text().splitlines()));out=[]
    for name in ['all','development','holdout','I','II','mono','sym']:
        group=[r for r in rows if name in ('all','holdout' if r['holdout']=='1' else 'development',*r['id'].split('_'))]
        for x,y in itertools.combinations('ABC',2):out.append(dict(group=name,**contrast(group,x,y)))
    stream=io.StringIO();w=csv.DictWriter(stream,fieldnames=list(out[0]),lineterminator='\n');w.writeheader();w.writerows(out)
    return stream.getvalue().encode(),out
if __name__=='__main__':
    buf,rows=build();f=D/'contrasts.csv'
    if sys.argv[1:]==['--freeze']:f.open('xb').write(buf)
    if f.read_bytes()!=buf:raise ValueError('changed contrasts')
    print(len(rows),'contrasts; opposite signs:',[(r['group'],r['left']+r['right'],r['matched_delta'],r['unique_delta']) for r in rows if r['reversal']])
