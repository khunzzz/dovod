"""One predeclared matched run. Only built-in positive mathematical examples."""
import json,io,hashlib,zipfile,os,sys,re,tempfile,time,subprocess as sp,platform
from pathlib import Path
D=Path(__file__).resolve().parent
PIN='3694ab4a885d60447de6eb9267d0a45e079d3fc36cb0c1c164d08f51187ac40c'
def need(v,msg='invariant'):
    if not v:raise ValueError(msg)
def dump(x):return (json.dumps(x,sort_keys=True,separators=(',',':'))+'\n').encode()
def sha(v):return hashlib.sha256(v).hexdigest()
def unpack(b,h,k,n):
    need(sha(b)==h,k)
    with zipfile.ZipFile(io.BytesIO(b))as z:
        ns=z.namelist();need(len(ns)==len(set(ns))==n and not z.testzip() and all(x.startswith(k+'/')and '..'not in Path(x).parts for x in ns),k);return {x[len(k)+1:]:z.read(x)for x in ns}
def prior():return unpack((D/'RND-024.zip').read_bytes(),PIN,'RND-024',45)
def expected():
    z=prior();a=unpack(z['RND-021.zip'],'48afd4a092b8e6dfd2ef117d535da7ac57150cfccc7b26b92186ba70e26d3122','RND-021',22);b=unpack(a['RND-020.zip'],'09fc8d4ccdf0b06a64c5d22f13026b1397eeb63b8de19cc18a70e5475e3317bb','RND-020',94);out=[]
    for row in json.loads(a['catalog.json'])+json.loads(z['controls.json']):
        k=row['id'];r=json.loads(json.loads(z['runs/'+k+'.json'])['proof']['out']) if k.startswith('r24_')else json.loads(b['runs/'+k+'/proof.json']);v=r['composition_replay'];need(v['id']==k and v['sha']==row['sha'],k);out.append(v)
    need(len({x['id']for x in out})==len({x['sha']for x in out})==len(out)==36);return out

def schedule():
    shapes=[(1,1),(2,1),(1,32),(2,32)]
    for b in range(44):
        for i in range(4):
            j=(i+b)%4
            for worker in ((1,2)if (j+b)%2==0 else(2,1)):yield b,'ABCD'[j],*shapes[j],worker

def run(exe,root):
    exe=exe.resolve(strict=True);h=sha(exe.read_bytes());prior_out=expected();initial=sorted(os.sched_getaffinity(0));need(len(initial)>=2,'two CPUs required');cpus=initial[:2];root.mkdir();plan=dict(binary=h,visible=initial,cpu=cpus,arch=platform.machine(),kernel=platform.release(),python=platform.python_version(),protocol=sha((D/'PLAN.md').read_bytes()),script=sha((D/'timed.py').read_bytes()),schedule=list(schedule()),warmup=4,version=1)
    (root/'plan.json').open('xb').write(dump(plan));first=None
    with tempfile.TemporaryDirectory()as td,(root/'raw.jsonl').open('xb')as log:
        env=dict(PATH=os.environ['PATH'],HOME=td,TMPDIR=td,LC_ALL='C.UTF-8',NO_COLOR='1')
        try:
            for order,(block,group,cpu,rounds,jobs)in enumerate(schedule()):
                mask=cpus[:cpu];os.sched_setaffinity(0,mask);need(sorted(os.sched_getaffinity(0))==mask,'affinity')
                args=['proof-batch','--jobs',str(jobs),'--rounds',str(rounds),'--measure'];cmd=[exe,*args]
                start=time.perf_counter_ns();run=sp.run(cmd,cwd=td,env=env,capture_output=True,stdin=sp.DEVNULL,timeout=30);end=time.perf_counter_ns()
                err=run.stderr.decode();m=re.fullmatch(r'kernel_ns=(\d+)\n',err);inner=int(m[1])if m else None
                rec=dict(order=order,block=block,group=group,cpus=mask,rounds=rounds,jobs=jobs,warmup=block<4,start=start,end=end,wall=end-start,kernel=inner,rc=run.returncode,stderr=err,sha=sha(run.stdout),size=len(run.stdout),args=args)
                log.write(dump(rec));log.flush();need(run.returncode==0 and inner and 0<inner<=end-start,order);need(json.loads(run.stdout)==prior_out,order)
                if first is None:first=run.stdout;(root/'receipts.json').open('xb').write(first)
                need(run.stdout==first and sorted(os.sched_getaffinity(0))==mask,order)
        finally:os.sched_setaffinity(0,initial)
    need(sha(exe.read_bytes())==h);print('rows',order+1,'binary',h,'receipt',sha(first))
if __name__=='__main__':run(Path(sys.argv[1]),D/'timing')
