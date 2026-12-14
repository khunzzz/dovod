"""Pinned synthetic experiment. Driver, workers and isolated diagnostic calls."""
from pathlib import Path
import contextlib,datetime,hashlib,itertools,json,os,platform,resource,selectors,signal,subprocess as sp,sys
import meter as m
from meter import now,D
if not __debug__:raise RuntimeError('use python without -O')

def utc():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def digest(b):return hashlib.sha256(b).hexdigest()
def js(data):return json.dumps(data,separators=(',',':'),allow_nan=False)
def bare(t):return {k:t[k] for k in ('p','n','eq')}
def read(k):return json.loads((D/'data'/(k+'.json')).read_bytes())
def append(stream,data):stream.write(js(data)+'\n');stream.flush()
def limited():
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    resource.setrlimit(resource.RLIMIT_AS,(2**30,2**30))

def iso_child():
    limited();t,engine=json.load(sys.stdin);v=m.service(0,t,engine,1500,True)
    v['stats']=[line for line in v['stats'].splitlines() if line.startswith(('theory::ff::','resource::resourceUnitsUsed','resource::steps::inference-id','preprocessing::passes::NonClausalSimp::NumConstantProps'))]
    print(js(v))

def inspect_response(t,truth,out,proc,mask):
    row:dict=dict(code=proc,assessment=None)
    if not out.strip() and proc!='ok':return row
    try:
        v=json.loads(out);row['answer']=v
        row['assessment']=m.judge(t,truth,v)
        if v['affinity']!=mask or not isinstance(v['check_ns'],int):raise ValueError('mask or clock')
        if proc=='ok':row['code']=row['assessment']
    except (ValueError,TypeError,IndexError,KeyError,AttributeError) as exc:
        row['parse_error']=repr(exc)
        if proc=='ok' or 'answer' in row:row['code']='registration_error'
    return row

def text(b):return b.decode('utf-8','replace') if isinstance(b,bytes) else (b or '')

def isolated(t,truth,engine,deadline=6,record=None):
    start=now();row:dict=dict(engine=engine,start=start,affinity=m.aff(),returncode=None)
    try:
        z=sp.run([sys.executable,'-B',str(D/'run6.py'),'iso'],input=js([bare(t),engine]).encode(),capture_output=True,timeout=deadline,cwd=D)
        row.update(returncode=z.returncode,stderr=text(z.stderr),stdout=text(z.stdout),process='error' if z.returncode else 'ok')
    except sp.TimeoutExpired as exc:row.update(process='wall_timeout',stdout=text(exc.stdout),stderr=text(exc.stderr))
    except OSError as exc:row.update(process='launch_error',stdout='',stderr=repr(exc))
    if record:record(row.copy())
    row.update(inspect_response(t,truth,row['stdout'],row['process'],row['affinity']))
    row['wall_ns']=now()-start
    row['by_check']=row['code']=='ok' and row['answer']['check_ns']<=1_500_000_000
    row['by_wall']=row['code']=='ok' and row['wall_ns']<=deadline*1e9
    return row

def quotas():
    root=Path('/sys/fs/cgroup');p=root/Path('/proc/self/cgroup').read_text().strip().split('::')[-1].lstrip('/')
    q=[]
    while p.is_relative_to(root):
        q.append({f.name:f.read_text().strip() for k in ('cpu.max','memory.max','cpuset.cpus.effective','pids.max') if (f:=p/k).exists()});p=p.parent
    return q

def interval_ok(phase,a,b):return 0<=b-a<=(60 if phase=='pair' else 20)*10**9

def pulse(kind,index):print(kind,index,flush=True)

