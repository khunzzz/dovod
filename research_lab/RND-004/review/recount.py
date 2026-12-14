"""Read the fixed RND-004 packet as data; emit the recount to stdout only."""
import base64, csv, gzip, hashlib, json, math, statistics
from collections import Counter
from pathlib import Path
if not __debug__: raise RuntimeError('Assertions required')
root=Path(__file__).resolve().parents[1]
e=root/'evidence'; native=e/'native'
p=21888242871839275222246405745257275088548364400416034343698204186575808495617
sha=lambda b:hashlib.sha256(b).hexdigest()
patterns='MISSION.md test_math.py test_run.py test_verify.py study.py basis/cert_min.py basis/construct.py basis/weighted.py run_study.py verify.py evidence/native/*.json evidence/results.csv evidence/summary.json'.split()
files=sorted(x.relative_to(root) for pat in patterns for x in root.glob(pat))
packet=sha(''.join(f'{sha((root/f).read_bytes())}  {f}\n' for f in files).encode())
assert len(files)==73 and packet=='7d04ceaca59bd7affa47e21af44055c9d229a88e558605bb808f3061687f9c3e'
env=json.loads((native/'environment.json').read_bytes())
assert env['mission']==sha((root/'MISSION.md').read_bytes())
assert all(env[k] in (root/'run_study.py').read_text() for k in ('version','compiler','vm'))
js=(1,2,4,8,16)
design={f'{g}_{a}_{f}_{j}':(g,a,f,j) for g,params in [('I',(2,5,7)),('II',(2,4,8))] for a in params for f in ('mono','sym') for j in js}
with (e/'results.csv').open() as stream: csvrows=list(csv.DictReader(stream))
index={t['id']:t for t in csvrows}
assert len(csvrows)==len(index)==60 and set(index)==set(design)=={f.stem for f in native.glob('*.json') if f.stem!='environment'}

