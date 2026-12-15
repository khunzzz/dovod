"""Second arithmetic check: printed equations evaluated at 17 fresh nodes. No proof.py import."""
from pathlib import Path
from collections import Counter
from hashlib import sha256
import json,re,sys,math
D=Path(__file__).resolve().parent
P=21888242871839275222246405745257275088548364400416034343698204186575808495617
NODES=range(101,118)
def require(condition):
    if not condition:raise ValueError('fixed certificate check failed')
raw=(D/'INPUT.sha256').read_bytes()
require(sha256(raw).hexdigest()=='76409d353adf56fd43c97309f4ed2bad94159b74692bbabe4d4109953666d727')
pins={n:h for h,n in (s.split() for s in raw.decode().splitlines())}
def read(name):
    require(name in pins);b=(D/name).read_bytes();require(sha256(b).hexdigest()==pins[name]);return json.loads(b)

def value(coeff,x):
    require(1<=len(coeff)<=5 and all(type(a)==int and 0<=a<P for a in coeff))
    return sum(a*pow(x,i,P) for i,a in enumerate(coeff))%P

def one(key,doc):
    row=read('series/'+key+'.json');family,c,mode=key.split('_');c=int(c)
    require(key==row['id'] and mode in ('inline','fold'))
    definitions=row['compile']['out'].strip().removeprefix('Compiled ACIR for main:\n').split('\n\n')
    cert=doc['coefficients'];require(len(definitions)==len(cert));trace=[];done=set();counts=Counter(examples=1,definitions=len(cert))
    for i in reversed(range(len(definitions))):
        lines=definitions[i].splitlines();pol=cert[i];require(lines[:4]==[f'func {i}','private parameters: '+('[w0]' if i else '[]'),'public parameters: '+('[]' if i else '[w0]'),'return values: [w1]'])
        require(pol[0]==[0,1]);seen={0}
        for line in lines[4:]:
            match=re.fullmatch(r'ASSERT w(\d) = (.*)',line)
            if match:
                j=int(match[1]);kind='row';terms=[v.split('*') for v in match[2].split(' + ')]
                require(all(1<=len(t)<=3 and sum(f.startswith('w') for f in t)<=2 for t in terms))
                for t in terms:
                    for w in t:require(w.isdecimal() or (w.startswith('w') and int(w[1:]) in seen))
                for x in NODES:
                    rhs=sum(math.prod(value(pol[int(w[1:])],x) if w.startswith('w') else int(w) for w in t) for t in terms)
                    require(value(pol[j],x)==rhs%P)
            else:
                call=re.fullmatch(r'CALL func: (\d), predicate: 1, inputs: \[w(\d)\], outputs: \[w(\d)\]',line)
                if not call:raise ValueError('unexpected form')
                f,u,j=map(int,call.groups());kind='apply';require(f in done and u in seen);counts['applications']+=1
                for x in NODES:require(value(pol[j],x)==value(cert[f][1],value(pol[u],x)))
            require(j not in seen);seen.add(j);trace.append([i,j,kind]);counts['coordinates']+=1;counts['substitutions']+=len(NODES)
        require(seen==set(range(len(pol))) and 1 in seen);done.add(i)
    require(trace==doc['trace']);require(doc['interpolated']==cert[0][1])
    for x in NODES:
        a=x*x+c;b=(x+1)*(x+1)+c
        y=dict(one=a+1,twice=a*a+c+1,parallel=a+b,nested=a+3)[family]
        require(value(cert[0][1],x)==y%P);counts['specification']+=1
    return counts

def recount():
    ds=read('proofs.json')['programs'];require(len(ds)==48)
    return dict(sum((one(k,r) for k,r in ds.items()),Counter()))
if __name__=='__main__':
    b=(json.dumps(recount(),sort_keys=True,indent=2)+'\n').encode();p=D/'cross.json'
    if sys.argv[1:]==['--freeze']:p.open('xb').write(b)
    require(p.read_bytes()==b);print(b.decode())
