"""Finite-sample ceilings for summaries; not fitted predictors."""
from collections import Counter,defaultdict


def cell(masks):
    if not masks or not masks[0] or any(len(s)!=len(masks[0]) or set(s)-{'0','1'} for s in masks):
        raise ValueError('missing or inconsistent mask')
    freq=Counter(masks)
    counts=[col.count('1') for col in zip(*masks,strict=True)]
    return dict(masks=max(freq.values()),slots=sum(max(x,len(masks)-x) for x in counts),
                extra_bits=(len(freq)-1).bit_length(),frequencies=dict(sorted(freq.items())),
                majority=''.join('1' if 2*x>len(masks) else '0' for x in counts))


def weight(rows,k):
    if not rows or any(r.count('1')!=k for r in rows):raise ValueError('weight')
    cols=list(zip(*rows,strict=True))
    picked=set(sorted(range(len(cols)),key=lambda j:-cols[j].count('1'))[:k])
    chosen=''.join('1' if j in picked else '0' for j in range(len(cols)))
    value=sum(col.count(bit) for col,bit in zip(cols,chosen,strict=True))
    return dict(chosen=chosen,matches=value)


def ceilings(rows):
    out={};detail=[]
    for name,features in [('flag',['warned']),('count',['constant_wires']),
            ('both',['warned','constant_wires']),('plus_status',['warned','constant_wires','verified'])]:
        for inputs in (False,True):
            fields=['width']+features+(['inputs'] if inputs else [])
            label=name+('_inputs' if inputs else '')
            groups=defaultdict(list)
            for r in rows:groups[tuple(r[k]for k in fields)].append(r['mask'])
            data: list[dict]=[dict(features=dict(zip(fields,key,strict=True)),**cell(masks))for key,masks in sorted(groups.items())]
            if 'constant_wires' in fields:
                for (key,masks),item in zip(sorted(groups.items()),data,strict=True):
                    item['fixed_weight']=weight(masks,key[fields.index('constant_wires')])
            detail.extend(dict(view=label,**t)for t in data)
            out[label]=dict(masks=sum(t['masks']for t in data),slots=sum(t['slots']for t in data),
                    max_bits=max(t['extra_bits']for t in data),ambiguous=sum(t['extra_bits']>0 for t in data))
            if 'constant_wires' in fields:
                out[label]['fixed_slots']=sum(t['fixed_weight']['matches'] for t in data)
    return out,detail


def distinct(rows):
    out={}
    for r in rows:
        t=out.setdefault(r['wire'],r)
        if any(t[key]!=r[key]for key in ('mask','width','inputs','verified','warned','constant_wires')):
            raise ValueError('conflicting duplicates')
    return list(out.values())


def describe(rows):
    kinds=Counter();positions=Counter();flags=Counter()
    for r in rows:
        m=r['mask'];k='all' if '0' not in m else 'mixed' if '1' in m else 'none'
        kinds[k]+=1;flags[k+str(r['warned'])]+=1
        for v,b in zip(r['verified'],m,strict=True):
            positions[('constant' if b=='1' else 'varying')+('_verified' if v=='1' else '_unknown')]+=1
    info,cells=ceilings(rows)
    summary=dict(programs=len(rows),coordinates=sum(map(len,(r['mask']for r in rows))),kinds=dict(kinds),
                 by_flag=dict(flags),positions=dict(positions),with_inputs=sum(r['inputs']>0 for r in rows),
                 all_with_inputs=sum(r['inputs']>0 and '0' not in r['mask']for r in rows),
                 count_matches=sum(r['constant_wires']==r['mask'].count('1')for r in rows),
                 flag_matches=sum(r['warned']==int('1' in r['mask'])for r in rows),ceilings=info)
    return summary,cells
