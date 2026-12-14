"""Paired analysis of the completed protocol. Refuse incomplete input rather than score failures."""
from pathlib import Path
import math,json,csv,io,random,sys
from statistics import median
from bench import digest,validate_plan
from identities import corpus,lhs,reference
if not __debug__:raise RuntimeError('Use Python without -O')
D=Path(__file__).resolve().parent

def read(d):
    return [json.loads(s) for s in (d/'raw.jsonl').read_text().splitlines()],json.loads((d/'run.json').read_bytes())

def expectations():
    rows=corpus();assert all(reference(t) for t in rows)
    result={}
    for n in (60,480,3840,100):
        seq=rows if n!=100 else [next(t for t in rows if t['id']=='I_7_sym_16')]
        data=tuple(((i,t['id']),(True,lhs(t))) for i in range(n//len(seq)) for t in seq)
        result[n]=digest(repr(data).encode())
    return result
EXPECTED=expectations()

def validate(full,meta):
    plan=json.loads((D/'schedule.json').read_bytes());assert len(full)==len(plan)==506
    assert meta['complete'] and meta['micro_id']=='I_7_sym_16' and meta['original_affinity']==meta['restored_affinity']
    assert meta['run_id']==digest((D/'PLAN.sha256').read_bytes()) and len(meta['cpu'])==2
    for r,s in zip(full,plan):
        assert all(r[k]==v for k,v in s.items()) and r['status']=='ok' and r['wall_ns']>0
        n=r['n'];mode=r['mode'];a=meta['cpu'][:1] if r['phase']=='cpu1' else meta['cpu']
        assert r['completed']==n and r['digest']==EXPECTED[n] and r['affinity']==a
        workers=r['workers'];size=0 if mode=='seq' else 1 if mode=='one' else 2
        assert len(workers)==len({w['pid'] for w in workers})==size and r['worker_affinity']==[a]*size
        assert r['parent_cpu_ns']>=0 and r['parent_rss_kib']>0
        if not workers:continue
        assert all(w['cpu_ns']>=0 and w['rss_kib']>0 for w in workers)
        if mode=='split':
            assert all(w['indices']==[i] and w['blocks']==w['items']==100 for i,w in enumerate(workers));continue
        b={'static':n//2,'one':8,'p1':1,'p8':8,'p32':32}[mode]
        assert sorted(j for w in workers for j in w['indices'])==list(range(math.ceil(n/b)))
        for i,w in enumerate(workers):
            assert len(w['indices'])==w['blocks'] and w['items']==sum(min(b,n-b*j) for j in w['indices'])
            if mode=='static':assert w['indices']==[i]
    used=[r for r in full if not r['warmup']]
    assert len(used)==483 and sum(r['completed'] for r in used)==718620
    return used

def p95(a):return sorted(a)[math.ceil(.95*len(a))-1]

def interval(a):
    rng=random.Random(51906);v=sorted(median(rng.choices(a,k=len(a))) for _ in range(10000))
    return [v[249],v[9749]]

def statistics(seq,x):
    assert len(seq)==len(x)>0
    return dict(speedup=median([a/b for a,b in zip(seq,x)]),paired_delta_ms=median([a-b for a,b in zip(seq,x)])/1e6,wins=sum(a>b for a,b in zip(seq,x)),ties=sum(a==b for a,b in zip(seq,x)))

def summarize(rows):
    out=[];pairs=[];bootstrap={}
    for phase,n in dict.fromkeys((t['phase'],t['n']) for t in rows):
        sub=[r for r in rows if (r['phase'],r['n'])==(phase,n)]
        group={m:sorted((r for r in sub if r['mode']==m),key=lambda r:r['block']) for m in sorted({t['mode'] for t in sub})}
        base=group['seq'];seq=[t['wall_ns'] for t in base]
        for mode,lines in group.items():
            assert [t['block'] for t in lines]==[t['block'] for t in base]
            x=[t['wall_ns'] for t in lines];parallel=max(1,len(lines[0]['workers']));a=statistics(seq,x)
            data=dict(phase=phase,n=n,mode=mode,reps=len(x),p50_ms=median(x)/1e6,p95_ms=p95(x)/1e6,rate_s=n*1e9/median(x),**a)
            data.update(efficiency=a['speedup']/parallel,parent_cpu_ms=median(t['parent_cpu_ns'] for t in lines)/1e6,workers_kernel_ms=median(sum(w['cpu_ns'] for w in t['workers']) for t in lines)/1e6,parent_peak_kib=max(t['parent_rss_kib'] for t in lines),worker_peak_kib=max((w['rss_kib'] for t in lines for w in t['workers']),default=None))
            if mode!='seq':
                ratio=[a/b for a,b in zip(seq,x)];first=[t['position']<u['position'] for t,u in zip(base,lines)]
                for t,u,s,before in zip(base,lines,ratio,first):pairs.append(dict(phase=phase,n=n,mode=mode,block=t['block'],seq_first=before,seq_ns=t['wall_ns'],other_ns=u['wall_ns'],speedup=s))
                if (phase,n,mode)==('warm',60,'p8'):
                    bootstrap=dict(median=median(ratio),interval=interval(ratio),ratios=ratio,first_seven=median(ratio[:7]),last_seven=median(ratio[-7:]))
                    for flag in (True,False):
                        v=[s for s,before in zip(ratio,first) if before==flag];bootstrap['seq_first' if flag else 'p8_first']={'n':len(v),'median':median(v)}
            out.append(data)
    return out,pairs,bootstrap

def render(rows):
    stats,pairs,boot=summarize(rows);products={'primary.json':json.dumps(boot,indent=2,sort_keys=True)+'\n'}
    for name,items in [('summary.csv',stats),('pairs.csv',pairs)]:
        st=io.StringIO();w=csv.DictWriter(st,fieldnames=items[0].keys(),lineterminator='\n');w.writeheader();w.writerows(items);products[name]=st.getvalue()
    return products

if __name__=='__main__':
    validate_plan();root=Path(sys.argv[1]) if len(sys.argv)>1 else D/'evidence/main'
    rows=validate(*read(root));files=render(rows)
    for name,data in files.items():
        if sys.argv[2:]==['--create']:
            with (root/name).open('x') as f:f.write(data)
        else:assert (root/name).read_text()==data,name
    print(len(rows),'valid rows,',len(files),'summaries, primary:',json.loads(files['primary.json'])['interval'])
