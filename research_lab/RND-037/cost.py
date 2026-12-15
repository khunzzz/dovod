"""Read-only check of formal substitutions, independent of the native counters."""
import hashlib
import json
from collections import Counter
from pathlib import Path
import sys
D=Path(__file__).resolve().parent
PIN='02f254d716460c2fa744cfe7da7764bb2278a335024c92dcd29d4e78b60b7896'


def need(ok,why):
    if not ok:raise ValueError(why)


def sha(data):return hashlib.sha256(data).hexdigest()


def data():
    raw=(D/'inputs.json').read_bytes();need(sha(raw)==PIN,'input inventory')
    q=json.loads(raw);need(sha((D/'PLAN.md').read_bytes())==q['plan'],'plan')
    frozen={}
    for k,h in q['files'].items():
        p=D.parent/k;need(p==p.resolve() and sha(p.read_bytes())==h,k)
        if p.suffix=='.json':frozen[p.name]=json.loads(p.read_bytes())
    return frozen


def can_reuse(parent,child,inputs,available):
    return available and parent==child and inputs==list(range(parent))


def audit():
    files=data();g=files['graph.json'];rules=g['rules']
    sys.path.insert(0,str(D.parent/'RND-034'))
    try:import forms
    finally:sys.path.pop(0)
    need(Path(forms.__file__).resolve()==D.parent/'RND-034/forms.py','pinned module')
    costs=[]
    for i,rule in enumerate(rules):
        children=[s['rule'] for s in rule['steps'] if 'rule'in s]
        need(all(0<=j<i for j in children),'order')
        costs.append(sum(1+costs[j] for j in children))
    out=[]
    for n,group in enumerate(files['packet.json']['groups'],1):
        # Root selection comes from the graph, not from prior class labels.
        freq=Counter(k for b in g['programs'] for k in b['refs'][1:] if rules[k]['arity']==n
            and any(any(w>=2*n for w in op.get('outs',[op.get('out',0)])) for op in rules[k]['steps']))
        need(set(freq)=={x['rule']for x in group['rows']},'root coverage')
        calls=sum(costs[k]for k in freq)
        need(calls==group['calls'] and sum(costs[k]*m for k,m in freq.items())==group['unshared_calls'],'logical cost')
        plain=forms.Algebra(False);alt=forms.Algebra(False)
        prev=None;roots={};edges=[];slots=0;expanded=0
        for k in sorted(freq):
            reference=forms.execute(rules,k,[plain.var(i)for i in range(n)],plain)
            v={i:alt.var(i) for i in range(n)}
            for j,op in enumerate(rules[k]['steps']):
                if 'rule' not in op:
                    terms=[(a,v[i])for a,i in op['linear']]+[(1,alt.square(v[i])) for i in op['square']]
                    v[op['out']]=alt.sum(op['add'],terms);continue
                child=op['rule'];arity=rules[child]['arity']
                if can_reuse(n,arity,op['args'],child in roots):
                    res=roots[child]
                    edges.append(dict(root=k,step=j,child=child,avoided=1+costs[child],adjacent=prev==child))
                else:
                    expanded+=1+costs[child]
                    res=forms.execute(rules,child,[v[w] for w in op['args']],alt)
                for w,i in zip(op['outs'],range(arity,2*arity),strict=True):v[w]=res[i]
            need(v==reference and alt.atoms==plain.atoms,'symbolic mismatch')
            slots+=len(v);prev=k;roots[k]=v
        saved=sum(x['avoided']for x in edges);need(expanded+saved==calls,'cost mismatch')
        out.append(dict(arity=n,roots=len(freq),local_slots=slots,calls=calls,expanded=expanded,saved=saved,
                        hits=len(edges),adjacent=sum(x['adjacent'] for x in edges),edges=edges))
    return out


if __name__=='__main__':
    for group in audit():print({k:v for k,v in group.items()if k!='edges'})
