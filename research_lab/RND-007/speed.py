"""Closed workload benchmark. Fresh workers, one task per static half."""
from pathlib import Path
import json,hashlib,sys,os,platform,time,statistics as st,multiprocessing as mp
import nodes as n
from identity import require
D=Path(__file__).resolve().parent
MODES=('C','G','S','P')
ITEMS=n.load()['items']

def order(i):
    # Williams square: balance position and within-block predecessor.
    return tuple(MODES[(i+j)%4] for j in (0,1,3,2))

def expected(reps):return [(i,True) for i in range(12*reps)]
def validate(reply,reps):return len(reply)==12*reps and all(type(x) is int and x==i and v is True for i,(x,v) in enumerate(reply))

def work(m,start,stop):
    start_ns=time.perf_counter_ns();cpu=time.process_time_ns();reply=[]
    for i in range(start,stop):
        args=n.q.prepare(ITEMS[i%12])
        if m=='G':ok=n.q.interp(*args)
        elif m=='S':ok=n.q.interp(*args,nodes=n.POINTS)
        else:ok=n.q.coeff(*args)
        reply.append((i,ok))
    return reply,dict(pid=os.getpid(),start_ns=start_ns,stop_ns=time.perf_counter_ns(),cpu_ns=time.process_time_ns()-cpu,mask=sorted(os.sched_getaffinity(0)),begin=start,end=stop)

def child(pipe,a,b):
    try:pipe.send(work('C',a,b))
    finally:pipe.close()

def once(m,reps):
    require(m in MODES);t=time.perf_counter_ns();cpu=time.process_time_ns()
    if m=='P':
        ctx=mp.get_context('spawn');jobs=[];data=[]
        try:
            for a,b in [(0,6*reps),(6*reps,12*reps)]:
                rd,wr=ctx.Pipe(duplex=False);p=ctx.Process(target=child,args=(wr,a,b));p.start();wr.close();jobs.append((rd,p))
            for rd,p in jobs:
                require(rd.poll(15));data.append(rd.recv());p.join(10);require(p.exitcode==0)
        finally:
            for rd,p in jobs:
                rd.close()
                if p.is_alive():p.kill();p.join()
                p.close()
    else:data=[work(m,0,12*reps)]
    reply=[row for chunk,_ in data for row in chunk];require(validate(reply,reps));end=time.perf_counter_ns()
    return dict(start=t,stop=end,ns=end-t,workers=[stats for _,stats in data],coordinator_cpu_ns=time.process_time_ns()-cpu,reply=reply)

def schedule():
    for mask in (1,2):
        for reps in (1,128):
            for j in range(-1,12):
                for mode in order(j):yield [mask,reps,j,mode]

def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def encode(x):return json.dumps(x,sort_keys=True,separators=(',',':')).encode()
def run(dest):
    dest.mkdir();mask=sorted(os.sched_getaffinity(0));require(len(mask)>=2)
    n.audit(n.load())
    plan:dict=dict(mask=mask,python=sys.version,platform=platform.platform(),items=list(schedule()),source={p:digest(D/p) for p in ('speed.py','nodes.py','identity.py','studies/TIME.md','inputs/bundle.json','test_speed.py')})
    (dest/'plan.json').write_bytes(encode(plan));start=time.perf_counter_ns()
    try:
        with (dest/'raw.jsonl').open('x') as f:
            for job in plan['items']:
                width,reps,i,mode=job;os.sched_setaffinity(0,mask[:width]);require(sorted(os.sched_getaffinity(0))==mask[:width])
                try:
                    v=once(mode,reps);v['reply_sha']=hashlib.sha256(encode(v.pop('reply'))).hexdigest();v.update(job=job,ok=True)
                except BaseException as e:
                    f.write(json.dumps(dict(job=job,ok=False,why=repr(e)))+'\n');f.flush();raise
                f.write(encode(v).decode()+'\n');f.flush()
    finally:os.sched_setaffinity(0,mask)
    print('run seconds',(time.perf_counter_ns()-start)/1e9)

def summary(dest):
    plan=json.loads((dest/'plan.json').read_bytes());rows=list(map(json.loads,(dest/'raw.jsonl').read_bytes().splitlines()))
    require(all(digest(D/k)==h for k,h in plan['source'].items()))
    require(plan['items']==list(schedule())==[x['job'] for x in rows]);timing={};last=0
    for row in rows:
        w,r,i,m=row['job'];require(row['ok'] is True and row['start']>=last and 0<row['ns']==row['stop']-row['start']);last=row['stop']
        require(row['reply_sha']==hashlib.sha256(encode(expected(r))).hexdigest());workers=row['workers'];q=2 if m=='P' else 1
        require(len(workers)==len({x['pid'] for x in workers})==q)
        for j,a in enumerate(workers):
            require(a['mask']==plan['mask'][:w] and row['start']<=a['start_ns']<a['stop_ns']<=row['stop'] and [a['begin'],a['end']]==[12*r*j//q,12*r*(j+1)//q])
        if i>=0:timing[w,r,i,m]=row['ns']
    out=[]
    for w in (1,2):
        for r in (1,128):
            cell:dict=dict(cpus=w,repeats=r,p50_ms={},comparisons={})
            for m in MODES:cell['p50_ms'][m]=st.median(timing[w,r,i,m] for i in range(12))/1e6
            for a,b in ('GS','CP','CS','GC'):
                ratios=[timing[w,r,i,a]/timing[w,r,i,b] for i in range(12)];wins=sum(x>1 for x in ratios);med=st.median(ratios)
                cell['comparisons'][a+b]=dict(ratio=med,wins=wins,passes=med>=1.10 and wins>=10,by_first={m:st.median(x for i,x in enumerate(ratios) if (a if order(i).index(a)<order(i).index(b) else b)==m) for m in (a,b)})
            out.append(cell)
    return dict(records=len(rows),scored=len(timing),cases_per_set=12,cells=out)

if __name__=='__main__':
    if not __debug__:raise RuntimeError('turn off -O')
    dest=Path(sys.argv[2]);
    if sys.argv[1]=='run':run(dest)
    result=summary(dest);target=dest/'summary.json'
    if sys.argv[1]=='run':target.open('x').write(json.dumps(result,indent=2)+'\n')
    else:require(json.loads(target.read_bytes())==result)
    for cell in result['cells']:print(cell['cpus'],cell['repeats'],cell['p50_ms'],[(k,round(d['ratio'],4),d['wins']) for k,d in cell['comparisons'].items()])
