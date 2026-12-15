"""Closed post-study control on the 57 previously proven RND-004 A bytecodes."""
import gzip,json,math,os,resource,select,statistics,subprocess as sp,sys,tempfile,time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from closed import HERE,BIN,domain,FLAGS,check,require,sha,pack,clock

MODES=('P1','P2','E1','E2')
SOURCE='94a37781f98f61fd11c7bec4795291c1062b6bf20b2cdbad1f37d10924685e9a'
PY='7fa4af83422024a19e64a80937f6c8094244c3397372a495b348dfbe44a5dd72'
class Metered(sp.Popen):
    kind='P'
    delay_ns=0
    empty=0
    def _try_wait(self,wait_flags):
        # CPython POSIX implementation hook, bound to the recorded subprocess.py.
        result=getattr(super(),'_try_wait')(wait_flags)
        if not result[0]:self.empty+=1
        return result
    def wait(self,timeout=None):
        if timeout is None or self.returncode is not None:return super().wait(timeout)
        start=clock()
        try:
            if self.kind=='P':return super().wait(timeout)
            require(self.kind=='E')
            fd=os.pidfd_open(self.pid)
            try:
                q=select.poll();q.register(fd,select.POLLIN)
                remain=timeout-(clock()-start)/1e9
                event=q.poll(max(0,math.ceil(remain*1000)))
                if not event:raise sp.TimeoutExpired(self.args,timeout)
                require(len(event)==1 and event[0][0]==fd and event[0][1]&select.POLLIN)
                return super().wait(timeout=max(0,timeout-(clock()-start)/1e9))
            finally:os.close(fd)
        finally:self.delay_ns+=clock()-start

def blocks():
    return [(w,i,[MODES[(j+i)%4] for j in (0,1,3,2)]) for i in range(-1,12) for w in ((1,2) if i%2==0 else (2,1))]

def plan():
    return dict(pins={k:sha((HERE/k).read_bytes()) for k in ['waiting.py','test_wait.py','WAIT_PLAN.md','closed.py']},cli=BIN,subprocess=PY,raw=SOURCE,flags=FLAGS,jobs=[[w,i,m] for w,i,order in blocks() for m in order])

def dataset():
    a=HERE/'series/raw.jsonl.gz';require(sha(a.read_bytes())==SOURCE)
    with gzip.open(a,'rb') as f:rows=json.loads(next(f))['rows']
    cases,ids=domain();ref={r['key']:json.loads(r['out']) for r in rows};require(len(rows)==len(ref)==len(cases) and set(ref)==set(cases))
    for k,v in ref.items():check(k,v,cases[k][1])
    return cases,ids,ref

def usage():
    r=resource.getrusage(resource.RUSAGE_CHILDREN)
    return [time.process_time_ns(),round(r.ru_utime*1e9),round(r.ru_stime*1e9)]

def run(d):
    exe=Path(os.environ['POSITIVE_EXE']).resolve(strict=True);require(sha(exe.read_bytes())==BIN and sha(Path(sp.__file__).read_bytes())==PY)
    cases,ids,ref=dataset();mask=sorted(os.sched_getaffinity(0));require(mask[:2]==[0,1]);d.mkdir();(d/'plan.json').write_bytes(pack(plan()))
    try:
        with tempfile.TemporaryDirectory() as folder,gzip.open(d/'raw.jsonl.gz','xb') as f:
            env={'HOME':folder,'TMPDIR':folder,'RAYON_NUM_THREADS':'1','NO_COLOR':'1','PATH':os.environ['PATH']}
            for k in ids:(Path(folder)/(k+'.json')).write_bytes(cases[k][0])
            for w,i,mode in plan()['jobs']:
                os.sched_setaffinity(0,mask[:w]);keys=ids[i:]+ids[:i]
                def one(k):
                    r={'k':k,'start':clock(),'mask':sorted(os.sched_getaffinity(0))}
                    try:
                        with Metered([exe,'scan',k+'.json',*FLAGS],cwd=folder,stdout=sp.PIPE,stderr=sp.PIPE,env=env) as p:
                            p.kind=mode[0]
                            try:out,err=p.communicate(timeout=10)
                            except BaseException:
                                p.kill();out,err=p.communicate();r.update(out=out.decode(errors='replace'),err=err.decode(errors='replace'));raise
                            r.update(out=out.decode(),err=err.decode(),rc=p.returncode,wait=p.delay_ns,empty=p.empty)
                            require(p.returncode==0 and not err);v=json.loads(out);check(k,v,cases[k][1]);require(v==ref[k])
                    except Exception as e:r['failure']=repr(e)
                    r['stop']=clock();return r
                u=usage();start=clock()
                if mode[1]=='1':res=list(map(one,keys))
                else:
                    with ThreadPoolExecutor(max_workers=2) as pool:res=list(pool.map(one,keys))
                end=clock();delta=[b-a for a,b in zip(u,usage())]
                f.write(pack(dict(job=[w,i,mode],start=start,end=end,cpu=delta,rows=res))+b'\n');f.flush()
                require(all('failure' not in r for r in res))
    finally:os.sched_setaffinity(0,mask)
    require(sha(exe.read_bytes())==BIN)

