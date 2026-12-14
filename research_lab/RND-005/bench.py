"""Run only the frozen arithmetic workload. Separate CLI modes: schedule and run DEST."""
from pathlib import Path
import os,sys,hashlib,random,json,time,signal,datetime,itertools,contextlib,gc
import identities as m
from team import Team,serial,keys,heaviest,rss,WorkerFailure
if not __debug__:raise RuntimeError('Do not disable assertions')
D=Path(__file__).resolve().parent
ALL=('seq','one','static','p1','p8','p32');SHORT=('seq','one','p8')

def plan():
    rng=random.Random(51905);result=[]
    for phase,size,n,modes in [('warm',k,21,ALL) for k in (60,480,3840)]+[('cold',k,7,SHORT) for k in (60,3840)]+[('cpu1',3840,7,SHORT),('micro',100,21,('seq','split'))]:
        direction=[i%2==0 for i in range(n)];rng.shuffle(direction)
        for block in range(0 if phase=='cold' else -1,n):
            order=list(modes);rng.shuffle(order)
            if block>=0:
                i,j=order.index('seq'),order.index('split' if phase=='micro' else 'p8')
                if (i<j)!=direction[block]:order[i],order[j]=order[j],order[i]
            for pos,mode in enumerate(order):
                result.append(dict(index=len(result),phase=phase,n=size,block=block,position=pos,mode=mode,warmup=block<0))
    return result

def digest(b):return hashlib.sha256(b).hexdigest()
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def fail(*args):raise TimeoutError('wall budget 60 seconds')

def freeze():
    with (D/'schedule.json').open('x') as f:json.dump(plan(),f,indent=1);f.write('\n')
    names=['MISSION.md','DESIGN.md','DESIGN_ADDENDUM.md','schedule.json','data/certificates.json','data/provenance.json','bench.py','team.py','identities.py','test_identities.py','test_team.py','test_protocol.py']
    with (D/'PLAN.sha256').open('x') as f:
        for s in names:f.write(digest((D/s).read_bytes())+'  '+s+'\n')

def validate_plan():
    for line in (D/'PLAN.sha256').read_text().splitlines():
        h,s=line.split('  ',1);assert h==digest((D/s).read_bytes()),s
    assert json.loads((D/'schedule.json').read_bytes())==plan()

def calculate(rows,ref,i,rec,pool):
    n=rec['n'];mode=rec['mode'];stats=[]
    if rec['phase']=='micro':
        target=(True,ref[rows[i]['id']]);out=[]
        for j in range(n):
            if mode=='seq':answer=m.payload(rows[i])
            else:
                answer,s=pool.split(i,full=True)
                if not stats:stats=s
                else:
                    for d,x in zip(stats,s):
                        assert (d['pid'],d['indices'])==(x['pid'],x['indices'])
                        for k in ('blocks','cpu_ns','items'):d[k]+=x[k]
                        d['rss_kib']=max(d['rss_kib'],x['rss_kib'])
            if answer!=target:raise ValueError('micro result')
            out.append(((j,rows[i]['id']),answer))
    else:
        task=keys(rows,n//len(rows))
        if mode=='seq':out=serial(rows,task,ref=ref)
        else:out,stats=pool.batch(task,mode,ref=ref)
    assert len(out)==n
    return out,stats

def observe(rows,ref,i,rec,warm):
    mode=rec['mode'];cold=rec['phase']=='cold' and mode!='seq'
    row=dict(rec,utc=now(),affinity=sorted(os.sched_getaffinity(0)),completed=None,status='started')
    signal.setitimer(signal.ITIMER_REAL,60)
    cpu=time.process_time_ns();start=time.perf_counter_ns()
    try:
        with (Team(rows,1 if mode=='one' else 2) if cold else contextlib.nullcontext(warm)) as pool:
            out,stats=calculate(rows,ref,i,rec,pool)
        dt=time.perf_counter_ns()-start;dc=time.process_time_ns()-cpu
        row.update(status='ok',wall_ns=dt,parent_cpu_ns=dc,workers=stats,completed=len(out),parent_rss_kib=rss(),worker_affinity=pool.affinity[:len(stats)] if stats else [])
        # Outside clock: compare the entire canonical output across variants.
        row['digest']=digest(repr(tuple(out)).encode())
    except Exception as exc:
        row.update(status='timeout' if isinstance(exc,TimeoutError) or 'timeout' in str(exc) or 'no reply' in str(exc) else 'failure',error=repr(exc),elapsed_to_error_ns=time.perf_counter_ns()-start)
    finally:signal.setitimer(signal.ITIMER_REAL,0)
    return row

def run(dst):
    validate_plan();dst.mkdir(exist_ok=False);aff=os.sched_getaffinity(0)
    if len(aff)<2:raise RuntimeError('Two logical CPUs required')
    chosen=sorted(aff)[:2];signal.signal(signal.SIGALRM,fail)
    start=time.perf_counter_ns();rows=m.corpus();ref={t['id']:m.lhs(t) for t in rows};i=heaviest(rows)
    assert all(m.reference(t) and m.payload(t)==(True,ref[t['id']]) for t in rows)
    prep=time.perf_counter_ns()-start
    metadata=dict(start=now(),python=sys.version,cpu=chosen,original_affinity=sorted(aff),data_prep_ns=prep,run_id=digest((D/'PLAN.sha256').read_bytes()),micro_id=rows[i]['id'],load_start=os.getloadavg(),gc=gc.isenabled(),hashseed=os.getenv('PYTHONHASHSEED'))
    dest=dst/'run.json';dest.write_text(json.dumps(metadata,indent=2)+'\n');seen={}
    try:
        with (dst/'raw.jsonl').open('x') as stream:
            for (phase,n),series in itertools.groupby(plan(),key=lambda r:(r['phase'],r['n'])):
                os.sched_setaffinity(0,chosen[:1] if phase=='cpu1' else chosen)
                with (contextlib.nullcontext() if phase=='cold' else Team(rows,2)) as warm:
                    for rec in series:
                        row=observe(rows,ref,i,rec,warm)
                        if row['status']=='ok' and seen.setdefault(n,row['digest'])!=row['digest']:row.update(status='failure',error='result mismatch')
                        stream.write(json.dumps(row,separators=(',',':'))+'\n');stream.flush()
                        if row['status']!='ok':raise RuntimeError((rec,row.get('error')))
                print(phase,n,'complete',flush=True)
        metadata['complete']=True
    finally:
        os.sched_setaffinity(0,aff);metadata.update(end=now(),load_end=os.getloadavg(),restored_affinity=sorted(os.sched_getaffinity(0)))
        dest.write_text(json.dumps(metadata,indent=2)+'\n')
if __name__=='__main__':
    if sys.argv[1:]==['schedule']:freeze()
    elif len(sys.argv)==3 and sys.argv[1]=='run':run(Path(sys.argv[2]))
    else:raise SystemExit('bench.py schedule | bench.py run NEW_DIRECTORY')
