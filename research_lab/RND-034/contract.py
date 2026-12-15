"""Cross-check the complete native packet from the frozen arithmetic graph."""
from collections import Counter
from itertools import combinations
import json
from pathlib import Path
import sys
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
import study as s
from forms import need


def encode(v):return (json.dumps(v,sort_keys=True,separators=(',',':'))+'\n').encode()


def reference(results=None):
    if results is None:results=s.compute()
    graph=s.graph()
    rules=graph['rules']
    costs=[]
    for i,r in enumerate(rules):
        children=[op['rule'] for op in r['steps'] if 'rule' in op]
        need(all(0<=child<i for child in children),'rule order')
        costs.append(sum(1+costs[child] for child in children))
    groups=[]
    for n,point in [(1,[0]),(2,[0,1])]:
        table=results['summary']['arity'][str(n)]
        need(table['exact'] and table['control_exact'],'bounds')
        rows=[];reps=[];roots={};seen=set();env={}
        for wire,f,w,k,j,arity,formal,shifted,label in results['records']:
            if arity!=n:continue
            need(formal==shifted==label,'class identity')
            need(roots.setdefault((wire,f),k)==k,'root')
            if k not in env:env[k]=s.numeric(rules,k,point)
            val=str(env[k][w]);need(label<=len(reps),'label order')
            if len(reps)==label:
                need(val not in seen,'point collision')
                reps.append(dict(first=len(rows),value=val));seen.add(val)
            need(val==reps[label]['value'],'representative image')
            rows.append({'wire':wire,'function':f,'witness':w,'rule':k,'step':j,'class':label})
        groups.append(dict(point=point,rows=rows,representatives=reps,squares=table['atoms'][0],
                    roots=len(env),unshared_roots=len(roots),calls=sum(costs[k]for k in env),
                    unshared_calls=sum(costs[k]for k in roots.values())))
    return dict(version=graph['version'],groups=groups)


def check(packet,want):
    need(encode(packet)==encode(want),'packet mismatch')


def totals(results):
    out=results['summary'].copy()
    c=Counter();programs=set();freq=Counter()
    for r in results['records']:
        programs.add(r[0]);freq[r[5],r[6]]+=1
    for x,y in combinations(results['records'],2):
        if x[5]!=y[5]:continue
        same=[x[j]==y[j]for j in (6,7,8)]
        need(len(set(same))==1,'pair mismatch')
        c['equal' if same[0] else 'different']+=1
    out.update(classes=len(freq),programs=len(programs),pairs=dict(c),frequency=dict(Counter(freq.values())))
    return out
