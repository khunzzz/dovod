"""Recompute stored mathematical evidence, without a solver or network."""
import itertools,json,math,collections
from pathlib import Path
from systems import generate,valid,proof
import design,holdout,exceptional,pilot
D=Path(__file__).resolve().parent
if not __debug__:raise RuntimeError('Do not use -O')

def get(k):return json.loads((D/k).read_bytes())

def recover(key):
    t=next(t for t in holdout.cases() if t['id']==key);p,n=t['p'],t['n'];poly=collections.Counter()
    for z in itertools.product([0,1],repeat=n):
        c=pow(sum((1-2*x)*w for x,w in zip(z,t['w']))-t['target'],-1,p)
        ones=tuple(i for i,x in enumerate(z) if x);zeros=tuple(i for i,x in enumerate(z) if not x)
        for k in range(len(zeros)+1):
            for s in itertools.combinations(zeros,k):poly[tuple(sorted(ones+s))]+=c*(-1)**k
    for z in itertools.product([0,1],repeat=n):
        val=sum(c*math.prod(z[i] for i in mask) for mask,c in poly.items())
        assert val*(sum((1-2*x)*w for x,w in zip(z,t['w']))-t['target'])%p==1
    return dict(id=key,degree=1+max(len(k) for k,v in poly.items() if v%p),top=poly[tuple(range(n))]%p,
                coeffs=[[list(ix),v%p] for ix,v in sorted(poly.items()) if v%p])

def run():
    for k,v in design.objects().items():assert design.encode(v)==(D/'data'/(k+'.json')).read_bytes(),k
    small:list[dict]=[]
    for p,n in [(5,2),(7,3),(11,4)]:
        for sh,law,sat in itertools.product(('path','star','tree','blocks'),('line','square','sum'),(True,False)):
            t=generate(p,n,sh,law,0,sat);count=sum(valid(t,x) for x in itertools.product(range(p),repeat=n));v=proof(t)
            assert bool(count)==sat and count==v['count']
            small.append(dict(id=t['id'],count=count,tuples=p**n,expected=v['count'],key=json.dumps(t['eq'])))
    assert small==get('evidence/brute-preliminary.json')
    degree=[]
    for p in (5,7,11,13,17,101,65537):
        for n in range(2,min(13,p//2+1)):
            T=1-n%2;r=(n-T)*pow(2,-1,p)%p;assert r not in range(n+1)
            a=sum((-1)**(n-i)*math.comb(n,i)*pow(i-r,-1,p) for i in range(n+1))%p
            b=(-1)**n*math.factorial(n)*pow(math.prod(i-r for i in range(n+1)),-1,p)%p
            assert a==b!=0
            for sh in ('path','star','tree','blocks'):
                t=generate(p,n,sh,'sum',13,False);assert not proof(t)['count'] and len(t['eq'][-1])==n+1
                assert all(len(t['eq'][i])==(3 if j is None else 6) for i,j in enumerate(t['par']))
            degree.append(dict(n=n,p=p,T=T,r=r,inclusion=a,difference=b))
    assert degree==get('evidence/degree.json')
    weighted=[recover(t['id']) for t in holdout.cases() if not holdout.oracle(t)['count']]
    assert weighted==get('evidence/weighted-degree.json')
    prof=exceptional.study();assert prof==get('evidence/exceptional.json')
    for w in weighted:
        t=next(t for t in holdout.cases() if t['id']==w['id']);f=next(f for f in prof if f['weights']==t['w'])
        assert t['p']>f['floor'] and not f['exceptions'] and w['degree']==f['degree_Q']
    rows=[json.loads(s) for s in (D/'evidence/pilot.jsonl').read_text().splitlines()]
    for i,((t,e),r) in enumerate(zip(pilot.grid(),rows,strict=True)):
        assert (r['index'],r['id'],r['engine'],r['expected'])==(i,t['id'],e,proof(t)['status'])
        if r['status']=='ok':
            ans=r['response'];assert ans['status']==r['expected'] and (valid(t,ans['model']) if ans['status']=='sat' else ans['model'] is None)
        elif r['status']=='unknown':assert r['response']['status']=='unknown (TIMEOUT)'
        else:assert r['status']=='error' and r['returncode']==-6
    assert collections.Counter(r['status'] for r in rows)=={'ok':46,'unknown':12,'error':6}
    return dict(descriptions=len(small),distinct=len({(x['id'].split('.')[0],x['key']) for x in small}),tuples=sum(x['tuples'] for x in small),finite_difference=len(degree),weighted=len(weighted),all_profiles=len(prof),pilot=len(rows))
if __name__=='__main__':print(json.dumps(run(),sort_keys=True))
