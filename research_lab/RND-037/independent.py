"""Independent paired recount; no imports from the producer."""
from fractions import Fraction as F


def mid(values):
    a=sorted(values);n=len(a)
    if not n:raise ValueError('empty stratum')
    return (F(a[(n-1)//2])+F(a[n//2]))/2


def recount(rows):
    if len(rows)!=88:raise ValueError('pair count')
    table={}
    for pos,r in enumerate(rows):
        phase='warmup' if pos<8 else 'measure'
        block,slot=divmod(pos if pos<8 else pos-8,4)
        j=(slot+block)%4
        jobs=1+j%2;order='AB' if j in (0,3) else 'BA'
        if (r['phase'],r['block'],r['slot'],r['label'])!=(phase,block,slot,str(jobs)+order):
            raise ValueError('schedule')
        if any(type(r[a]) is not int or r[a]<=0 for a in 'AB'):raise ValueError('duration')
        if phase=='measure':table[jobs,block,order]=(r['A'],r['B'])
    if len(table)!=80:raise ValueError('duplicates')
    result={}
    for j in (1,2):
        series=[table[j,b,o]for b in range(20) for o in ('AB','BA')]
        ratios=[F(a,b)for a,b in series]
        m=mid(ratios);win=sum(q>1 for q in ratios)
        parts={k:mid(z) for k,z in [('AB',ratios[::2]),('BA',ratios[1::2]),('early',ratios[:20]),('late',ratios[20:])]}
        result[str(j)]=dict(n=len(series),a_ns=str(mid(x[0]for x in series)),b_ns=str(mid(x[1]for x in series)),
            ratio=str(m),savings=str(mid(F(a-b,a)for a,b in series)),wins=win,ties=ratios.count(F(1)),
            by_group={k:str(v) for k,v in parts.items()},stable=10*m>=11 and win>=30 and min(parts.values())>1)
    return result


def from_log(records,cpus,hashes):
    import hashlib
    if len(records)!=176:raise ValueError('physical rows')
    pairs=[]
    for i in range(0,176,2):
        left,right=records[i:i+2];order=left['arm']+right['arm']
        if order not in ('AB','BA'):raise ValueError('duplicate arm')
        pair={k:left[k]for k in ('phase','block','slot','label')}
        if pair['label'][1:]!=order:raise ValueError('order code')
        for off,x in enumerate([left,right]):
            if any(x[k]!=v for k,v in pair.items() if k not in ('A','B')):raise ValueError('pair key')
            j=int(pair['label'][0]);arm=x['arm']
            command=['proof-dag','--classes']+(['--reuse'] if arm=='B'else [])+['--jobs',str(j)]
            if (x['index'],x['cpus'],x['args'],x['code'],x['stdout'],x['stderr'])!=(i+off,cpus[:j],command,0,hashes[arm],hashlib.sha256(b'').hexdigest()):
                raise ValueError('physical metadata')
            pair[arm]=x['ns']
        pairs.append(pair)
    return recount(pairs)
