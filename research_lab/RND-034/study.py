"""Finite identifications of local scalar functions on the sealed positive graph only."""
import csv
import hashlib
import io
import json
from pathlib import Path
import sys
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
from forms import Algebra,execute,P,partition,minimum,need

PIN='a0bd41d836ae0e91c1e78a094fa6c398c40f6041c1ec4ffcf27f33eb787c601a'
POINTS={1:[(i,)for i in (0,1,2,3,17,-1,257)],2:[(0,0),(0,1),(1,0),(1,1),(2,3),(17,31),(257,-1)]}


def data(key):
    raw=(D/'inputs.json').read_bytes()
    need(hashlib.sha256(raw).hexdigest()==PIN,'input manifest')
    blob=(D/'PLAN.md' if key=='plan' else D.parent/key).read_bytes()
    need(hashlib.sha256(blob).hexdigest()==json.loads(raw)[key],key)
    return blob


def graph():
    data('plan')
    return json.loads(data('RND-028/runs/graph.json'))


def numeric(rules,k,xs):
    # Independent direct arithmetic, using raw integers reduced at each assignment.
    n=rules[k]['arity']
    v={j:x%P for j,x in enumerate(xs)}
    need(len(v)==n,'argument count')
    for op in rules[k]['steps']:
        if 'out'in op:
            y=op['add']
            for x in op['square']:y+=pow(v[x],2,P)
            for b,x in op['linear']:y+=v[x]*b
            v[op['out']]=y%P
        else:
            j=op['rule'];need(0<=j<k,'cycle')
            t=numeric(rules,j,[v[x]for x in op['args']])
            for i,w in enumerate(op['outs']):v[w]=t[rules[j]['arity']+i]
    return v


def positions(g):
    slots={}
    for prog in g['programs']:
        for f,k in enumerate(prog['refs'][1:],1):
            rule=g['rules'][k];n=rule['arity']
            for j,op in enumerate(rule['steps']):
                for w in (op['outs'] if 'rule'in op else [op['out']]):
                    if w<2*n:continue
                    key=prog['sha'],f,w
                    need(key not in slots and 'rule'in op,'local definition')
                    slots[key]=(prog['id'],k,j,n)
    return slots


def reconcile(slots):
    def rows(key):return csv.DictReader(io.StringIO(data(key).decode()))
    bindings={}
    for r in rows('RND-028/bindings.csv'):
        if r['role']!='intermediate' or r['function']=='0':continue
        key=r['acir_sha'],int(r['function']),int(r['witness'])
        need(key not in bindings,'duplicate binding')
        bindings[key]=(r['id'],int(r['rule']),int(r['step']))
    need(bindings=={key:x[:3] for key,x in slots.items()},'rule positions')
    names={r['id']:r['local']for r in rows('RND-033/programs.csv')if r['series']=='28'}
    target={}
    for r in rows('RND-033/targets.csv'):
        if r['role']!='intermediate' or r['function']=='0':continue
        key=r['wire'],int(r['function']),int(r['witness'])
        need(key not in target and r['series']=='28' and r['status']=='unknown' and r['bound']=='1','target')
        target[key]=names[r['id']]
    need(target=={key:x[0] for key,x in slots.items()},'target positions')


def analyze(rules,items,n):
    keys=sorted({(k,w)for (_,_,w),(_,k,_,_)in items})
    scope=sorted({k for k,_ in keys})
    symbolic=[]
    points=POINTS[n]
    ids=[(k,w)for (_,_,w),(_,k,_,_)in items]
    atoms=[]
    for shift in (False,True):
        a=Algebra(shift)
        env={k:execute(rules,k,[a.var(i)for i in range(n)],a)for k in scope}
        vals={q:env[q[0]][q[1]]for q in keys}
        probes=[a.values(pt)for pt in points]
        symbolic.append(({q:tuple(v(x)for v in probes)for q,x in vals.items()},partition(vals[key]for key in ids)))
        atoms.append(len(a.atoms))
    direct={k:[numeric(rules,k,pt)for pt in points]for k in scope}
    lookup={(k,w):tuple(row[w]for row in direct[k])for k,w in keys}
    need(lookup==symbolic[0][0]==symbolic[1][0],'numerical agreement')
    y=[lookup[key]for key in ids]
    labels=partition(y);ordinary=symbolic[0][1];shifted=symbolic[1][1]
    stats=dict(positions=len(items),structural=len(keys),definitions=len(scope),lower=len(set(labels)),upper=len(set(shifted)),
               control=len(set(ordinary)),atoms=atoms,exact=labels==shifted,control_exact=labels==ordinary,
               observations=[len(set(col))for col in zip(*y,strict=True)],minimum=minimum(y))
    evidence=[(sha,f,w,k,j,n,ordinary[i],shifted[i],labels[i]) for i,((sha,f,w),(_,k,j,_)) in enumerate(items)]
    return stats,evidence


def compute():
    g=graph();s=positions(g);reconcile(s)
    stats={};records=[]
    for n in (1,2):
        local=sorted((key,x) for key,x in s.items() if x[-1]==n)
        stats[str(n)],items=analyze(g['rules'],local,n)
        records.extend(items)
    need(len(records)==len(s),'arity coverage')
    summary=dict(arity=stats,positions=len(s),structural=len({(k,j,key[2])for key,(_,k,j,n)in s.items()}),
                 definitions=len({k for _,k,_,_ in s.values()}))
    return dict(summary=summary,records=records)


if __name__=='__main__':
    print(json.dumps(compute()['summary'],sort_keys=True))
