from pathlib import Path
from collections import Counter
from itertools import combinations,permutations
from statistics import median
import csv,hashlib,json,os,platform,subprocess,sys,io
D=Path(__file__).resolve().parent
PIN='06df0df4e855e127ab4218076ccaa1da1634e74ac211f19bee421248a5db8aa5'
P=21888242871839275222246405745257275088548364400416034343698204186575808495617

def need(x):
    if not x:raise ValueError('inconsistent experiment')
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def extract():
    path=D.parent/'RND-009/proofs.json';need(h(path)==PIN);data=json.loads(path.read_bytes())['programs'];rows=[]
    for k,item in sorted(data.items()):
        family,c,m=k.split('_');fold=m=='fold'
        for i,fs in enumerate(item['coefficients']):
            for j,a in enumerate(fs[1:],1):
                role='f'
                if i==0 and j==1:role=family
                elif i==0 and family=='parallel' and j in [3,4]:role={3:'shift',4:'right'}[j]
                elif i==0 and family=='twice' and j==3:role='inner'
                elif family=='nested' and ((i==0 and j==2) or (i==1 and j==1)):role='g'
                need(len(a)<=5 and (fold or i==0));rows.append([k,i,j,role,int(c),*a,*([0]*(5-len(a)))])
    need(len(data)==48 and len(rows)==132);return rows

def encoded(rows):return ''.join(','.join(map(str,r))+'\n' for r in rows).encode()
def det(xs,q):
    # Leibniz formula, independent of the generalized Vandermonde identity.
    n=len(xs);assert n==4
    return sum((-1)**sum(i>j for i,j in combinations(s,2))*__import__('math').prod(pow(x,e,q) for x,e in zip(xs,s)) for s in permutations((0,1,2,4)))%q

def small():
    out={}
    for q in [5,7,11,13,17,19]:
        counts=Counter()
        for xs in combinations(range(q),4):
            d=det(xs,q);v=__import__('math').prod(y-x for x,y in combinations(xs,2))%q
            need(d==v*sum(xs)%q);counts['sets']+=1;counts['singular']+=int(d==0)
        need(counts['sets']==counts['singular']*q);out[str(q)]=dict(counts)
    return out

