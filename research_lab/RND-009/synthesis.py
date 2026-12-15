"""Reconstruct polynomials from only the 45 fixed printed arithmetic examples."""
from pathlib import Path
import hashlib,json,re,sys,math,base64,gzip
D=Path(__file__).resolve().parent
P=21888242871839275222246405745257275088548364400416034343698204186575808495617
NODES=(3,4,5,6,7)

def sha(b):return hashlib.sha256(b).hexdigest()
def need(b):
    if not b:raise ValueError('outside the fixed interpolation sample')

def lagrange(xs,ys):
    need(1<=len(xs)==len(ys)==len(set(xs))<=5)
    result=[0]*len(xs)
    for i,u in enumerate(xs):
        den=1;tmp=[1]
        for j,v in enumerate(xs):
            if i==j:continue
            den=den*(u-v)%P
            tmp=[(right-v*left)%P for right,left in zip([0]+tmp,tmp+[0])]
        weight=ys[i]*pow(den,-1,P)%P
        result=[(r+weight*b)%P for r,b in zip(result,tmp)]
    while len(result)>1 and result[-1]==0:result.pop()
    return result

def build(text,nodes):
    pin=(D/'printed.sha256').read_bytes()
    need(sha(pin)=='d64ec4ccd959cff79c54542cde582094e38e69fb3fb1477719339626104d9df1')
    need(sha(text.encode()) in pin.decode().splitlines() and nodes in [NODES[:i] for i in range(1,6)])
    blocks=text.strip().split('\n\n');blocks[0]=blocks[0].removeprefix('Compiled ACIR for main:\n');done={}
    for i in reversed(range(len(blocks))):
        lines=blocks[i].splitlines();need(lines[0]==f'func {i}' and lines[3]=='return values: [w1]')
        values={0:list(nodes)}
        for t in lines[4:]:
            apply=re.fullmatch(r'CALL func: (\d), predicate: 1, inputs: \[w(\d)\], outputs: \[w(\d)\]',t)
            if apply:
                f,u,v=map(int,apply.groups());need(f in done and u in values and v not in values)
                values[v]=[sum(coef*pow(y,j,P) for j,coef in enumerate(done[f][1]))%P for y in values[u]]
            else:
                lhs,expr=t.split(' = ');v=int(lhs.removeprefix('ASSERT w'));need(v not in values)
                def factor(x,k):return values[int(x[1:])][k] if x.startswith('w') else int(x)
                values[v]=[sum(math.prod(factor(x,k) for x in term.split('*')) for term in expr.split(' + '))%P for k in range(len(nodes))]
        need(set(values)==set(range(len(values))))
        done[i]=[[0,1]]+[lagrange(nodes,values[v]) for v in range(1,len(values))]
    return [done[i] for i in range(len(done))]

def experiment():
    import proof
    records=proof.locked();representations={};index={};out={}
    for k,item in records.items():
        key=sha(gzip.decompress(base64.b64decode(item['bytecode'])));text=item['compile']['out'];index[k]=key
        need(representations.setdefault(key,text)==text)
    need(len(representations)==len(set(representations.values()))==45)
    for n in range(1,6):
        candidates={h:build(representations[h],NODES[:n]) for h in sorted(representations)}
        passed=[];rejected=[];count=0
        for k,item in records.items():
            doc=candidates[index[k]]
            try:_,trace=proof.check(item,doc)
            except ValueError:rejected.append(k);continue
            passed.append(k);count+=len(trace)
        out[str(n)]=dict(proved=len(passed),distinct_proved=len({index[k] for k in passed}),coordinates=count,rejected=rejected,main_fold=len([k for k in passed if k.endswith('_fold')]),certificate_digest=sha(json.dumps(candidates,sort_keys=True).encode()))
    expected=json.loads((D/'proofs.json').read_bytes())['programs']
    need(set(records)==set(expected) and all(candidates[index[k]]==v['coefficients'] for k,v in expected.items()))
    return out
if __name__=='__main__':
    v=experiment();b=(json.dumps(v,indent=1,sort_keys=True)+'\n').encode();f=D/'synthesis.json'
    if sys.argv[1:]==['--freeze']:f.open('xb').write(b)
    need(f.read_bytes()==b)
    for n,row in v.items():print(n,row['proved'],row['distinct_proved'],row['coordinates'],row['main_fold'],len(row['rejected']))
