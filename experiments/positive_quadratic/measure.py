"""Paired comparison on a closed set of positive arithmetic identities, Linux."""
import hashlib, json, math, os, random, statistics, subprocess, sys, time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PRIME = 21888242871839275222246405745257275088548364400416034343698204186575808495617
FAMILIES = ('A', 'B', 'control')
MODES = ('base', 'proof')
if not __debug__:
    raise RuntimeError('do not use -O')


def family(key):
    k = key.split('_')[0]
    return k if k in ('A', 'B') else 'control'


def valid(key, factors):
    """Independent coefficient check. ACIR variables x,t,u,y indexed 0..3."""
    group, n = key.split('_')
    a = int(n)
    root = {(1,1): 1, (1,) if group == 'A' else (0,0): -1}
    shift = {(2,): 1, (0,): -1, (1,): -a}
    out = {(3,): 1, (2,2): -1, (0,1): 2*a}
    if group == 'A':
        out[1,] = a*a
    eq = [root, shift, out] if group == 'A' else [out, shift, root]
    residual = Counter({(3,): 1, (0,0): -1 if group == 'A' else -1-a*a})
    for term in factors:
        j, v, c = term['opcode'], term['multiplier_witness'], int(term['coefficient'])
        if type(j) is not int or not 0 <= j < 3 or not 0 < c < PRIME:
            return False
        if v is not None and (type(v) is not int or j != 1 or v not in range(4)):
            return False
        for m, b in eq[j].items():
            residual[tuple(sorted(m + (() if v is None else (v,))))] -= c*b
    return not any(x % PRIME for x in residual.values())


def plan(keys):
    if len(set(keys)) != len(keys):
        raise ValueError('duplicate')
    rng = random.Random(617031)
    orders = {k: rng.sample(list(MODES)*6, 12) for k in sorted(keys)}
    return [dict(block=i, key=k, first=orders[k][i]) for i in range(12)
            for k in rng.sample(sorted(keys), len(keys))]


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def controls():
    source = ROOT/'research_lab/RND-004/evidence/native'
    result = {}
    for p in sorted(source.glob('I*.json')):
        data = json.loads(p.read_bytes())
        assert data['id'] == p.stem and data['status'] == 'ok'
        result[p.stem] = json.dumps({'bytecode': data['variants']['A']['bytecode']}).encode()
    assert len(result) == 60
    return result


def inputs(folder, generator):
    subprocess.run([generator, folder], check=True)
    assert {p.name for p in folder.iterdir()} == {
        f'{k}_{a}.json' for k in 'AB' for a in (1,2,3,5,7,11)}
    for key, b in controls().items():
        (folder/(key+'.json')).open('xb').write(b)
    return sorted(p.stem for p in folder.glob('*.json'))


def schedule(keys):
    for key in keys:
        for mode in ('base','off','proof'):
            yield ['static', -1, key, mode]
    for group in FAMILIES:
        key = next(k for k in keys if family(k) == group)
        for mode in MODES:
            yield ['warmup',-1,key,mode]
    for pair in plan(keys):
        order = MODES if pair['first'] == 'base' else MODES[::-1]
        for mode in order:
            yield ['normal',pair['block'],pair['key'],mode]


def run(folder, old, new, generator):
    folder.mkdir()
    keys = inputs(folder/'inputs', generator)
    binaries = {'base':old,'off':new,'proof':new}
    affinity = sorted(os.sched_getaffinity(0))
    os.sched_setaffinity(0, affinity[:1])
    try:
        env = dict(os.environ)
        env.pop('NOIR_DETERMINISM_LEMMAS',None)
        cfg: dict = dict(base='d05de6d076eb7ab6f5f94d24043c4451e41919b1',
                   cpu=sorted(os.sched_getaffinity(0)),python=sys.version,
                   hashes={n:digest(p) for n,p in [('base',old),('proof',new),('generator',generator)]},
                   source={str(p.relative_to(ROOT)):digest(p) for p in [ROOT/'Cargo.lock', ROOT/'Cargo.toml',
                           *sorted((ROOT/'src').rglob('*.rs')), HERE/'PROTOCOL.md', HERE/'generate.rs', HERE/'measure.py']},
                   inputs={k:digest(folder/'inputs'/(k+'.json')) for k in keys},
                   scheduled=list(schedule(keys)))
        (folder/'plan.json').write_text(json.dumps(cfg,ensure_ascii=False,indent=1)+'\n')
        with (folder/'raw.jsonl').open('x') as stream:
            for phase,block,key,mode in cfg['scheduled']:
                cmd=[binaries[mode],'scan','inputs/'+key+'.json','--targets','returns','--fixed','all-params','--format','json']
                if phase=='static':cmd.append('--no-solve')
                if mode=='proof':cmd.append('--quadratic-proof')
                start=time.perf_counter_ns()
                try:
                    p=subprocess.run(cmd,env=env,cwd=folder,capture_output=True,timeout=10)
                    dt=time.perf_counter_ns()-start
                    data=dict(rc=p.returncode,stdout=p.stdout.decode(),stderr=p.stderr.decode())
                except subprocess.TimeoutExpired as exc:
                    dt=time.perf_counter_ns()-start
                    data=dict(rc='timeout',stdout=(exc.stdout or b'').decode(),stderr=(exc.stderr or b'').decode())
                stream.write(json.dumps([phase,block,key,mode,dt,data],separators=(',',':'))+'\n')
                stream.flush()
    finally:
        os.sched_setaffinity(0, affinity)


