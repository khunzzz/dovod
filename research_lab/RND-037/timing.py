"""Paired wall-clock schedule and exact descriptive statistics, no solver."""
from fractions import Fraction as F
from statistics import median


def design():
    base=['1AB','2BA','1BA','2AB']
    for phase,blocks in [('warmup',2),('measure',20)]:
        for block in range(blocks):
            for slot in range(4):yield phase,block,slot,base[(block+slot)%4]


def stats(pairs):
    if len(pairs)!=40 or any(type(t)is not int or t<=0 for pair in pairs for t in pair):
        raise ValueError('incomplete or invalid time')
    ratios=[F(a,b) for a,b in pairs]
    m=median(ratios);wins=sum(a>b for a,b in pairs)
    return dict(n=len(pairs),a_ns=str(median([F(a)for a,b in pairs])),b_ns=str(median([F(b)for a,b in pairs])),
            ratio=str(m),savings=str(median([1-F(b,a) for a,b in pairs])),wins=wins,
            ties=sum(a==b for a,b in pairs),passes=wins>=30 and m>=F(11,10))


def summarize(rows):
    grouped={1:[],2:[]}
    for (phase,block,slot,label),row in zip(design(),rows,strict=True):
        if (phase,block,slot,label)!=(row['phase'],row['block'],row['slot'],row['label']):raise ValueError('order')
        j=int(label[0]);a=row['A'];b=row['B']
        if not all(type(t)is int and t>0 for t in (a,b)):raise ValueError('time')
        if phase=='measure':grouped[j].append((block,label[1:],a,b))
    answer={}
    for j,values in grouped.items():
        q=stats([(a,b) for _,_,a,b in values]);splits={}
        for key in ('AB','BA','early','late'):
            ratios=[F(a,b)for block,order,a,b in values if key in (order,'early' if block<10 else 'late')]
            if len(ratios)!=20:raise ValueError('balance')
            splits[key]=str(median(ratios))
        q['by_group']=splits;q['stable']=q.pop('passes') and all(F(x)>1 for x in splits.values())
        answer[str(j)]=q
    return answer
