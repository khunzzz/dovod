"""Deterministic, read-only reduction of the frozen study. No solver calls."""
from pathlib import Path
from statistics import median as med
from collections import Counter,defaultdict
import csv,io,itertools,json,math,random,sys
import admit, rules
D=Path(__file__).resolve().parent; M=D/'evidence/main'
if not __debug__:raise RuntimeError('assertions required')
def load(p):return json.loads(p.read_bytes())
def rows(p):return list(map(json.loads,(M/p).read_bytes().splitlines()))
def cover(intervals):
    events=sorted((x,i) for a,b in intervals for x,i in [(a,1),(b,-1)])
    last=total=both=count=0
    for t,i in events:
        if count:total+=t-last
        if count==2:both+=t-last
        last=t;count+=i;assert 0<=count<=2
    assert not count
    return total,both

def batch(r):
    js=r['jobs'];pids=r['workers'] or [r['coordinator_pid']];wp=[sorted([x for x in js if x['pid']==pid],key=lambda x:x['start']) for pid in pids]
    checks=[(x['check_start'],x['check_start']+x['check_ns']) for x in js];u,v=cover(checks)
    times=[sum(x['end']-x['start'] for x in a) for a in wp];busy,overlap=cover([(x['start'],x['end']) for x in js])
    assert u+v==sum(x['check_ns'] for x in js) and busy+overlap==sum(times)
    out={k:r[k] for k in ['index','phase','cpus','series','block','position','mode','wall_ns','prepare_ns','start_pool_ns','dispatch_ns','validate_ns','shutdown_ns','peak_kib','coordinator_cpu_ns']}
    return dict(out,correct=sum(x['code']=='ok' for x in js),by_check=sum(rules.on_time(x['code'],x['check_ns'],2) for x in js),by_verified=sum(rules.on_time(x['code'],x['verified_at']-r['start'],60) for x in js),
        cpu_partial_ns=r['coordinator_cpu_ns']+(sum(x['cpu_ns'] for x in js) if r['workers'] else 0),worker_peak_max_kib=max(x['peak_kib'] for x in js) if r['workers'] else None,
        busy_union_ns=busy,busy_overlap_ns=overlap,check_union_ns=u,check_overlap_ns=v,outside_service_ns=r['dispatch_ns']-busy,
        min_tasks=min(map(len,wp)),max_tasks=max(map(len,wp)),service_imbalance=max(times)/min(times),finish_gap_ns=max(a[-1]['end'] for a in wp)-min(a[-1]['end'] for a in wp),
        **{k+'_work_ns':sum(x[k+'_ns'] for x in js) for k in ('setup','build','check','read','release')})

def describe(pairs):
    # Intentionally no pass label. The frozen global decision lives in admission.
    v=[r['direct_two'] for r in pairs];per=[[r['direct_two'] for r in pairs if r['series']==i] for i in range(3)]
    rng=random.Random(606013);b=sorted(med([x for s in rng.choices(per,k=3) for x in rng.choices(s,k=6)]) for _ in range(10000))
    return dict(ratios=v,median=med(v),interval=[b[249],b[9749]],series=list(map(med,per)),order=[med(r['direct_two'] for r in pairs if r['first']==k) for k in ('direct','two')],
         leave_one_out=[med(r['direct_two'] for r in pairs if r['series']!=i) for i in range(3)],middle=[med(r['direct_two'] for r in pairs if r['one_middle']==k) for k in (True,False)],
         delta_ns=med(r['delta_ns'] for r in pairs),relative_time_pct=med(100*(1/x-1) for x in v),wins=sum(x>1 for x in v),ties=v.count(1))

