"""Measure batches of private synthetic systems using the same C interface.
The module does not load any study data or solver at import time.
"""
from pathlib import Path
from time import perf_counter_ns as now,process_time_ns as cpu
from multiprocessing.connection import wait
import os,sys,json,multiprocessing as mp,resource,hashlib
import native
import mmap
from systems import valid
D=Path(__file__).resolve().parent

class Trace:
    """Shared file-backed slots; commit marker last; retain on interruption."""
    width=8192
    def __init__(self,path,n):self.path=path;self.n=n
    def __enter__(self):
        with self.path.open('x+b') as f:
            f.truncate(self.width*self.n);self.buf=mmap.mmap(f.fileno(),0)
        self.buf[:]=bytes(len(self.buf));return self
    def __exit__(self,*args):self.buf.close()
    def mark(self,k,phase,row=None):
        if not 0<=k<self.n:raise ValueError('key')
        off=self.width*k
        if row is not None:
            b=json.dumps(row,separators=(',',':')).encode()+b'\n'
            if len(b)>=self.width//2-1:raise ValueError('trace overflow')
            a=off+(1 if phase==2 else self.width//2);self.buf[a:a+len(b)]=b
        self.buf[off]=phase

def recover(path,n):
    b=path.read_bytes();size=Trace.width;assert len(b)==size*n;out=[]
    for i in range(n):
        slot=b[i*size:(i+1)*size];status=slot[0]
        if not status:out.append(None);continue
        r={'state':{1:'issued',2:'received',3:'judged'}[status]}
        if status>1:r['result']=json.loads(slot[(1 if status==2 else size//2):].split(b'\n',1)[0])
        out.append(r)
    return out

def pin():
    for name,h in json.loads((D/'evidence/runtime.json').read_bytes()).items():
        if name.endswith('.zip'):continue
        if hashlib.sha256((D/name).read_bytes()).hexdigest()!=h:raise ValueError(name)

def probe(a):return {'p':5,'n':1,'eq':[[[1,0,0],[-a]]]}
def aff():return sorted(os.sched_getaffinity(0))
def threads():return len(os.listdir('/proc/self/task'))
def peak():return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss

def judge(t,truth,res):
    status=res['status']
    if status.startswith('unknown'):return 'timeout' if 'TIMEOUT' in status else 'unknown'
    if status!=truth:return 'wrong'
    if status=='sat':return 'ok' if valid(t,res['model']) else 'invalid_model'
    return 'ok' if status=='unsat' and res['model'] is None else 'invalid_status'

def complete(rows,order):
    return len(rows)==len(order)==len(set(order)) and sorted(x['key'] for x in rows)==sorted(order) and all(x['code']=='ok' for x in rows)

def service(key,t,engine='gb',limit=2000,stats=False):
    pid=os.getpid();a=aff();nt=threads();c=cpu();start=now()
    result=native.solve(t,engine,limit,stats)
    end=now();duration=cpu()-c
    return dict(result,key=key,pid=pid,affinity=a,thread_bounds=[nt,threads()],start=start,end=end,cpu_ns=duration,peak_kib=peak())

def init(warm):
    native.api();meta=dict(pid=os.getpid(),affinity=aff(),threads=threads(),warmup=None)
    if warm:
        v=service(-1,probe(4));v['code']=judge(probe(4),'sat',v)
        if v['code']!='ok':raise RuntimeError('warmup')
        meta['warmup']=v
    return meta

def child(pipe,warm):
    try:
        pipe.send(init(warm))
        while True:
            v=pipe.recv()
            if v is None:return
            k,t=v;pipe.send(service(k,t))
    except (BrokenPipeError,EOFError):pass
    finally:pipe.close()

class Team:
    def __init__(self,n):
        if n not in (1,2):raise ValueError('worker count')
        self.n=n;self.procs=[];self.conns=[];self.meta=[]
    def start(self,warm):
        ctx=mp.get_context('spawn');start=now()
        try:
            for _ in range(self.n):
                a,b=ctx.Pipe();p=ctx.Process(target=child,args=(b,warm));p.start();b.close()
                self.procs.append(p);self.conns.append(a)
            for p,c in zip(self.procs,self.conns):
                if not c.poll(60):raise TimeoutError('startup')
                r=c.recv()
                if r['pid']!=p.pid or r['affinity']!=aff():raise RuntimeError('worker identity/affinity')
                self.meta.append(r)
            self.setup=now()-start;return self
        except BaseException:
            self.close(abort=True);raise
    def close(self,abort=False):
        start=now()
        for p,c in zip(self.procs,self.conns):
            if not abort:
                try:c.send(None)
                except OSError:pass
            c.close()
        for p in self.procs:
            if abort and p.is_alive():p.terminate()
            p.join(3 if abort else 60)
            if p.is_alive():p.kill();p.join(3)
        if not abort and any(p.exitcode!=0 for p in self.procs):raise RuntimeError('bad worker exit')
        return now()-start
    def dispatch(self,tasks,order,rows,trace=None):
        pending={};it=iter(order)
        def send(i):
            k=next(it,None)
            if k is not None:
                if trace:trace.mark(k,1)
                conn=self.conns[i];push=now();conn.send((k,tasks[k]));pending[conn]=(i,k,push)
        for i in range(self.n):send(i)
        while pending:
            active=wait(list(pending),timeout=60)
            if not active:raise TimeoutError('reply')
            for c in active:
                i,k,stamp=pending.pop(c);r=self.conns[i].recv();r.update(sent=stamp,received=now())
                if r['key']!=k or r['pid']!=self.procs[i].pid:raise ValueError('response mismatch')
                if trace:trace.mark(k,2,r)
                rows.append(r);send(i)

def measure(raw,truth,order,mode,pool=None,trace=None):
    n={'direct':0,'one':1,'two':2}[mode]
    if pool is not None and pool.n!=n:raise ValueError('wrong pool')
    cold=bool(n and pool is None);rows=[];setup=close=0;pid=os.getpid();a=aff();c=cpu();start=now()
    tasks=json.loads(raw)
    if len(tasks)!=len(truth) or sorted(order)!=list(range(len(tasks))):raise ValueError('input coverage')
    ready=now();prep=ready-start
    if cold:pool=Team(n).start(False);setup=pool.setup
    dispatch=now()
    try:
        if pool is not None:pool.dispatch(tasks,order,rows,trace)
        else:
            for k in order:
                if trace:trace.mark(k,1)
                stamp=now();r=service(k,tasks[k]);r.update(sent=stamp,received=now());rows.append(r)
                if trace:trace.mark(k,2,r)
        barrier=now()
        for r in rows:
            k=r['key'];r['code']=judge(tasks[k],truth[k],r);r['verified_at']=now()
            if trace:trace.mark(k,3,r)
            if r['affinity']!=a:raise ValueError('affinity mismatch')
        rows.sort(key=lambda z:z['key']);ok=complete(rows,order);judged=now()
    except BaseException:
        if cold and pool is not None:pool.close(abort=True)
        raise
    if cold and pool is not None:close=pool.close()
    end=now();coordinator=cpu()-c
    return dict(start=start,end=end,wall_ns=end-start,coordinator_cpu_ns=coordinator,coordinator_pid=pid,peak_kib=peak(),affinity=a,
                prepare_ns=prep,start_pool_ns=setup,dispatch_ns=barrier-dispatch,validate_ns=judged-barrier,shutdown_ns=close,
                workers=[v['pid'] for v in pool.meta] if pool is not None else [],jobs=rows,complete=ok)
