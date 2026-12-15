"""Reproduce the 60 pre-proved RND-004 A identities, not a general runner."""
import base64, gzip, hashlib, json, os, statistics, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
HERE=Path(__file__).resolve().parent
BIN='e554cf3c7dadeff19af0edcd2754c76a6c29aee04b7431a2fe397ef1429ed57c'
FLAGS=['--fixed','all-params','--targets','all','--no-solve','--no-refine','--format','json']
clock=time.perf_counter_ns

def require(x):
    if not x:raise ValueError('closed positive reference mismatch')
def sha(b):return hashlib.sha256(b).hexdigest()
def pack(x):return json.dumps(x,separators=(',',':'),sort_keys=True).encode()
def load(k,h):
    b=(HERE.parent/k).read_bytes();require(sha(b)==h);return json.loads(b)

def domain():
    sel=load('compiler/series/selection.json','94d0e5f926144a9d777f1b160fdce9db06f8530cc13c078b5d99e3264c195f5f')['cases']
    cc=load('compiler/series/results.json','1250bb34acd56be579d0f784ce406618eb3bf02155459ef465e6801c74798205')['rows']
    proof=load('results/control.json','89bccca2576928adbce0a3bfe83187aa3bf56758f75b236af1e3307a7e7c53b3')['rows']
    cases={};groups={};meta={r['id']:r for r in cc}
    require(len(proof)==len(sel)==len(meta)==len(cc)==60)
    for row in sorted(proof,key=lambda r:r['id']):
        k=row['id'];a=sel[k]['A'];b=a['bytecode'];h=sha(gzip.decompress(base64.b64decode(b,validate=True)))
        require(k not in cases and h==row['acir']==meta[k]['ref'] and meta[k]['matched'] and meta[k]['warning_count']==0)
        expected={i:'output' if t=='return' else 'intermediate' for t,i,_ in row['steps'] if t!='restrict'}
        require(len(expected)==row['intermediates']+1 and row['points']>0)
        cases[k]=(json.dumps({'bytecode':b}).encode(),expected);groups.setdefault(h,k)
    require(len(groups)==57);return cases,list(groups.values())

def check(k,v,expect):
    require(v['artifact']==k+'.json' and v['fixed_mode']=='all-params' and v['target_mode']=='all' and v['schema_version']==3)
    n=len(expect);require(v['summary']==dict(targets=n,verified=n,unknown=0,unsafe=0,error=0,unsupported=0))
    p,=v['programs'];c,=p['circuits'];ret,=[i for i,t in expect.items() if t=='output']
    require(p['name']==k and c['fixed_witnesses']==list(range(ret)) and c['return_values']==[ret] and c['classification']=='strong_determinism')
    require(c['refinement_queries']==0 and not c['unsupported_reasons'] and not c['abstracted_reasons'])
    for name,total in [('outputs',1),('intermediates',n-1)]:
        s=c['variables'][name];require(s['total']==s['checked']==s['verified']==total and s['unresolved']==0)
    require(len(c['targets'])==n and {t['witness_index']:t['category'] for t in c['targets']}==expect)
    require(all(t['status']=='verified' and t['decided_by']=='linear_propagation' for t in c['targets']))

def schedule():return [(w,j,t) for w in [1,2] for j in range(-1,12) for t in ((1,2) if j%2==0 else (2,1))]
def plan():return dict(exe=BIN,flags=FLAGS,jobs=[list(t) for t in schedule()],pins={p:sha((HERE/p).read_bytes()) for p in ('PLAN.md','closed.py','test_closed.py','pilot.json')})

