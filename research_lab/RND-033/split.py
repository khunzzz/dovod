"""Within/between decomposition; weights are exact rationals, not estimates."""
from collections import defaultdict
from fractions import Fraction as F
import pool


def decompose(by_group):
    overall=pool.weigh([row for rows in by_group.values() for row in rows])
    middle=F(0)
    between=F(0)
    within=F(0)
    for rows in by_group.values():
        v=pool.weigh(rows)
        w=F(v['targets'],overall['targets'])
        share=F(v['programs'],overall['programs'])
        middle+=w*F(v['macro'])
        between+=(w-share)*F(v['macro'])
        within+=w*F(v['gap'])
    if middle-between!=F(overall['macro']) or middle+within!=F(overall['micro']):
        raise ValueError('decomposition')
    return dict(**overall,middle=str(middle),within=str(within),between=str(between))


def check(records):
    variants={'full':records,'distinct':pool.distinct(records),
              'standard':[r for r in records if r['mode']=='standard']}
    for n in sorted(set(r['series']for r in records)):
        variants[f'omit{n}']=[r for r in records if r['series']!=n]
    result={}
    for name,part in variants.items():
        result[name]={}
        for target in ('main_output','all'):
            groups=defaultdict(list)
            for r in part:
                states=[s for i,_,role,s in r['profile'] if target=='all' or i==0 and role=='output']
                groups[r['series']].append((states.count('verified'),len(states)))
            result[name][target]=decompose(groups)
    return result
