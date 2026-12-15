"""Exact counts of pairs that separate each nonconstant coordinate from its own baseline."""
from collections import Counter
import json
from pathlib import Path
import sys

D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
import evidence as e
from design import P,need,dump


def census(polys,p):
    """Precondition: p is an odd prime. Each coefficient triple is [c,b,a]."""
    need(p>2 and p%2==1,'odd field')
    groups=Counter((-b*pow(a,-1,p))%p for _,b,a in polys if a%p)
    per=(p-1)//2
    return dict(groups={str(k):v for k,v in sorted(groups.items())},distinct=len(groups),
                total=p*per,good=(p-len(groups))*per,misses=sum(groups.values())*per,
                peak=max(groups.values(),default=0))


def audit():
    packet=json.loads((D/'proof.json').read_bytes())
    e.verify(packet)
    polys=[r['coefficients'] for t in packet['records'] if t['arity'] for r in t['coordinates']]
    result=census(polys,P)
    counts=e.stats()['two_point_counts']
    for key,count in counts.items():
        x,z=map(int,key.split(':'))
        need(result['groups'].get(str((x+z)%P),0)==count,'VM vs coefficient groups')
    hist=Counter(counts.values())
    return dict(**result,sample_good=hist[0],sample_peak=max(hist),sample_histogram={str(k):v for k,v in hist.items()})


if __name__=='__main__':
    result=dump(audit())
    if sys.argv[1:]==['freeze']:
        (D/'pairs.json').open('xb').write(result)
    need((D/'pairs.json').read_bytes()==result,'pairs.json')
    print(result.decode())