def compute(d):
    cases,ids,ref=dataset();require(json.loads((d/'plan.json').read_bytes())==plan());rows={};last=0;count=0
    with gzip.open(d/'raw.jsonl.gz','rb') as f:
        for job,line in zip(plan()['jobs'],f,strict=True):
            x=json.loads(line);w,i,m=job;require(x['job']==job and last<=x['start']<x['end']);last=x['end'];r=x['rows']
            require([a['k'] for a in r]==ids[i:]+ids[:i]);events=[]
            for a in r:
                require('failure' not in a and not a['err'] and a['rc']==0 and json.loads(a['out'])==ref[a['k']])
                require(a['mask']==list(range(w)) and x['start']<=a['start']<a['stop']<=last and 0<a['wait']<=a['stop']-a['start'] and a['empty']>=0)
                events.extend([(a['start'],1),(a['stop'],-1)]);count+=1
            live=peak=0
            for _,q in sorted(events):live+=q;peak=max(peak,live)
            require(peak==int(m[1]) and live==0 and len(x['cpu'])==3 and min(x['cpu'])>=0)
            if i>=0:
                elapsed=last-x['start'];rows[w,i,m]=dict(ms=elapsed/1e6,wait_ms=sum(a['wait'] for a in r)/1e6,missed=sum(a['empty']>0 for a in r),cpu_fraction=sum(x['cpu'])/elapsed,child_ms=sum(x['cpu'][1:])/1e6,parent_ms=x['cpu'][0]/1e6)
    result={'calls':count,'scored_batches':len(rows),'masks':{}};med=statistics.median
    for w in (1,2):
        def col(m,k):return [rows[w,i,m][k] for i in range(12)]
        totals={m:{k:med(col(m,k)) for k in rows[w,0,m]} for m in MODES}
        for m in MODES:totals[m]['missed_total']=sum(col(m,'missed'))
        pairs={};orders=[o for cpu,i,o in blocks() if cpu==w and i>=0]
        for a,b in [('P1','P2'),('E1','E2'),('P1','E1'),('P2','E2')]:
            ratios=[x/y for x,y in zip(col(a,'ms'),col(b,'ms'))];wins=sum(v>1 for v in ratios)
            parts=[med(t for t,o in zip(ratios,orders) if (o.index(a)<o.index(b))==q) for q in (True,False)]
            pairs[a+b]=dict(ratio=med(ratios),wins=wins,parts=parts,halves=[med(ratios[:6]),med(ratios[6:])],passed=med(ratios)>=1.10 and wins>=10 and min(parts)>1)
        diff=[(a-b)-(c-e) for a,b,c,e in zip(*(col(m,'ms') for m in MODES))];pos=sum(x>0 for x in diff)
        result['masks'][str(w)]=dict(totals=totals,pairs=pairs,diff_ms=med(diff),positive=pos,support=med(diff)>0 and pos>=10 and totals['P1']['missed_total']>0 and totals['P1']['wait_ms']>totals['E1']['wait_ms'])
    return result
if __name__=='__main__':
    action,path=sys.argv[1],Path(sys.argv[2]);require(action in ('run','check'))
    if action=='run':run(path)
    out=compute(path);target=path/'summary.json'
    if action=='run':target.open('x').write(json.dumps(out,indent=2)+'\n')
    else:require(json.loads(target.read_bytes())==out)
    print(json.dumps(out,indent=1))