def series(folder,plan,raw,truth,notify=False):
    folder.mkdir();before=m.aff();chosen=before[:2];assert len(chosen)==2
    meta:dict=dict(quotas_in=quotas(),begin=utc(),load_in=os.getloadavg(),host=platform.machine(),initial=before,selected=chosen,pid=os.getpid(),
              python=sys.version,hash_seed=os.getenv('PYTHONHASHSEED'),packet=digest(raw),phases=[],completed=False)
    m.native.api()
    try:
        with (folder/'rows.jsonl').open('x') as stream:
            for (phase,ncpu),group in itertools.groupby(plan,key=lambda x:(x['phase'],x['cpus'])):
                os.sched_setaffinity(0,chosen[:ncpu]);assert m.aff()==chosen[:ncpu]
                rec:dict=dict(phase=phase,affinity=m.aff(),begin=utc(),pools={});meta['phases'].append(rec);pools={}
                try:
                    if phase=='warm':
                        t=now();rec['direct']=m.init(True);rec['direct_warm_ns']=now()-t
                        for mode,n in [('one',1),('two',2)]:
                            team=m.Team(n).start(True);pools[mode]=team
                            rec['pools'][mode]=dict(start_ns=team.setup,processes=team.meta)
                    for spec in group:
                        if m.aff()!=chosen[:ncpu]:raise RuntimeError("affinity drift before")
                        path=folder/('trace-%s.bin'%spec['index'])
                        row=dict(spec,utc=utc())
                        try:
                            with m.Trace(path,len(truth)) as trace:
                                if notify:pulse('start',spec['index'])
                                row.update(m.measure(raw,truth,spec['order'],spec['mode'],pools.get(spec['mode']),trace))
                                if notify:pulse('done',spec['index'])
                                if row["affinity"]!=chosen[:ncpu] or m.aff()!=chosen[:ncpu]:raise RuntimeError("affinity drift after")
                            if row['wall_ns']>60_000_000_000:row.update(complete=False,error='wall_timeout')
                            if m.recover(path,len(truth))!=[dict(state='judged',result=r) for r in row['jobs']]:raise ValueError('trace mismatch')
                        except Exception as exc:
                            row.update(complete=False,error=repr(exc))
                            if path.exists():row['partial']=m.recover(path,len(truth))
                            append(stream,row);raise
                        append(stream,row);path.unlink()
                finally:
                    for mode,team in pools.items():rec['pools'][mode]['stop_ns']=team.close()
                    rec['end']=utc()
        meta['completed']=True
    finally:
        os.sched_setaffinity(0,before);meta.update(quotas_out=quotas(),restored=m.aff(),end=utc(),load_out=os.getloadavg());(folder/'meta.json').write_text(js(meta)+'\n')

def mini(folder):
    tests=[m.probe(i) for i in [4,2,4,2]];plan=[]
    for phase,n,mode in itertools.product(('cold','warm'),(1,2),('direct','one','two')):
        plan.append(dict(series=-1,index=len(plan),phase=phase,cpus=n,mode=mode,order=[0,3,1,2]))
    series(folder,plan,js(tests).encode(),['sat','unsat','sat','unsat'])

def child_run(folder,rep):
    limited();ts=read('tasks')['hold'];ref=read('truth');plan=[r for r in read('schedule') if r['series']==rep]
    series(folder,plan,js(list(map(bare,ts))).encode(),[ref[t['id']]['status'] for t in ts],True)

def struct(folder,rep):
    limited();ts=read('tasks')['structure'];ref=read('truth');order=read('struct_order')[rep];warm=m.init(True)
    (folder/f'struct-{rep}-warm.json').write_text(js(warm)+'\n')
    with (folder/f'struct-{rep}.jsonl').open('x') as f:
        for i in order:
            pulse('start',i);t=ts[i];begin=now();r=m.service(i,bare(t));r['code']=m.judge(t,ref[t['id']]['status'],r);r['total_ns']=now()-begin
            if r['affinity']!=m.aff() or len(m.aff())!=1:raise ValueError('mask')
            pulse('done',i);append(f,r)

def algorithms(folder):
    ts=read('tasks')['structure'];ref=read('truth');order=read('algorithm_order')
    with (folder/'algorithm.jsonl').open('x') as f,(folder/'iso-raw.jsonl').open('x') as trail:
        for pos,(i,engine) in enumerate(order):
            t=ts[i];append(trail,dict(index=pos,key=i,launch=now()))
            r=isolated(t,ref[t['id']]['status'],engine,record=lambda v:append(trail,dict(v,index=pos,key=i)))
            append(f,dict(r,index=pos,key=i))
            if r['code'] in ('launch_error','registration_error') or len(r['affinity'])!=1:raise RuntimeError('H5 registration')

