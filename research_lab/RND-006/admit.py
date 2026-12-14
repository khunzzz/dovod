"""Read-only admission of recorded results. Bad or partial evidence cannot earn a timing verdict."""
import itertools,json,sys,math
from pathlib import Path
from statistics import median
import rules,run6,meter as m
if not __debug__:raise RuntimeError('assertions required')

def audit(folder,plan,small=False):
    folder=Path(folder);errors=[];invalid=[];missing=[];batch=[];accounted=[]
    hold=plan['tasks']['hold'];struct=plan['tasks']['structure'];status=lambda t:plan['truth'][t['id']]['status']
    packet=run6.digest(run6.js(list(map(run6.bare,hold))).encode())
    def load(name,lines=False):
        try:
            text=(folder/name).read_text()
            if lines:return [json.loads(x) for x in text.splitlines()]
            return json.loads(text)
        except (OSError,ValueError) as exc:
            errors.append([name,type(exc).__name__]);return [] if lines else {}
    def need(flag,label):
        if not flag:errors.append(label)
    def check(t,r,mask,key,expected=None):
        need(r['affinity']==mask and r['key']==key and r['pid']>0,['identity',key])
        need(r['thread_bounds']==[1,1],['thread_count',key])
        need(r['start']<=r['check_start']<r['check_start']+r['check_ns']<=r['end'] and r['peak_kib']>0 and r['cpu_ns']>0,['time',key])
        need(r['end']-r['start']>=sum(r[k+'_ns'] for k in ('setup','build','check','read','release')),['accounting',key])
        a=m.judge(t,expected or status(t),r)
        if a not in ('ok','timeout','unknown'):invalid.append([t.get('id'),a])
        return a
    def events(name,phase,order):
        seq=load(name,True);states={};limit=0
        for tag,k,z in seq:
            if tag=='failure':errors.append([name,k]);continue
            need(z>=limit,[name,'clock']);limit=z
            if tag=='start':states[k]=[z]
            elif tag=='done' and k in states:
                need(run6.interval_ok(phase,states[k][0],z),[name,'deadline',k]);states[k].append(z)
        need([(x[0],x[1]) for x in seq]==[(tag,k) for k in order for tag in ('start','done')],[name,'events'])
        return states
    def absent(name,order,recorded,ev):
        for k in order:
            if k not in recorded:
                state=['not_started','started_without_record','done_without_record'][min(2,len(ev.get(k,[])))]
                missing.append(dict(file=name,index=k,state=state,wall_ns=None,reason='scheduled row absent; inspect event and failure records'))
    def readout():
        root=load('run.json');initial=root.get('initial',[]);need(root.get('completed') is True and len(initial)>=2 and initial==root.get('restored'),'run incomplete or binding lost')
        if not small:need(root.get('plan')==run6.digest((m.D/'PLAN.sha256').read_bytes()),'wrong plan')
        for rep in range(3):
            prefs=f'series-{rep}/';meta=load(prefs+'meta.json');specs=[s for s in plan['schedule'] if s['series']==rep];order=[s['index'] for s in specs];masks=initial[:2]
            ev=events(f'pair-{rep}.events','pair',order);rows=load(prefs+'rows.jsonl',True);batch.extend(rows)
            actual=[r.get('index') for r in rows];need(actual==order,[rep,'order']);absent(prefs,order,actual,ev)
            need(meta.get('completed') is True and meta.get('packet')==packet and meta.get('initial')==meta.get('restored')==initial and meta.get('selected')==masks and meta.get('hash_seed')=='606013',[rep,'meta'])
            if not meta.get('completed'):continue
            need(meta['quotas_in']==meta['quotas_out'],[rep,'quota change'])
            phases=meta['phases'];need([(r['phase'],r['affinity']) for r in phases]==[(a,masks[:b]) for (a,b),_ in itertools.groupby(specs,key=lambda x:(x['phase'],x['cpus']))],[rep,'phase'])
            for stage in phases:
                mask=stage['affinity']
                if stage['phase']!='warm':continue
                for proc in [stage['direct']]+[p for pool in stage['pools'].values() for p in pool['processes']]:
                    w=proc['warmup'];need(proc['pid']==w['pid'] and proc['affinity']==mask and check(m.probe(4),w,mask,-1,'sat')=='ok',[rep,'warmup'])
            previous=0
            for r,s in zip(rows,specs):
                i=s['index'];mask=masks[:s['cpus']];mode=s['mode'];n={'one':1,'two':2,'direct':0}[mode]
                need(all(s[k]==r.get(k) for k in s),[i,'schedule'])
                if not r.get('jobs'):errors.append([i,'no jobs']);continue
                need(r['coordinator_pid']==meta['pid'] and r['affinity']==mask and len(set(r['workers']))==len(r['workers'])==n and meta['pid'] not in r['workers'],[i,'binding'])
                cold=s['phase']=='cold' and n>0
                need((r['start_pool_ns']>0)==cold and (r['shutdown_ns']>0)==cold,[i,'setup'])
                if s['phase']=='warm' and n:
                    stage=next(v for v in phases if v['phase']=='warm' and v['affinity']==mask)
                    need([v['pid'] for v in stage['pools'][mode]['processes']]==r['workers'],[i,'pool identity'])
                need(previous<=r['start']<r['end'] and r['wall_ns']==r['end']-r['start'] and rules.on_time('ok',r['wall_ns'],60) and r['peak_kib']>0 and r['coordinator_cpu_ns']>0,[i,'wall'])
                previous=r['end'];need(sum(r[k+'_ns'] for k in ['prepare','start_pool','dispatch','validate','shutdown'])<=r['wall_ns'],[i,'time sum'])
                js=r['jobs'];need(m.complete(js,s['order']) and r['complete'] is True,[i,'coverage']);need([w['key'] for w in sorted(js,key=lambda w:w['sent'])]==s['order'],[i,'issued order'])
                need({w['pid'] for w in js}==set(r['workers'] or [meta['pid']]),[i,'participation'])
                for w in js:
                    k=w['key'];need(check(hold[k],w,mask,k)==w['code'],[i,k,'code']);need(r['start']<=w['sent']<=w['start']<=w['end']<=w['received']<=w['verified_at']<=r['end'],[i,k,'chronology'])
        for rep,order in enumerate(plan['struct_order']):
            name=f'struct-{rep}.jsonl';ev=events(f'struct-{rep}.events','struct',order);rows=load(name,True);mask=initial[:1]
            warm=load(f'struct-{rep}-warm.json')
            if warm:need(check(m.probe(4),warm['warmup'],mask,-1,'sat')=='ok',[rep,'struct warmup'])
            actual=[r['key'] for r in rows];need(actual==order,[rep,'struct order']);absent(name,order,actual,ev)
            for k,r in zip(order,rows):
                need(check(struct[k],r,mask,k)==r['code'] and r['end']-r['start']<=r['total_ns']<=20*10**9 and r['pid']==warm.get('pid'),[rep,k,'struct'])
        rows=load('algorithm.jsonl',True);tr=load('iso-raw.jsonl',True);indices=list(range(len(plan['algorithm_order'])))
        need([r['index'] for r in rows]==indices and len(tr)==2*len(indices),'algorithm coverage')
        absent('algorithm.jsonl',indices,{r['index'] for r in rows},{r['index']:([0] if 'launch' in r else [0,1]) for r in tr})
        for i,(r,(k,engine)) in enumerate(zip(rows,plan['algorithm_order'])):
            t=struct[k];proc=r['process'];mask=initial[:1];assessment=run6.inspect_response(t,status(t),r['stdout'],proc,mask)
            if assessment['assessment'] in ('wrong','invalid_status','invalid_model'):invalid.append([i,engine,'algorithm'])
            need(proc in ('ok','error','wall_timeout') and (proc=='ok')==(r['returncode']==0) and (proc=='wall_timeout')==(r['returncode'] is None),[i,'process'])
            need(r['key']==k and r['engine']==engine and r['affinity']==mask and r['wall_ns']>0,[i,'H5'])
            need(r['code']!='registration_error' and all(r.get(key)==v for key,v in assessment.items()),[i,'assessment'])
            if 'answer' in assessment:check(t,assessment['answer'],mask,0)
            need(r['by_wall']==rules.on_time(r['code'],r['wall_ns'],6) and r['by_check']==rules.on_time(r['code'],assessment.get('answer',{}).get('check_ns'),1.5),[i,'deadlines'])
            if 2*i+1<len(tr):
                a,b=tr[2*i:2*i+2];need(a['index']==i and a['key']==k and a['launch']<=r['start'] and all(r.get(x)==v for x,v in b.items()),[i,'raw'])
        accounted.append(True)
    try:readout()
    except (KeyError,TypeError,ValueError,IndexError,AssertionError,StopIteration,OSError) as e:errors.append(['invalid journal',repr(e)])
    if small:state='invalid' if invalid else ('incomplete' if errors or missing or not accounted else 'eligible')
    else:state=rules.classification(batch,bool(accounted) and not errors and not missing,bool(invalid))
    result=dict(status=state,errors=errors,invalid=invalid,missing=missing)
    if not small:
        pairs=[]
        if state=='eligible':
            group={(r['series'],r['block'],r['mode']):r for r in batch if r['phase']=='cold' and r['cpus']==2}
            for j,k in itertools.product(range(3),range(6)):
                a=group[j,k,'direct'];b=group[j,k,'two'];pairs.append((j,k,a['position']<b['position'],a['wall_ns'],b['wall_ns']))
        result['primary']=rules.primary(pairs,state=='eligible')
    return result

def full(folder):return audit(folder,{k:run6.read(k) for k in ('tasks','truth','schedule','struct_order','algorithm_order')})
if __name__=='__main__':
    report=full(Path(sys.argv[1]));print(json.dumps(report,indent=2));sys.exit(0 if report['status']=='eligible' else 1)