def stats(records):
    pairs=[a/b for a,b,_ in records];m=median(pairs);w=sum(x>1 for x in pairs);n=len(pairs)
    need(n in (20,24) and Counter(o for _,_,o in records)=={0:n//2,1:n//2})
    orders=[median(a/b for a,b,o in records if o==i) for i in (0,1)];halves=[median(pairs[:n//2]),median(pairs[n//2:])]
    return dict(n=n,ratio=m,ms=[median(x[i] for x in records)/1e6 for i in (0,1)],wins=w,orders=orders,halves=halves,saving=median((1-b/a)*100 for a,b,_ in records),passed=m>=1.10 and w*5>=4*n and min(orders)>1)

def serial_schedule():
    for b,perm in [(-1,tuple(range(4))),*enumerate(permutations(range(4)))]:
        for n in ([132,39] if b%2==0 else [39,132]):
            for m in perm:yield [b,n,256,m,1]

def threaded_schedule():
    for b in range(-1,20):
        for n in ([1,256] if b%2==0 else [256,1]):
            for workers in ([1,2] if (b//2)%2==0 else [2,1]):yield [b,132,n,3,workers]

def profiles():return [('serial',[0],serial_schedule),('single',[0],threaded_schedule),('dual',[0,1],threaded_schedule)]

def collect(binpath):
    out=D/'results';out.mkdir();need(os.sched_getaffinity(0)=={0,1})
    meta=dict(binary=h(binpath),toolchain=subprocess.check_output(['rustc','-Vv']).decode(),platform=platform.platform(),python=platform.python_version(),cpu=next(l.split(':')[-1].strip() for l in Path('/proc/cpuinfo').read_text().splitlines() if l.startswith('model name')),pins={f:h(D/f) for f in ['src/main.rs','test_run.py','Cargo.lock','Cargo.toml','PLAN.md','records.csv','run.py']})
    (out/'meta.json').write_text(json.dumps(meta,indent=2)+'\n');
    for key,mask,order in profiles():
        log=out/(key+'.csv');schedule=encoded(order());(out/(key+'.plan')).write_bytes(schedule)
        with log.open('xb') as o,(out/(key+'.err')).open('xb') as err:
            proc=subprocess.run(['taskset','-c',','.join(map(str,mask)),str(binpath)],input=schedule,stdout=o,stderr=err,timeout=180)
            proc.check_returncode()
        need(h(binpath)==meta['binary'])
    with (out/'coefficients.csv').open('xb') as o:subprocess.run([str(binpath),'dump'],stdout=o,check=True)

def summary():
    out=D/'results';meta=json.loads((out/'meta.json').read_bytes());need(all(h(D/k)==v for k,v in meta['pins'].items()))
    rs=list(csv.reader((D/'records.csv').read_text().splitlines()));need(len(rs)==132);seen=set();ns={132:[0]*4,39:[0]*4};expected=[]
    for i,r in enumerate(rs):
        a=tuple(map(int,r[5:]));need(len(a)==5);sizes=[5,4,max(k for k,x in enumerate(a) if x)+1,sum(x!=0 for x in a)]
        for j,n in enumerate(sizes):
            ns[132][j]+=n
            if a not in seen:ns[39][j]+=n
            expected.append([i,j,n,*a])
        seen.add(a)
    need(len(seen)==39 and encoded(expected)==(out/'coefficients.csv').read_bytes());res={'sizes':ns,'small':small(),'runs':{},'ratios':{}}
    for key,mask,order in profiles():
        sched=list(order());need((out/(key+'.plan')).read_bytes()==encoded(sched) and not (out/(key+'.err')).read_bytes());actual=[list(map(int,l)) for l in csv.reader((out/(key+'.csv')).read_text().splitlines())];need(len(sched)==len(actual));times={};ops=0
        for ix,(row,s) in enumerate(zip(actual,sched,strict=True)):
            b,n,rep,m,w=s;need(row[:5]==s and len(row)==9);elapsed,checked,probes,cpus=row[5:];need(elapsed>0 and checked==n*rep and probes==ns[n][m]*rep and cpus==len(mask));ops+=checked
            if b>=0:times[tuple(s)]=(elapsed,ix)
        res['runs'][key]=dict(raw=len(actual),measured=len(times),checks_including_warmups=ops)
        def compare(tag,keys):
            d=[]
            for a,b in keys:
                x,i=times[a];y,j=times[b];d.append((x,y,int(i>j)))
            res['ratios'][tag]=stats(d)
        if key=='serial':
            for n in [132,39]:
                for a,b,tag in [(2,3,'G-S'),(0,1,'D5-U4'),(0,3,'D5-S')]:compare(str(n)+'_'+tag,[((i,n,256,a,1),(i,n,256,b,1)) for i in range(24)])
        else:
            for n in [1,256]:compare(key+'_'+str(n),[((i,132,n,3,1),(i,132,n,3,2)) for i in range(20)])
    return (json.dumps(res,indent=2,sort_keys=True)+'\n').encode()
if __name__=='__main__':
    cmd=sys.argv[1];p=D/'records.csv'
    if cmd=='extract':
        data=encoded(extract());
        if not p.exists():p.open('xb').write(data)
        need(p.read_bytes()==data);print(h(p),small())
    elif cmd in ('run','check'):
        if cmd=='run':collect(Path(sys.argv[2]).resolve(strict=True))
        data=summary();dest=D/'results/summary.json'
        if cmd=='run':dest.open('xb').write(data)
        need(dest.read_bytes()==data);info=json.loads(data);print(info['sizes'],info['runs']);
        for k,v in info['ratios'].items():print(k,round(v['ratio'],4),v['wins'],v['passed'],v['ms'])
    else:raise ValueError('command')
