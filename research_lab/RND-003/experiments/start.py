"""Pure finite relation reference. Python 3, no application inputs."""
import json,itertools

def oracle(rows):
    values={}
    for x,z,y in rows:
        values.setdefault(x,set()).add(y)
    return {"U":all(len(v)<=1 for v in values.values()),"domain":sorted(values),"sat":bool(values)}

def check(p):
    data=[]
    for kind in ('square','partial','empty','identity'):
        rows=[]
        for x,z in itertools.product(range(p),repeat=2):
            if kind=='empty' or (z*z-(x if kind=='partial' else x*x))%p:continue
            y=z if kind=='identity' else ((z+1)**2-2*z)%p
            rows.append((x,z,y))
        a=oracle(rows);a.update(kind=kind,p=p,solutions=len(rows),ambiguous_inputs=sum(len({z for t,z,y in rows if t==x})>1 for x in range(p)))
        if a['U']!=(kind!='identity'):raise ValueError(a)
        if kind!='identity' and not all(y==((x if kind=='partial' else x*x)+1)%p for x,z,y in rows):raise ValueError(rows)
        data.append(a)
    return data

if __name__=='__main__':print(json.dumps([r for p in (3,5,7) for r in check(p)],indent=2))