def packets():
    batches=[];cells=[];pairs=[];conditions=[];warm=[];jobs=[]
    for j in range(3):
        for r in rows(f'series-{j}/rows.jsonl'):
            batches.append(batch(r));jobs.extend((r['index'],x) for x in r['jobs'])
        for phase in load(M/f'series-{j}/meta.json')['phases']:
            if phase['phase']=='warm':
                for mode,v in phase['pools'].items():warm.append(dict(series=j,cpus=len(phase['affinity']),mode=mode,start_ns=v['start_ns'],stop_ns=v['stop_ns'],direct_warm_ns=phase['direct_warm_ns']))
    assert len(batches)==216 and len(jobs)==5184
    lookup={(r['phase'],r['cpus'],r['series'],r['block'],r['mode']):r for r in batches};assert len(lookup)==len(batches)
    for ph,n in itertools.product(('cold','warm'),(1,2)):
        group:list[dict]=[]
        for j,k in itertools.product(range(3),range(6)):
            a,b,c=[lookup[ph,n,j,k,m] for m in ('direct','one','two')];x,y,z=[t['wall_ns'] for t in (a,b,c)]
            group.append(dict(phase=ph,cpus=n,series=j,block=k,direct_ns=x,one_ns=y,two_ns=z,first='direct' if a['position']<c['position'] else 'two',one_middle=b['position']==1,direct_two=x/z,delta_ns=x-z,one_direct=y/x,two_one=z/y))
        pairs+=group;info=describe(group);conditions.append(dict(info,phase=ph,cpus=n,one_direct=med(r['one_direct'] for r in group),two_one=med(r['two_one'] for r in group)))
        for mode in ('direct','one','two'):
            a=[r for r in batches if (r['phase'],r['cpus'],r['mode'])==(ph,n,mode)];assert len(a)==18
            indices={r['index'] for r in a};js=[x for i,x in jobs if i in indices];assert len(js)==432
            t=[r['wall_ns'] for r in a];calls=[x['check_ns'] for x in js];q=dict(phase=ph,cpus=n,mode=mode,n=len(a),p95_ns=rules.p95(t),throughput=24e9/med(t),check_p50_ns=med(calls),check_p95_ns=rules.p95(calls))
            for key in list(a[0])[7:]:
                vals=[r[key] for r in a];q[key]=None if vals[0] is None else (sum(vals) if key in ('correct','by_check','by_verified') else med(vals))
            cells.append(q)
    scaling=[]
    for ph in ('cold','warm'):
        for j in [None,0,1,2]:
            a,b=[[r for r in pairs if r['phase']==ph and r['cpus']==n and (j is None or r['series']==j)] for n in [1,2]]
            assert [(r['series'],r['block']) for r in a]==[(r['series'],r['block']) for r in b]
            scaling.append(dict(phase=ph,series=j,ratio_ratio=med(y['direct_two']/x['direct_two'] for x,y in zip(a,b)),two_1_2=med(x['two_ns']/y['two_ns'] for x,y in zip(a,b)),direct_1_2=med(x['direct_ns']/y['direct_ns'] for x,y in zip(a,b))))
    return dict(batches=batches,cells=cells,pairs=pairs,conditions=conditions,descriptive=conditions[1],scaling=scaling,warm=warm)