def run(d):
    exe=Path(os.environ['POSITIVE_EXE']).resolve(strict=True);require(sha(exe.read_bytes())==BIN)
    cases,ids=domain();mask=sorted(os.sched_getaffinity(0));require(len(mask)>=2);ref={}
    d.mkdir();(d/'plan.json').write_bytes(pack(plan()))
    try:
        with tempfile.TemporaryDirectory() as folder,gzip.open(d/'raw.jsonl.gz','xb') as f:
            for k,(data,_) in cases.items():(Path(folder)/(k+'.json')).write_bytes(data)
            def call(k):
                start=clock();r={'key':k,'start':start,'mask':sorted(os.sched_getaffinity(0))}
                try:
                    p=subprocess.run([exe,'scan',k+'.json',*FLAGS],cwd=folder,timeout=10,capture_output=True,env={'HOME':folder,'TMPDIR':folder,'RAYON_NUM_THREADS':'1','NO_COLOR':'1','PATH':os.environ['PATH']})
                    r.update(rc=p.returncode,out=p.stdout.decode(),err=p.stderr.decode());require(p.returncode==0 and not p.stderr)
                    v=json.loads(p.stdout);check(k,v,cases[k][1]);require(not ref or ref[k]==v)
                except subprocess.TimeoutExpired as e:r.update(failure='timeout',out=(e.stdout or b'').decode(errors='replace'),err=(e.stderr or b'').decode(errors='replace'))
                except Exception as e:r.update(failure=repr(e))
                r['end']=clock();return r
            for w,j,t in [(2,-2,1)]+schedule():
                os.sched_setaffinity(0,mask[:w]);keys=list(cases) if j==-2 else ids[j:]+ids[:j];start=clock()
                if t==1:rows=list(map(call,keys))
                else:
                    with ThreadPoolExecutor(max_workers=2) as ex:rows=list(ex.map(call,keys))
                end=clock();f.write(pack(dict(job=[w,j,t],start=start,end=end,rows=rows,mask=mask[:w]))+b'\n');f.flush()
                require(not any('failure' in r for r in rows))
                if j==-2:ref={r['key']:json.loads(r['out']) for r in rows}
    finally:os.sched_setaffinity(0,mask)
    require(sha(exe.read_bytes())==BIN)

def summary(d):
    require(json.loads((d/'plan.json').read_bytes())==plan());cases,ids=domain();times={};ref={};last=0;count=0
    with gzip.open(d/'raw.jsonl.gz','rb') as f:
        for (w,j,t),line in zip([(2,-2,1)]+schedule(),f,strict=True):
            a=json.loads(line);require(a['job']==[w,j,t] and len(set(a['mask']))==w and last<=a['start']<a['end']);last=a['end']
            require([r['key'] for r in a['rows']]==(list(cases) if j==-2 else ids[j:]+ids[:j]));events=[]
            for r in a['rows']:
                require('failure' not in r and r['rc']==0 and not r['err'] and r['mask']==a['mask'] and a['start']<=r['start']<r['end']<=a['end'])
                events.extend([(r['start'],1),(r['end'],-1)]);k=r['key'];v=json.loads(r['out']);check(k,v,cases[k][1]);require(ref.setdefault(k,v)==v);count+=1
            live=peak=0
            for _,q in sorted(events):live+=q;peak=max(peak,live)
            require(peak==t and live==0)
            if j>=0:times[w,j,t]=a['end']-a['start']
    med=statistics.median;result={'calls':count,'measured_batches':len(times),'cases':len(ref),'by_cpu':{}}
    for w in (1,2):
        pairs=[(times[w,j,1],times[w,j,2]) for j in range(12)];rat=[x/y for x,y in pairs];wins=sum(v>1 for v in rat);order=[med(rat[i::2]) for i in (0,1)]
        result['by_cpu'][str(w)]=dict(direct_ms=med(x for x,y in pairs)/1e6,two_ms=med(y for x,y in pairs)/1e6,ratio=med(rat),wins=wins,order=order,halves=[med(rat[:6]),med(rat[6:])],saving_pct=med(100*(1-y/x) for x,y in pairs),passed=med(rat)>=1.1 and wins>=10 and min(order)>1)
    return result
if __name__=='__main__':
    action,d=sys.argv[1],Path(sys.argv[2]);require(action in ('run','check'))
    if action=='run':run(d)
    s=summary(d);print(json.dumps(s,indent=2));p=d/'summary.json'
    if action=='run':p.open('x').write(json.dumps(s,indent=2)+'\n')
    else:require(json.loads(p.read_bytes())==s)
