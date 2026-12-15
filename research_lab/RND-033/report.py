"""Recompute the declared tables using only the existing studies."""
import csv
import io
from pathlib import Path
import sys

D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
import join
import pool
import split


def table(rows):
    buf=io.StringIO()
    w=csv.DictWriter(buf,fieldnames=list(rows[0]),lineterminator='\n')
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue().encode()


def make():
    a=join.Archive()
    rows=join.collect(a)
    programs=[]
    targets=[]
    for row in rows:
        root=[]
        states=[]
        for i,w,role,status in row['profile']:
            targets.append(dict(id=row['id'],series=row['series'],wire=row['wire'],function=i,witness=w,
                                role=role,status=status,bound=int(row['series']==28)))
            states.append(status)
            if i==0 and role=='output':root.append(status)
        programs.append(dict(id=row['id'],local=row['local'],series=row['series'],origin=row['origin'],
                             source=row['source'],wire=row['wire'],mode=row['mode'],binary=row['binary'],
                             warned=int(row['warned']),other_warnings=row['other'],main_total=len(root),
                             main_verified=root.count('verified'),all_total=len(states),all_verified=states.count('verified')))
    return {'inputs.json':join.encode(a.inputs),'programs.csv':table(programs),'targets.csv':table(targets),
            'summary.json':join.encode(pool.summary(rows)),'sensitivity.json':join.encode(split.check(rows))}


if __name__=='__main__':
    for key,data in make().items():
        if sys.argv[1:]==['freeze']:(D/key).open('xb').write(data)
        join.need((D/key).read_bytes()==data,key)
        print(key,len(data),join.sha(data))
