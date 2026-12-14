"""Complete the interrupted acquisition without replacing a recorded observation."""
import json, os, sys, subprocess, time
from pathlib import Path
from measure import digest, schedule, ROOT, summarize

if not __debug__:
    raise RuntimeError('requires assertions')
folder,base,proof = [Path(p).resolve(strict=True) for p in sys.argv[1:]]
plan=json.loads((folder/'plan.json').read_bytes())
assert all(digest(ROOT/k)==v for k,v in plan['source'].items())
assert all(digest(folder/'inputs'/(k+'.json'))==v for k,v in plan['inputs'].items())
assert all(digest(p)==plan['hashes'][k] for k,p in [('base',base),('proof',proof)])
seq=list(schedule(sorted(plan['inputs'])))
assert seq==plan['scheduled']
raw=folder/'raw.jsonl'
entries=list(map(json.loads,raw.read_bytes().splitlines()))
n=len(entries)
assert n==1627 and seq[n]==['normal',9,'B_5','base']
assert [e[:4] for e in entries]==seq[:n] and raw.read_bytes().endswith(b'\n')
log=dict(reason='external command deadline 400s, not a per-case verdict',prefix_rows=n,prefix_hash=digest(raw),first_unrecorded=seq[n],incomplete_pair=seq[n-1:n+1],note='First unrecorded process may have started before interruption. No prior results replaced.')
(folder/'interruption.json').open('x').write(json.dumps(log,indent=2)+'\n')
os.sched_setaffinity(0,plan['cpu']);env=dict(os.environ);env.pop('NOIR_DETERMINISM_LEMMAS',None)
with raw.open('a') as stream:
    for phase,block,key,mode in seq[n:]:
        assert phase=='normal' and mode in ('base','proof')
        cmd=[base if mode=='base' else proof,'scan','inputs/'+key+'.json','--targets','returns','--fixed','all-params','--format','json']
        if mode=='proof':cmd.append('--quadratic-proof')
        start=time.perf_counter_ns()
        try:
            p=subprocess.run(cmd,env=env,cwd=folder,capture_output=True,timeout=10)
            dt=time.perf_counter_ns()-start
            data=dict(rc=p.returncode,stdout=p.stdout.decode(),stderr=p.stderr.decode())
        except subprocess.TimeoutExpired as exc:
            dt=time.perf_counter_ns()-start
            data=dict(rc='timeout',stdout=(exc.stdout or b'').decode(),stderr=(exc.stderr or b'').decode())
        stream.write(json.dumps([phase,block,key,mode,dt,data],separators=(',',':'))+'\n');stream.flush()
result=summarize(folder)
(folder/'summary.json').open('x').write(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=1))
