"""Feasibility / safety only. No tree inputs. Each invocation is isolated."""
import json,resource,sys,subprocess as sp,time,hashlib
from pathlib import Path
from systems import generate,proof,valid
D=Path(__file__).resolve().parent

def grid():
    for p in [101,65537]:
        for law in ('line','square','sum'):
            for n in ([4,6,8,10] if law=='sum' else [6,8]):
                for sat in [False,True]:
                    for engine in ['gb','split']:yield generate(p,n,'path',law,73109,sat),engine

def trial(t,engine):
    r=dict(id=t['id'],engine=engine,expected=proof(t)['status'],status='started')
    start=time.perf_counter_ns()
    try:
        ps=sp.run([sys.executable,'-B',__file__,'child'],input=json.dumps([t,engine]),text=True,capture_output=True,timeout=6,cwd=D)
        if ps.returncode:r.update(status='error',returncode=ps.returncode,error=ps.stderr[:2000]+ps.stdout[:500])
        else:
            v=json.loads(ps.stdout);r['response']=v
            if v['status'].startswith('unknown'):r['status']='unknown'
            elif v['status']!=r['expected'] or (v['status']=='sat' and not valid(t,v['model'])):r['status']='wrong'
            else:r['status']='ok'
    except sp.TimeoutExpired:r['status']='wall_timeout'
    r['wall_ns']=time.perf_counter_ns()-start
    return r

if __name__=='__main__':
    if sys.argv[1:]==['child']:
        resource.setrlimit(resource.RLIMIT_AS,(2**30,2**30));resource.setrlimit(resource.RLIMIT_CORE,(0,0))
        import native
        t,e=json.load(sys.stdin);r=native.solve(t,e,1500,True)
        stats=r.pop('stats').splitlines();r['stats']=[l for l in stats if l.startswith(('theory::ff::','resource::resourceUnitsUsed','resource::steps::inference-id','preprocessing::passes::NonClausalSimp::NumConstantProps'))]
        print(json.dumps(r))
    elif len(sys.argv)==2:
        with Path(sys.argv[1]).open('x') as f:
            for i,(t,e) in enumerate(grid()):
                d=trial(t,e);f.write(json.dumps(dict(index=i,**d))+'\n');f.flush()
    else:raise SystemExit('pilot.py NEW_JSONL')