def supervise(folder,phase,rep):
    target=folder/('series-'+str(rep)) if phase=='pair' else folder
    err=folder/(phase+'-'+str(rep)+'.stderr');events=folder/(phase+'-'+str(rep)+'.events')
    with err.open('xb') as log,events.open('x') as trail,selectors.DefaultSelector() as selector:
        p=sp.Popen([sys.executable,'-B',str(D/'run6.py'),phase,str(target),str(rep)],cwd=D,start_new_session=True,stdout=sp.PIPE,stderr=log,bufsize=0)
        assert p.stdout is not None
        selector.register(p.stdout,selectors.EVENT_READ);pending=None;started=0
        try:
            while True:
                budget=(60 if phase=='pair' else 20)
                remaining=20 if pending is None else budget-(now()-started)/1e9
                if remaining<0 or not selector.select(timeout=remaining):raise TimeoutError((phase,rep,pending))
                line=p.stdout.readline()
                if not line:break
                stamp=now();what,key=line.decode().split();append(trail,[what,int(key),stamp])
                if what=='start' and pending is None:pending=int(key);started=stamp
                elif what=='done' and pending==int(key):
                    if not interval_ok(phase,started,stamp):raise TimeoutError((phase,rep,pending))
                    pending=None
                else:raise ValueError('bad heartbeat')
            if p.wait(10)!=0 or pending is not None:raise RuntimeError((phase,rep,p.returncode,pending))
        except BaseException as exc:
            append(trail,['failure',repr(exc),now()])
            with contextlib.suppress(ProcessLookupError):os.killpg(p.pid,signal.SIGKILL)
            p.wait();raise
        finally:p.stdout.close()

def validate_plan():
    m.pin()
    for line in (D/'PLAN.sha256').read_text().splitlines():
        h,key=line.split('  ',1)
        if digest((D/key).read_bytes())!=h:raise ValueError(('plan changed',key))

def execute(folder):
    validate_plan();before=m.aff();assert len(before)>=2 and os.getenv('PYTHONHASHSEED')=='606013';folder.mkdir()
    info=dict(begin=utc(),initial=before,plan=digest((D/'PLAN.sha256').read_bytes()),completed=False)
    try:
        for i in range(3):
            supervise(folder,'pair',i);print('paired',i,'finished',flush=True)
        os.sched_setaffinity(0,before[:1])
        for i in range(3):
            supervise(folder,'struct',i);print('structural',i,'finished',flush=True)
        algorithms(folder);info['completed']=True
    except BaseException as exc:
        info['error']=repr(exc)
        info['partial']={str(p.relative_to(folder)):m.recover(p,len(read('tasks')['hold'])) for p in folder.glob('series-*/trace-*.bin') if p.stat().st_size==m.Trace.width*len(read('tasks')['hold'])}
        raise
    finally:
        os.sched_setaffinity(0,before);info.update(restored=m.aff(),end=utc());(folder/'run.json').write_text(js(info)+'\n')

def mini_data():
    cases=[dict(m.probe(i),id=str(i)) for i in (1,2,3,4)]
    plan=[]
    for rep,phase,n,mode in itertools.product(range(3),['cold','warm'],[1,2],['direct','one','two']):
        plan.append(dict(series=rep,index=len(plan),phase=phase,cpus=n,mode=mode,order=[0,3,1,2]))
    obj=dict(tasks=dict(hold=cases,structure=cases),truth={t['id']:dict(status=('sat' if t['id'] in ('1','4') else 'unsat')) for t in cases},
             schedule=plan,struct_order=[list(range(4)) for _ in range(3)],algorithm_order=list(itertools.product(range(4),['gb','split'])))
    return obj

def standalone_test(folder):
    # Exercise the actual watchdog path without access to the study data directory.
    import shutil,tempfile
    with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
        root=Path(tmp);(root/'data').mkdir();(root/'evidence').mkdir();(root/'tools').symlink_to(D/'tools',target_is_directory=True)
        for f in ('meter.py','run6.py','native.py','systems.py','evidence/runtime.json'):shutil.copyfile(D/f,root/f)
        obj=mini_data()
        for k,v in obj.items():(root/'data'/(k+'.json')).write_text(js(v))
        files=sorted((root/'data').glob('*.json'))+sorted(root.glob('*.py'))
        (root/'PLAN.sha256').write_text(''.join(digest(p.read_bytes())+'  '+str(p.relative_to(root))+'\n' for p in files))
        sp.run([sys.executable,'-B','run6.py','run',str(folder.resolve())],cwd=root,env=dict(os.environ,PYTHONHASHSEED='606013'),check=True,timeout=90)

if __name__=='__main__':
    if sys.argv[1:]==['iso']:iso_child()
    elif len(sys.argv)==4 and sys.argv[1] in ('pair','struct'):
        validate_plan();(child_run if sys.argv[1]=='pair' else struct)(Path(sys.argv[2]),int(sys.argv[3]))
    elif len(sys.argv)==3 and sys.argv[1]=='run':execute(Path(sys.argv[2]).resolve())
    else:raise SystemExit('run6.py run FRESH_DIRECTORY')