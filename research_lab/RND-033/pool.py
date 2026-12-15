"""Descriptive weights on archived reports only. No solver, compiler or project access."""
from fractions import Fraction as F
from collections import Counter


def weigh(rows):
    if not rows or any(type(k) is not int or type(n) is not int or not (0<=k<=n and n>0) for k,n in rows):
        raise ValueError('empty or invalid denominator')
    size=len(rows)
    total=sum(n for _,n in rows)
    verified=sum(k for k,_ in rows)
    micro=F(verified,total)
    macro=sum(F(k,n) for k,n in rows)/size
    avg=F(total,size)
    cov=sum((n-avg)*(F(k,n)-macro) for k,n in rows)/size
    if micro-macro!=cov/avg:
        raise ValueError('covariance identity')
    return dict(programs=size,verified=verified,targets=total,micro=str(micro),macro=str(macro),
                covariance=str(cov),gap=str(micro-macro),complete=sum(k==n for k,n in rows))


def distinct(rows):
    seen={}
    if len(set(r['id'] for r in rows))!=len(rows):raise ValueError('duplicate program')
    for r in sorted(rows,key=lambda item:item['id']):
        old=seen.setdefault(r['wire'],r)
        if any(r[k]!=old[k] for k in ('profile','warned')):
            raise ValueError('conflicting duplicates')
    return list(seen.values())


def metrics(rows):
    if not rows:raise ValueError('empty series')
    groups={}
    for label in ('main_output','main_intermediate','helper_output','helper_intermediate','all'):
        counts=[]
        for r in rows:
            status=[s for f,_,role,s in r['profile'] if label=='all' or ('main_' if f==0 else 'helper_')+role==label]
            if status:counts.append((status.count('verified'),len(status)))
        groups[label]=weigh(counts) if counts else None
    return dict(programs=len(rows),wires=len(set(r['wire'] for r in rows)),warned=sum(r['warned'] for r in rows),
                modes=dict(Counter(r['mode']for r in rows)),groups=groups)


def summary(rows):
    groups={'all':rows}
    for id_ in sorted({r['series'] for r in rows}):
        groups[str(id_)]=[r for r in rows if r['series']==id_]
    for attr in ('mode','origin','warned'):
        for item in sorted({r[attr] for r in rows}):
            groups[f'{attr}:{item}']=[r for r in rows if r[attr]==item]
    return {k:{'sources':metrics(v),'distinct':metrics(distinct(v))}for k,v in groups.items()}
