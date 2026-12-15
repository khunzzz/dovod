"""Second derivation using explicit roots of unity; no imports from the first derivation."""
import json,sys,itertools,collections
from pathlib import Path
D=Path(__file__).resolve().parent
P=21888242871839275222246405745257275088548364400416034343698204186575808495617

def require(x):
    if not x:raise ValueError('root enumeration or output mismatch')
def roots(n):
    require(n in (3,4,8,9,13,16) and (P-1)%n==0)
    for seed in range(2,64):
        w=pow(seed,(P-1)//n,P);a=[1]
        for _ in range(n):a.append(a[-1]*w%P)
        if a[-1]==1 and len(set(a))==n:return {0,*a}
    raise ValueError('no root of exact order')
def rebuild():
    r=json.loads((D/'points.json').read_bytes());index={x['id']:x for x in r};require(len(index)==len(r)==60)
    probs=set();public=collections.defaultdict(list);sizes={};pairs=set();ret=collections.Counter()
    for family,t,order in [('I',2,3),('I',5,9),('I',7,13),('II',2,4),('II',4,8),('II',8,16)]:
        pts=roots(order);tuples={(u,pow(u,t,P)) if family=='I' else (u*u%P,u) for u in pts};sizes[f'{family}_{t}']=len(tuples)
        for variant,j in itertools.product(['mono','sym'],[1,2,4,8,16]):
            key=f'a_{family}_{t}_{variant}_{j}';rows=index.pop(key)['items'];require({(x['x'],x['z']) for x in rows}==tuples and len(rows)==len(tuples))
            for row in rows:
                x,z=row['x'],row['z'];pairs.add((x,z));probs.add((key,x,z));y=pow(z,2*j,P) if variant=='mono' else (pow(z-1,2*j,P)+pow(z+1,2*j,P))%P
                for stage in ['A','B','C','ref','H','T','separate' if key=='a_I_7_mono_16' else 'R']:
                    require(row[stage]==y);ret[stage]+=1
                public[key,x].append((z,y))
    require(not index and all(len({y for z,y in a})==1 for a in public.values()))
    for a in public.values():
        require(len(a)==1 or (len(a)==2 and (a[0][0]+a[1][0])%P==0 and a[0][0]!=0))
    return dict(distinct_full=len(probs),distinct_public=len(public),two_preimages=sum(len(a)==2 for a in public.values()),one_preimage=sum(len(a)==1 for a in public.values()),numeric_pairs_ignoring_program=len(pairs),sizes=sizes,checked=ret)
if __name__=='__main__':
    d=rebuild();b=(json.dumps(d,sort_keys=True,indent=2)+'\n').encode();f=D/'confirm.json'
    if sys.argv[1:]==['--freeze']:f.open('xb').write(b)
    require(f.read_bytes()==b);print(d)