def summarize(folder):
    cfg=json.loads((folder/'plan.json').read_bytes())
    keys=sorted(cfg['inputs'])
    assert all(digest(ROOT/k)==v for k,v in cfg['source'].items())
    assert set(keys)==set(controls())|{f'{g}_{a}' for g in 'AB' for a in (1,2,3,5,7,11)}
    for k,v in controls().items():assert (folder/'inputs'/(k+'.json')).read_bytes()==v
    assert all(digest(folder/'inputs'/(k+'.json'))==cfg['inputs'][k] for k in keys)
    seq=list(schedule(keys));assert cfg['scheduled']==seq
    raw=list(map(json.loads,(folder/'raw.jsonl').read_bytes().splitlines()))
    assert [row[:4] for row in raw]==seq
    counts=Counter();times=Counter();fixed={};identities=0;direct=Counter();refine=Counter()
    by_key={}
    for phase,block,key,mode,dt,record in raw:
        assert record['rc']==0 and 0 < dt <= 10**10,(key,mode,record['rc'])
        j=json.loads(record['stdout']);group=family(key)
        assert j['artifact']=='inputs/'+key+'.json' and j['fixed_mode']=='all-params' and j['target_mode']=='returns'
        assert j['schema_version']==(4 if mode=='proof' else 3)
        prog,=j['programs'];circ,=prog['circuits'];target,=circ['targets']
        assert target['category']=='output' and target['status'] in ('unknown','verified')
        if target['decided_by']=='quadratic_proof':
            assert group!='control' and mode=='proof' and target['status']=='verified' and target['witness_index']==3
            assert valid(key,target['quadratic_proof']) and circ['refinement_queries']==0
            identities+=1
        else:assert 'quadratic_proof' not in target
        if phase=='static':
            if mode=='base':fixed[key]=j
            if mode=='off':assert j==fixed[key]
            if mode=='proof' and fixed[key]['summary']['verified']:assert j['summary']['verified']
            assert not circ['refinement_queries'] and target['decided_by']!='solver'
            counts[group,mode]+=int(target['status']=='verified')
        else:
            assert target['status']=='verified' and j['summary']['verified']==1
            if phase=='normal':
                times[group,block,mode]+=dt
                direct[group,mode]+=int(target['decided_by']=='solver')
                refine[group,mode]+=circ['refinement_queries']
                by_key.setdefault((key,block),[]).append((mode,dt))
    results={}
    for g in FAMILIES:
        n=sum(family(k)==g for k in keys)
        pairs=[[times[g,i,m] for m in MODES] for i in range(12)]
        ratio=[a/b for a,b in pairs]
        ordered={m:[v[0][1]/v[1][1] if m=='base' else v[1][1]/v[0][1] for (k,_),v in by_key.items() if family(k)==g and v[0][0]==m] for m in MODES}
        assert all(len(v)==n*6 for v in ordered.values())
        results[g]=dict(n=n,static_verified=[counts[g,m] for m in MODES],
            normal_verified=[12*n,12*n],direct_smt=[direct[g,m] for m in MODES],
            refinement_queries=[refine[g,m] for m in MODES],block_ns=pairs,
            p50_ms=[statistics.median(v)/1e6 for v in zip(*pairs)],p95_ms=[sorted(v)[math.ceil(.95*len(v))-1]/1e6 for v in zip(*pairs)],
            paired_ratio=statistics.median(ratio),wins=sum(a>b for a,b in pairs),
            by_first_individual={k:statistics.median(v) for k,v in ordered.items()})
    return dict(groups=results,process_runs=len(raw),checked_proofs=identities,unchanged_default=len(fixed),
                acceptance=all(counts[k,'proof']>counts[k,'base'] for k in 'AB'))


if __name__=='__main__':
    folder=Path(sys.argv[1]).resolve()
    if len(sys.argv)==5:
        run(folder,*(Path(v).resolve(strict=True) for v in sys.argv[2:]))
    elif len(sys.argv)!=2:
        raise SystemExit('measure.py DIR [BASE NEW GENERATOR]')
    data=summarize(folder)
    if len(sys.argv)==5:(folder/'summary.json').open('x').write(json.dumps(data,indent=2)+'\n')
    else:assert data==json.loads((folder/'summary.json').read_bytes())
    for g,v in data['groups'].items():print(g,{k:x for k,x in v.items() if k!='block_ns'})
    print({k:v for k,v in data.items() if k!='groups'})
