"""Fixed-data arithmetic replay. Two dedicated pipes, one pending chunk per worker.
No code, external tools, file names, or callable tasks are accepted by workers.
"""
import os,time,resource,multiprocessing as mp
from multiprocessing.connection import wait
from identities import check,confirm,first,second,join,payload,combine
if not __debug__:raise RuntimeError('Checks require assertions')

class WorkerFailure(RuntimeError):pass

def keys(rows,copies):return [(i,r['id']) for i in range(copies) for r in rows]

def weight(t):return len(t['A'])*sum(map(bool,t['M']))+len(t['Q'])*(1+sum(map(bool,t['P'])))

def heaviest(rows):return min(range(len(rows)),key=lambda i:(-weight(rows[i]),rows[i]['id']))

def serial(rows,tasks,empty=False,ref=None):
    index={t['id']:t for t in rows}
    f=check if ref is None else payload
    return confirm(tasks,[(k,True if empty else f(index[k[1]])) for k in tasks],ref)

def rss():return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss

def worker(conn,rows):
    try:
        index={row['id']:row for row in rows}
        conn.send((os.getpid(),sorted(os.sched_getaffinity(0))))
        while True:
            packet=conn.recv()
            if packet is None:break
            tag,chunk,fail_at=packet
            try:
                start=time.process_time_ns()
                if tag in ('left','right'):
                    ans=(first if tag=='left' else second)(rows[chunk]);n=1
                elif tag in ('check','empty','payload'):
                    if fail_at is not None and any(k[1]==fail_at for k in chunk):raise RuntimeError('injected worker failure')
                    f=payload if tag=='payload' else check
                    ans=[(k,True if tag=='empty' else f(index[k[1]])) for k in chunk];n=len(chunk)
                else:raise ValueError('unknown task')
                elapsed=time.process_time_ns()-start
                conn.send((True,ans,n,elapsed,rss()))
            except Exception as exc:
                conn.send((False,repr(exc),0,0,0));break
    except (EOFError,BrokenPipeError):pass
    finally:conn.close()

class Team:
    def __init__(self,rows,n):
        if n not in (1,2):raise ValueError('only 1 or 2 workers')
        self.rows=rows;self.n=n;self.procs=[];self.conn=[];self.pids=[];self.affinity=[]
    def __enter__(self):
        ctx=mp.get_context('spawn')
        try:
            for _ in range(self.n):
                a,b=ctx.Pipe();p=ctx.Process(target=worker,args=(b,self.rows))
                p.start();b.close();self.procs.append(p);self.conn.append(a)
            for p,c in zip(self.procs,self.conn):
                if not c.poll(30):raise WorkerFailure('worker startup timeout')
                pid,aff=c.recv()
                if pid!=p.pid or aff!=sorted(os.sched_getaffinity(0)):raise WorkerFailure('worker binding')
                self.pids.append(pid);self.affinity.append(aff)
        except BaseException:
            self.__exit__(True,None,None);raise
        return self
    def __exit__(self,typ,exc,tb):
        for c in self.conn:
            if not typ:
                try:c.send(None)
                except (OSError,EOFError):pass
            c.close()
        for p in self.procs:
            if typ and p.is_alive():p.terminate()
            p.join(5)
            if p.is_alive():p.kill();p.join(5)
        if not typ and any(p.exitcode!=0 for p in self.procs):raise WorkerFailure('worker exit failed')
    def dispatch(self,packets,n):
        if n>self.n:raise WorkerFailure('not enough workers')
        stats=[dict(pid=pid,items=0,blocks=0,cpu_ns=0,rss_kib=0,indices=[]) for pid in self.pids[:n]]
        cursor=iter(enumerate(packets));busy={};out={}
        def push(i):
            task=next(cursor,None)
            if task is not None:
                j,packet=task;self.conn[i].send(packet);busy[self.conn[i]]=(i,j)
        for i in range(n):push(i)
        while busy:
            ready=wait(list(busy),timeout=30)
            if not ready:raise WorkerFailure('no reply within 30 s')
            for c in ready:
                i,j=busy.pop(c)
                try:ok,ans,items,ns,mem=self.conn[i].recv()
                except (EOFError,OSError) as exc:raise WorkerFailure('incomplete packet') from exc
                if not ok:raise WorkerFailure(ans)
                if j in out:raise WorkerFailure('duplicate block')
                out[j]=ans;d=stats[i];d['indices'].append(j);d['items']+=items;d['blocks']+=1;d['cpu_ns']+=ns;d['rss_kib']=max(d['rss_kib'],mem)
                push(i)
        if len(out)!=len(packets):raise WorkerFailure('missing block')
        return [out[i] for i in range(len(out))],stats
    def batch(self,tasks,mode,fail_at=None,empty=False,ref=None):
        n=1 if mode=='one' else 2
        size={'static':(len(tasks)+1)//2,'p1':1,'p8':8,'one':8,'p32':32}[mode]
        packets=[('empty' if empty else ('check' if ref is None else 'payload'),tasks[i:i+size],fail_at) for i in range(0,len(tasks),size)]
        blocks,stats=self.dispatch(packets,n)
        return confirm(tasks,[item for block in blocks for item in block],ref),stats
    def split(self,i,full=False):
        (a,b),stats=self.dispatch([('left',i,None),('right',i,None)],2)
        return (combine if full else join)(self.rows[i],a,b),stats
