"""Amortized process costs, checking frozen positive A/B claims only."""
import hashlib,itertools,json,multiprocessing as mp,os,platform,resource,statistics as st,sys,time
from pathlib import Path
from speed import work,encode,digest,D,n,require

BATCHES=8
N=1536
SOURCES=['stream.py','test_stream.py','studies/STREAM_PLAN.md','speed.py','identity.py','nodes.py','inputs/bundle.json']
clock=time.perf_counter_ns

def orders():
    perms=list(itertools.permutations(('C','one','two')));return perms+perms[::-1]

def check_chunk(data,start,stop):
    require(len(data)==stop-start and all(type(i)is int and i==j and x is True for j,(i,x) in enumerate(data,start)))

def worker(conn):
    try:
        conn.send(('ready',os.getpid(),sorted(os.sched_getaffinity(0))))
        while True:
            task=conn.recv()
            if task is None:return
            if task=='early':return
            rows,metrics=work('C',*task);metrics['rss_kib']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            conn.send((rows,metrics))
    finally:conn.close()

def receive(conn):
    if not conn.poll(20):raise TimeoutError('no reply in 20s')
    return conn.recv()

def once(mode,batches,size,fail=False):
    require(mode in ('C','one','two') and size%12==0)
    mask=sorted(os.sched_getaffinity(0));start=clock();cnt=2 if mode=='two' else 1;step=size//cnt
    workers=[];items=[];hist=[];ready=[]
    try:
        if mode!='C':
            ctx=mp.get_context('spawn')
            for j in range(cnt):
                a,b=ctx.Pipe();p=ctx.Process(target=worker,args=(b,));p.start();b.close();workers.append((a,p))
            for conn,p in workers:
                signal,pid,childmask=receive(conn);require(signal=='ready' and pid==p.pid and mask==childmask);ready.append(pid)
        else:ready=[os.getpid()]
        begin=clock()
        for i in range(batches):
            jobs=[(i*size+j*step,i*size+(j+1)*step) for j in range(cnt)]
            for j,(conn,p) in enumerate(workers):conn.send('early' if fail and not i and not j else jobs[j])
            for j,(a,b) in enumerate(jobs):
                if workers:reply,log=receive(workers[j][0])
                else:
                    reply,log=work('C',a,b);log['rss_kib']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                check_chunk(reply,a,b);require(log['pid']==ready[j] and log['mask']==mask and log['begin']==a and log['end']==b)
                items.extend(reply);hist.append(log)
        check_chunk(items,0,batches*size)
        fingerprint=hashlib.sha256(encode(items)).hexdigest();done=clock()
        for conn,p in workers:conn.send(None)
        for conn,p in workers:p.join(20);require(p.exitcode==0)
    finally:
        for conn,p in workers:
            conn.close()
            if p.is_alive():p.kill();p.join()
            p.close()
    end=clock()
    return dict(start=start,begin=begin,done=done,end=end,mask=mask,ready=ready,work=hist,fingerprint=fingerprint,count=len(items),ok=True)

def schedule():
    return [[w,i,m] for w in (1,2) for i,order in enumerate([('C','one','two')]+orders(),-1) for m in order]

def run(dest):
    dest.mkdir();n.audit(n.load());mask=sorted(os.sched_getaffinity(0));require(len(mask)>=2)
    plan=dict(mask=mask,jobs=schedule(),batches=BATCHES,n=N,system=platform.platform(),python=sys.version,sources={k:digest(D/k) for k in SOURCES})
    (dest/'plan.json').write_bytes(encode(plan));start=clock()
    try:
        with (dest/'raw.jsonl').open('x') as f:
            for w,i,m in schedule():
                os.sched_setaffinity(0,mask[:int(w)])
                try:result=once(m,BATCHES,N);result['job']=[w,i,m]
                except BaseException as e:
                    f.write(json.dumps(dict(job=[w,i,m],ok=False,why=repr(e)))+'\n');f.flush();raise
                f.write(encode(result).decode()+'\n');f.flush()
    finally:os.sched_setaffinity(0,mask)
    print('elapsed',(clock()-start)/1e9)

def summary(dest):
    plan=json.loads((dest/'plan.json').read_bytes());rows=list(map(json.loads,(dest/'raw.jsonl').read_bytes().splitlines()))
    require(plan['jobs']==[r['job'] for r in rows]==schedule() and plan['n']==N and plan['batches']==BATCHES)
    require(plan['sources']=={k:digest(D/k) for k in SOURCES});limit=BATCHES*N
    expected=hashlib.sha256(encode([(i,True) for i in range(limit)])).hexdigest()
    times={};last=0;detail=[]
    for r in rows:
        w,i,m=r['job'];cnt=2 if m=='two' else 1;step=N//cnt
        require(r['ok'] is True and r['count']==limit and r['fingerprint']==expected)
        require(r['mask']==plan['mask'][:w] and len(set(r['ready']))==len(r['ready'])==cnt)
        require(last<=r['start']<=r['begin']<r['done']<=r['end']);last=r['end'];g=r['work'];require(len(g)==cnt*BATCHES)
        prev=r['begin'];overlap=0
        for j,x in enumerate(g):
            require(x['pid']==r['ready'][j%cnt] and x['mask']==r['mask'] and x['cpu_ns']>0 and x['rss_kib']>0)
            require(x['begin']==j*step and x['end']==(j+1)*step and prev<=x['start_ns']<x['stop_ns']<=r['done'])
            if (j+1)%cnt==0:
                batch=g[j+1-cnt:j+1];prev=max(k['stop_ns'] for k in batch)
                if cnt>1:overlap+=max(0,min(k['stop_ns'] for k in batch)-max(k['start_ns'] for k in batch))
        if i<0:continue
        t=r['end']-r['start'];mid=r['done']-r['begin'];times[w,i,m]=dict(full=t,ready=mid,cpu=sum(k['cpu_ns'] for k in g),overlap=overlap,extra=t-mid)
    for w in (1,2):
        by_mode={};pairs={}
        for m in ('C','one','two'):
            by_mode[m]={k:st.median(times[w,i,m][k] for i in range(12))/1e6 for k in ('full','ready','extra','overlap','cpu')}
        for mode in ['one','two']:
            for k in ['full','ready']:
                a=[times[w,i,'C'][k]/times[w,i,mode][k] for i in range(12)];win=sum(v>1 for v in a)
                parts=[st.median(v for i,v in enumerate(a) if (orders()[i].index(mode)<orders()[i].index('C'))==first) for first in (False,True)]
                pairs[mode+'_'+k]=dict(median=st.median(a),wins=win,by_order=parts,passes=st.median(a)>=1.10 and win>=10 and min(parts)>1,ratios=a)
        detail.append(dict(cpus=w,milliseconds=by_mode,comparisons=pairs))
    return dict(scheduled=len(rows),scored=len(times),work=len(times)*limit,detail=detail)

if __name__=='__main__':
    dest=Path(sys.argv[2]);f=dest/'summary.json'
    if sys.argv[1]=='run':run(dest)
    data=summary(dest)
    if sys.argv[1]=='run':f.open('x').write(json.dumps(data,indent=2)+'\n')
    else:require(data==json.loads(f.read_bytes()))
    print(data['scheduled'],data['scored'],data['work'])
    for group in data['detail']:
        print(group['cpus'],group['milliseconds']);print({k:(v['median'],v['wins'],v['by_order'],v['passes']) for k,v in group['comparisons'].items()})
