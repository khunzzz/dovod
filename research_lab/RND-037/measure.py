"""Measurement on the pinned built-in data only; no scan, VM or network."""
import argparse
import json
import os
from pathlib import Path
import platform
import subprocess as sp
import sys
from time import perf_counter_ns
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
import cost,independent,native,timing
from cost import need,sha


def schedule(cpus):
    need(len(cpus)==2 and cpus==sorted(set(cpus)) and all(type(i)is int and i>=0 for i in cpus),'cpu mask')
    out=[]
    for phase,block,slot,label in timing.design():
        jobs=int(label[0])
        for arm in label[1:]:
            out.append(dict(index=len(out),phase=phase,block=block,slot=slot,label=label,arm=arm,
                            cpus=cpus[:jobs],args=native.args(arm,jobs)))
    return out


def validate(q,want):
    need(q.returncode==0 and q.stderr==b'' and q.stdout==want,'output mismatch')


def recover(plan,logs,hashes):
    pairs=[]
    for i,(wanted,r) in enumerate(zip(plan,logs,strict=True)):
        expected=dict(wanted,code=0,stderr=sha(b''),stdout=hashes[wanted['arm']],ns=r['ns'])
        need(type(r['ns'])is int and r['ns']>0 and json.dumps(r,sort_keys=True)==json.dumps(expected,sort_keys=True),'trial mismatch')
        if i%2==0:pairs.append({k:r[k]for k in ('phase','block','slot','label')})
        pairs[-1][r['arm']]=r['ns']
    need(len(pairs)==88 and all('A' in r and 'B' in r for r in pairs),'pairs')
    return pairs


def freeze(cpus):
    prev=cost.data()['build.json'];build=json.loads((D/'build.json').read_bytes())
    expected=native.expected();need(expected['B']==(D/'reuse.json').read_bytes(),'archive view')
    pins={k:sha((D/k).read_bytes())for k in ('PLAN.md','inputs.json','build.json','cost.py','native.py','timing.py','measure.py','independent.py','reuse.json','cost.json')}
    return dict(previous=prev['binary'],binary=build['binary'],files=pins,
                hashes={a:sha(b)for a,b in expected.items()},cpus=cpus,plan=schedule(cpus))


def check(design,raw):
    need(design==freeze(design['cpus']),'protocol changed')
    pairs=recover(design['plan'],raw,design['hashes'])
    report=timing.summarize(pairs)
    need(report==independent.from_log(raw,design['cpus'],design['hashes']),'inconsistent statistics')
    return report


def dump(x):return (json.dumps(x,sort_keys=True,separators=(',',':'))+'\n').encode()


def collect(exe,dest):
    allowed=os.sched_getaffinity(0);cpus=sorted(allowed)[:2]
    protocol=freeze(cpus);exe=exe.resolve(strict=True)
    need(sha(exe.read_bytes())==protocol['binary'],'requires pinned release binary')
    need(not dest.resolve().is_relative_to(D.parent),'use a new external folder')
    dest.mkdir(exist_ok=False)
    with (dest/'protocol.json').open('xb')as f:f.write(dump(protocol))
    with (dest/'environment.json').open('xb')as f:
        f.write(dump(dict(system=platform.system(),arch=platform.machine(),python=platform.python_version(),cpus=cpus)))
    expected=native.expected()
    env={'LC_ALL':'C','NO_COLOR':'1'}
    try:
        with (dest/'runs.jsonl').open('xb')as f:
            for row in protocol['plan']:
                mask=set(row['cpus']);cmd=[exe,*row['args']]
                if row['index']%2==0:os.sched_setaffinity(0,mask)
                need(os.sched_getaffinity(0)==mask,'affinity')
                start=perf_counter_ns()
                q=sp.run(cmd,capture_output=True,stdin=sp.DEVNULL,env=env,cwd=dest)
                ns=perf_counter_ns()-start
                record=dict(row,ns=ns,code=q.returncode,stdout=sha(q.stdout),stderr=sha(q.stderr))
                f.write(dump(record));f.flush()
                validate(q,expected[row['arm']]);need(os.sched_getaffinity(0)==mask,'affinity drift')
    finally:os.sched_setaffinity(0,allowed)
    need(sha(exe.read_bytes())==protocol['binary'] and os.sched_getaffinity(0)==allowed,'final state')
    stored=json.loads((dest/'protocol.json').read_bytes())
    need(stored==protocol,'protocol readback')
    raw=[json.loads(line) for line in (dest/'runs.jsonl').read_bytes().splitlines()]
    stats=check(stored,raw)
    with (dest/'result.json').open('xb')as f:f.write(dump(stats))
    return stats


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('executable',type=Path);p.add_argument('new_folder',type=Path)
    args=p.parse_args();print(collect(args.executable,args.new_folder))