def points(g,a):
    m=2*a-1 if g=='I' else a
    # Generate x first. For II use both square roots from a group of order 2m.
    n=m if g=='I' else 2*m
    assert (p-1)%n==0
    for base in range(97,1,-1):
        w=pow(base,(p-1)//n,p)
        if pow(w,n,p)==1 and len({pow(w,k,p) for k in range(n)})==n:break
    else: raise ValueError(n)
    pairs={(0,0)}
    for k in range(m):
        if g=='I':
            x=pow(w,k,p);pairs.add((x,pow(x,a,p)))
        else:
            z=pow(w,k,p);x=z*z%p;pairs.update(((x,z),(x,p-z)))
    assert len(pairs)==n+1 and len({x for x,z in pairs})==m+1
    for x,z in pairs:
        assert z*z%p==x and (pow(x,a,p)==z if g=='I' else pow(x,a,p)*z%p==z)
    return m,n+1,pairs

def polynomial(triples):
    t={}
    for i,k,c in triples:
        assert i>=0 and k>=0 and 0<c<p and (i,k) not in t
        t[i,k]=c
    return t

def add(*terms):
    co=Counter()
    for d in terms:co.update(d)
    return {a:c%p for a,c in co.items() if c%p}
def mul(t,d):
    co=Counter()
    for (i,k),c in t.items():
        for (b,l),v in d.items():co[i+b,k+l]+=c*v
    return add(co)

def check_witness(t,g,a,n,b,h,j):
    U,V=map(polynomial,[t['A'],t['Q']]); G={(0,2):1,(1,0):-1};M={(0,n):1,(0,1):-1}
    residual=add({(0,2*i):c for i,c in enumerate(b)},{(i,0):-c for i,c in enumerate(h)})
    products=mul(U,M),mul(V,G)
    assert add(*products)==residual
    support=set(products[0])|set(products[1]);d=len(h)-1
    assert max(i+k for i,k in support)==t['cost']==2*j
    assert all(2*j*i+d*k<=2*j*d for i,k in support)
    # Change generators explicitly and verify again, before substituting any point.
    q=int(g=='II');H={(a,q):1,(0,1):-1}; S={(l,2*(a-1-l)+q):1 for l in range(a)}
    assert add(H,mul(G,S))==add(M)
    assert add(mul(U,H),mul(add(V,mul(U,S)),G))==residual

def chain(base,n):
    s=base
    for bit in bin(n)[3:]:
        s=f'({s} * {s})'
        if bit=='1': s=f'({s} * {base})'
    return s

def dense(c):
    expr=str(c[-1])
    for v in reversed(c[:-1]):
        expr='x' if expr=='1' else '('+expr+' * x)'
        if v: expr='('+expr+' + '+str(v)+')'
    return expr

def measurements(vs,g,a,f,j,b,h):
    public='x: pub Field'; names=[('x','public')];chk='    assert(z*z == x);'
    if g=='I':body=['    let z = '+chain('x',a)+';',chk]
    else:
        public+=', z: Field';names.append(('z','private'));body=[chk,'    assert('+chain('x',a)+' * z == z);']
    expr=chain('z',2*j) if f=='mono' else ' + '.join(chain(t,2*j) for t in ['(z + 1)','(z - 1)'])
    ops=[]; sizes=[]; raw=[]
    assert set(vs)==set('ABC')
    for k,out in zip('ABC',[expr,dense(b),dense(h)]):
        v=vs[k];abi=v['abi'];assert abi==vs['A']['abi']
        assert abi['parameters']==[dict(name=x,visibility=y,type={'kind':'field'}) for x,y in names]
        assert abi['return_type']==dict(abi_type={'kind':'field'},visibility='public')
        text='\n'.join(['fn main('+public+') -> pub Field {',*body,'    '+out,'}',''])
        assert v['source']==text and sha(text.encode())==v['nr_sha256']
        lines=[s.replace('|',' ').split() for s in v['info'].splitlines() if s.startswith('|')]
        assert lines==[['Package','Function','ACIR','Opcodes','Brillig','Opcodes'],['algebra','main',str(v['ops']),'0']]
        count=int(lines[1][2]);acir=v['acir'].strip().splitlines()
        assert len(acir)==count+5 and count>0 and all(s.startswith('ASSERT ') for s in acir[5:])
        binary=gzip.decompress(base64.b64decode(v['bytecode'],validate=True))
        assert sha(binary)==v['acir_sha256'] and len(binary)==v['size']
        ops.append(count);sizes.append(len(binary));raw.append(binary)
    assert (raw[1]==raw[2])==(b==h)
    return ops,sizes

rows=[];domains={}
for key,(g,a,f,j) in design.items():
    t=json.loads((native/(key+'.json')).read_bytes()); hold=(g,a) in [('I',7),('II',8)]
    assert [t[k] for k in ('id','group','a','family','j','holdout','status')]==[key,g,a,f,j,hold,'ok']
    m,n,pts=points(g,a);domains[g+str(a)]={'pairs':len(pts),'x':m+1}
    b=[int(i==j) if f=='mono' else 2*math.comb(2*j,2*i)%p for i in range(j+1)]
    h=[b[0]]+[0]*min(j,m)
    for i in range(1,j+1):h[1+(i-1)%m]=(h[1+(i-1)%m]+b[i])%p
    while h and not h[-1]: h.pop()
    assert h and t['ordinary']==t['h']==h and t['even']==b,key
    assert t['P']==[0,0,1] and t['M']==[0,p-1]+[0]*(n-2)+[1] and t['B']==[0,p-1]+[0]*(m-1)+[1]
    assert t['f']==[0 if i%2 else b[i//2] for i in range(2*j+1)]
    check_witness(t,g,a,n,b,h,j)
    obs=t['observations'];assert len(obs)==n and {(o['x'],o['z']) for o in obs}==pts
    for o in obs:
        x,z=o['x'],o['z']; y=(z**(2*j) if f=='mono' else (z+1)**(2*j)+(z-1)**(2*j))%p
        assert all(y==o[k] for k in ['ref','A','B','C']) and sum(v*x**i for i,v in enumerate(h))%p==y
    ops,sizes=measurements(t['variants'],g,a,f,j,b,h);A,B,C=ops
    r=dict(id=key,group=g,a=a,family=f,j=j,holdout=hold,points=n,cost=2*j,h_degree=len(h)-1,A=A,B=B,C=C,A_minus_C=A-C,B_minus_C=B-C,bytes_A=sizes[0],bytes_B=sizes[1],bytes_C=sizes[2])
    assert {k:str(v) for k,v in r.items()}==index[key]
    rows.append(dict(r,same=b==h,param=g+str(a)))

def aggregate(part):
    sums=lambda prefix:{k:sum(t[prefix+k] for t in part) for k in 'ABC'}
    totals=sums('');res=dict(n=len(part),executions=sum(3*t['points'] for t in part),identical_B_C=sum(t['same'] for t in part),ops=totals,raw_bytes=sums('bytes_'))
    for k in 'AB':
        d=[t[k+'_minus_C'] for t in part];delta=totals[k]-totals['C'];assert delta==sum(d)
        res[k+'_to_C']=dict(equal=d.count(0),lower=sum(x>0 for x in d),higher=sum(x<0 for x in d),min_saving=min(d),max_saving=max(d),sum_saving=delta,median_saving=statistics.median(d),percent_of_total_saved=round(100*delta/totals[k],2))
    return res
parts={'all':rows,'development':[t for t in rows if not t['holdout']],'holdout':[t for t in rows if t['holdout']]}
for field in ('group','family','j'):
    for value in {t[field] for t in rows}:parts[str(value)]=[t for t in rows if t[field]==value]
stats={k:aggregate(v) for k,v in parts.items()}
assert stats==json.loads((e/'summary.json').read_bytes())
extra={k:aggregate([t for t in rows if t['param']==k]) for k in domains}
extra.update({k:aggregate([t for t in rows if t['same']==v]) for k,v in [('same',True),('changed',False)]})
print(json.dumps(dict(packet=packet,files=len(files),csv_equal=len(rows),summary_equal=len(stats),domains=domains,stats=stats,extra=extra,regressions={t['id']:t['A_minus_C'] for t in rows if int(t['A_minus_C'])<0},example=next(t for t in rows if t['id']=='I_2_sym_4')),sort_keys=True,indent=2))
