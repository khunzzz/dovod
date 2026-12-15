"""Fixed, positive RND-004 A models only. Replays compiler-printed definitions in order."""
import json,re,hashlib,math,collections,subprocess
from pathlib import Path
from identity import require,P
D=Path(__file__).resolve().parent
BASE='89f04d72cfa797fa25bc0e5a8565bbac09edf0a4'
SRC=D/'compiler/series'

def checked(p,h):
    b=p.read_bytes();require(hashlib.sha256(b).hexdigest()==h);return b

def points():return json.loads(checked(D/'inputs/observed.json','8a5ea6e350acbc3d653ed81794337b977c7c07f0e39a3a34698b0173c5458780'))

def git_points():
    selected=json.loads((SRC/'selection.json').read_bytes())['cases'];original=points()
    for k,case in selected.items():
        b=subprocess.check_output(['git','show',BASE+':research_lab/RND-004/evidence/native/'+k+'.json'],cwd=D)
        require(hashlib.sha256(b).hexdigest()==case['native_sha256'])
        require([{z:t[z] for z in ('x','z','ref','A')} for t in json.loads(b)['observations']]==original[k])

def trace(key,circuit,pts):
    g,a,f,j=key.split('_');a=int(a);j=int(j);second=(g=='II');y=1+int(second)
    count=2*a-int(not second);require((P-1)%count==0 and len(pts)==count+1)
    require(len({(row['x'],row['z']) for row in pts})==len(pts))
    header=['Compiled ACIR for main:','func 0','private parameters: '+('[w1]' if second else '[]'),'public parameters: [w0]',f'return values: [w{y}]']
    lines=circuit['acir'].strip().splitlines();require(lines[:5]==header and len(lines[5:])==circuit['ops'])
    fixed=set(range(y));answer=[];steps=[]
    for row in pts:
        x,z=row['x'],row['z'];require(all(type(v) is int and 0<=v<P for v in [x,z]))
        require(z*z%P==x and (pow(x,a,P)*z%P==z if second else pow(x,a,P)==z))
        ref=pow(z,2*j,P) if f=='mono' else (pow(z+1,2*j,P)+pow(z-1,2*j,P))%P
        require(row['ref']==row['A']==ref)
        values={0:x}
        if second:values[1]=z
        path=[]
        for line in lines[5:]:
            match=re.fullmatch(r'ASSERT w(\d+) = ([w0-9* +\-]+)',line);require(match is not None)
            if match is None:raise ValueError(line)
            lhs=int(match[1]);rhs=match[2];deps=sorted({int(k) for k in re.findall('w([0-9]+)',rhs)})
            require(set(deps)<=values.keys());value=0
            for term in rhs.replace(' - ',' + -').split(' + '):
                product=-1 if term.startswith('-') else 1
                for part in term.lstrip('-').split('*'):
                    if part.startswith('w'):product*=values[int(part[1:])]
                    else:require(part in ('1','2'));product*=int(part)
                value+=product
            value%=P
            if lhs in fixed:require(values[lhs]==value);op='restrict'
            else:require(lhs not in values);values[lhs]=value;op='return' if lhs==y else 'define'
            path.append([op,lhs,deps])
        if not steps:steps=path
        require(steps==path and values[y]==ref and sorted(values)==list(range(len(values))))
        answer.append([values[i] for i in range(len(values))])
    require(sum(op=='return' for op,_,_ in steps)==1)
    nr=sum(op=='define' for op,_,_ in steps);require(len(answer[0])==nr+y+1)
    return steps,answer,nr

def counts(rows):
    return dict(programs=len(rows),**{k:sum(r[k] for r in rows) for k in ('ops','intermediates','returns','restrictions','points','archived_checked_internal','values_verified','assignments')})

def compute(observed=None):
    d=json.loads(checked(SRC/'selection.json','94d0e5f926144a9d777f1b160fdce9db06f8530cc13c078b5d99e3264c195f5f'))
    rc=checked(SRC/'static.jsonl','c56393cdc2baa1d8cca39e47473b3e767c42808ced4d580a077bcc6223d5fa19')
    orig=points() if observed is None else observed
    require(set(d['cases'])==set(orig) and len(orig)==60)
    history={}
    for line in rc.splitlines():
        phase,i,key,mode,_,v=json.loads(line);require(phase=='static' and i==-1 and mode in ['off','proof'] and (key,mode) not in history)
        report=json.loads(v['stdout']);c=report['programs'][0]['circuits'][0];history[key,mode]=c
        require(c['targets'][0]['decided_by']=='linear_propagation' and c['targets'][0]['status']=='verified')
    require(len(history)==120);rows=[];unique={}
    for key,case in d['cases'].items():
        artifact=case['A'];steps,table,nr=trace(key,artifact,orig[key]);ret=1+int(key.startswith('II_'))
        for mode in ['off','proof']:
            c=history[key,mode];m=c['variables']['intermediates']
            require(c['fixed_witnesses']==list(range(ret)) and c['return_values']==[ret] and m['total']==m['unresolved']==nr and m['checked']==0 and c['witness_wires']==len(table[0]))
        row=dict(id=key,holdout=case['holdout'],acir=artifact['acir_sha256'],ops=len(steps),intermediates=nr,returns=1,restrictions=sum(e[0]=='restrict' for e in steps),points=len(table),values_verified=nr*len(table),assignments=len(table)*len(steps),archived_checked_internal=m['checked'],steps=steps,table=table)
        require(row['restrictions']==ret and len(steps)==1+nr+ret)
        first=unique.setdefault(row['acir'],row);require(first['steps']==steps and first['table']==table and first['holdout']==row['holdout']);rows.append(row)
    return dict(all=counts(rows),unique=counts(list(unique.values())),holdout=counts([v for v in rows if v['holdout']]),rows=rows)
if __name__=='__main__':print(json.dumps(compute(),indent=1))
