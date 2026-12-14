"""Supplementary paired run: same executable; no refinement in either arm."""
from collections import Counter
from statistics import median
import json, os, subprocess, sys, time
from pathlib import Path
from measure import FAMILIES, HERE, digest, family, plan, summarize, valid


def paired(keys):
    order = {}
    seq = []
    for r in plan(keys):
        k, i = r['key'], r['block']
        if i >= 4:
            break
        if i % 2 == 0:
            order[k] = r['first'] == 'proof'
        else:
            order[k] = not order[k]
        for mode in (('proof','off') if order[k] else ('off','proof')):
            seq.append([i, k, mode])
    return seq


def sequence(keys):
    warm = [[-1, next(k for k in keys if family(k)==g), m] for g in FAMILIES for m in ('off','proof')]
    return warm + paired(keys)


def run(d, binary, cfg):
    assert digest(binary)==cfg['hashes']['proof']
    os.sched_setaffinity(0,cfg['cpu'])
    env = dict(os.environ)
    env.pop('NOIR_DETERMINISM_LEMMAS',None)
    with (d/'ablation.jsonl').open('x') as log:
        for i, key, mode in sequence(sorted(cfg['inputs'])):
            cmd=[binary,'scan',f'inputs/{key}.json','--format','json','--targets','returns','--fixed','all-params','--no-refine']
            if mode=='proof':cmd.append('--quadratic-proof')
            start=time.perf_counter_ns()
            try:
                p=subprocess.run(cmd,capture_output=True,timeout=10,cwd=d,env=env)
                dt=time.perf_counter_ns()-start
                record=[i,key,mode,dt,p.returncode,p.stdout.decode(),p.stderr.decode()]
            except subprocess.TimeoutExpired as e:
                record=[i,key,mode,None,'timeout',(e.stdout or b'').decode(),(e.stderr or b'').decode()]
            log.write(json.dumps(record,separators=(',',':'))+'\n');log.flush()


def replay(d,cfg):
    rows=list(map(json.loads,(d/'ablation.jsonl').read_bytes().splitlines()))
    assert [r[:3] for r in rows]==sequence(sorted(cfg['inputs']))
    result={}
    for g in FAMILIES:
        sums=Counter();methods=Counter();issues=[]
        for i,key,mode,ns,rc,out,_ in rows:
            if family(key)!=g:continue
            if rc!=0 or ns is None or not 0<ns<=10**10:
                issues.append([i,key,mode,rc]);continue
            r=json.loads(out)
            assert r['artifact']==f'inputs/{key}.json' and r['schema_version']==(4 if mode=='proof' else 3)
            p,=r['programs'];c,=p['circuits'];t,=c['targets']
            if t['status']!='verified':
                issues.append([i,key,mode,t['status']]);continue
            if t['decided_by']=='quadratic_proof':
                assert g!='control' and mode=='proof' and t['witness_index']==3 and valid(key,t['quadratic_proof'])
            if i>=0:
                sums[i,mode]+=ns
                methods[mode+':'+t['decided_by']]+=1
        z={'issues':issues,'methods':dict(methods)}
        if not issues:
            x,y=[[sums[i,m] for i in range(4)] for m in ('off','proof')]
            z.update(block_ns=list(map(list,zip(x,y))),p50_ms=[median(v)/1e6 for v in [x,y]],ratio=median(a/b for a,b in zip(x,y)),wins=sum(a>b for a,b in zip(x,y)))
        result[g]=z
    return result

if __name__=='__main__':
    d=Path(sys.argv[1]).resolve()
    cfg=json.loads((d/'plan.json').read_bytes());summarize(d)
    if len(sys.argv)==3:run(d,Path(sys.argv[2]).resolve(),cfg)
    a=replay(d,cfg);out=d/'ablation.json'
    if len(sys.argv)==3:out.open('x').write(json.dumps(a,indent=2)+'\n')
    else:assert json.loads(out.read_bytes())==a
    print(a)