def structure(ts,truth):
    by=defaultdict(list);out=[];matches=[];slices=[];idx={};groups=defaultdict(list)
    for j in range(3):
        for pos,r in enumerate(rows(f'struct-{j}.jsonl')):by[r['key']].append(dict(r,pos=pos))
    for i,t in enumerate(ts):
        v=by[i];assert len(v)==3 and all(x['code']=='ok' for x in v)
        g=truth[t['id']];k=(t['p'],t['n'],t['law'],g['status']);r=dict(key=i,id=t['id'],p=k[0],n=k[1],law=k[2],status=k[3],shape=t['shape'],seed=t['seed'],solutions=g['count'],terms=sum(map(len,t['eq'])),ok=len(v),by_check=sum(x['check_ns']<=2e9 for x in v),check_ns=med(x['check_ns'] for x in v),total_ns=med(x['total_ns'] for x in v),low_ns=min(x['check_ns'] for x in v),high_ns=max(x['check_ns'] for x in v))
        out.append(r);idx[k,t['seed'],t['shape']]=r
    for (k,seed,sh),a in idx.items():
        if sh!='path':continue
        b=idx[k,seed,'star'];assert a['terms']==b['terms'] and a['solutions']==b['solutions']
        q=dict(p=k[0],n=k[1],law=k[2],status=k[3],seed=seed,path=a['key'],star=b['key'],terms=a['terms'],solutions=a['solutions'],path_ns=a['check_ns'],star_ns=b['check_ns'],check_ratio=a['check_ns']/b['check_ns'],total_ratio=a['total_ns']/b['total_ns'],path_first=sum(x['pos']<y['pos'] for x,y in zip(by[a['key']],by[b['key']])))
        matches.append(q);groups[k].append(q)
    for k,v in sorted(groups.items()):
        assert len(v)==3;z=dict(p=k[0],n=k[1],law=k[2],status=k[3],seeds=len(v))
        for name in ['check','total']:
            u=[r[name+'_ratio'] for r in v];z.update({name+'_median':med(u),name+'_min':min(u),name+'_max':max(u),name+'_above':sum(x>1 for x in u),name+'_below':sum(x<1 for x in u)})
        slices.append(z)
    return dict(structural=out,matches=matches,slices=slices)

def algorithms(ts,truth):
    seq=rows('algorithm.jsonl');pairs=[];cases=[];counts=Counter();details=[]
    for i in range(0,len(seq),2):
        a,b=seq[i:i+2];assert a['key']==b['key'] and a['engine']!=b['engine'];k=a['key'];t=ts[k];g=truth[t['id']];gb,split=sorted([a,b],key=lambda x:x['engine'])
        sig=(t['law'],g['status'],a['engine'],gb['code'],split['code']);counts[sig]+=1
        pairs.append(dict(key=k,id=t['id'],law=t['law'],status=g['status'],first=a['engine'],gb=gb['code'],split=split['code']))
        for r in (a,b):
            ans=r.get('answer',{});stats=dict(s.split(' = ',1) for s in ans.get('stats',[]) if ' = ' in s)
            cases.append(dict(key=k,index=r['index'],engine=r['engine'],id=t['id'],law=t['law'],status=g['status'],code=r['code'],by_check=r['by_check'],by_wall=r['by_wall'],returncode=r['returncode'],check_ns=ans.get('check_ns'),wall_ns=r['wall_ns'],ff_ms=stats.get('theory::ff::checkTime'),ff_reductions=stats.get('theory::ff::num_reductions'),ff_props=stats.get('theory::ff::propagations'),simplified=stats.get('preprocessing::passes::NonClausalSimp::NumConstantProps')))
        if split['code']=='wrong':
            def residues(x):return [sum(c*math.prod(x[j] for j in indices) for c,*indices in eq)%t['p'] for eq in t['eq']]
            v=g['witness'];w=gb['answer']['model'];assert not any(residues(v)+residues(w))
            details.append(dict(key=k,id=t['id'],p=t['p'],index=split['index'],expected=g['status'],reported=split['answer']['status'],count=g['count'],witness=v,gb=w,witness_residues=residues(v),gb_residues=residues(w)))
    return dict(algorithm=[dict(law=k[0],status=k[1],first=k[2],gb=k[3],split=k[4],n=n) for k,n in sorted(counts.items())],algorithm_pairs=pairs,diagnostics=cases,disagreements=details)

def summarize():
    gate=admit.full(M);assert not gate['errors'] and not gate['missing']
    ts=load(D/'data/tasks.json')['structure'];truth=load(D/'data/truth.json')
    return dict(admission=gate,**packets(),**structure(ts,truth),**algorithms(ts,truth))

def export(out):
    data=summarize();out.mkdir(exist_ok=False)
    for k,v in data.items():
        if k in ['admission','descriptive','conditions','disagreements']:
            (out/(k+'.json')).write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False)+'\n');continue
        with (out/(k+'.csv')).open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=v[0].keys(),lineterminator='\n');w.writeheader();w.writerows(v)
    return data['admission']['status']
if __name__=='__main__':print('admission:',export(Path(sys.argv[1])))
