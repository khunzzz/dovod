#!/usr/bin/env python3
"""R3: независимый пересчёт единственного закреплённого архива. Только stdlib.
Файлы не извлекаются. Проверки структуры завершаются ошибкой, а неверные
математические ответы учитываются в JSON и блокируют вывод о знаке.
"""
from collections import Counter, defaultdict
from hashlib import sha256
from io import BytesIO
from itertools import product, permutations
from math import isqrt, prod, ceil
from pathlib import Path
from random import Random
from statistics import median
from zipfile import ZipFile
import json

if not __debug__:
    raise RuntimeError('Запускать без -O')

PIN = '4b7de25a34d52b9ebb47320680ecf8e79dab6246480a141d0cee4afa47c8953a'
NS = 10**9
S, B = range(3), range(6)
P, N = (101, 65537), (5, 6)
SEEDS = (12341, 22343, 32347)
SH = ('path','star','blocks')
LAWS = ('line','square','sum')
MODES = ('direct','one','two')
PH = ('cold','warm')
CELLS = list(product(PH,(1,2)))
M = 'evidence/main/'

def digest(b):
    return sha256(b).hexdigest()

def unique(pairs):
    d = dict(pairs)
    assert len(d) == len(pairs)
    return d

def parse(b):
    return json.loads(b, object_pairs_hook=unique)

blob = Path(__file__).with_name('R3-input.zip').read_bytes()
assert digest(blob) == PIN
zipdata = ZipFile(BytesIO(blob))
names = set(zipdata.namelist())
assert len(names) == len(zipdata.infolist()) == 94 and zipdata.testzip() is None
read = zipdata.read

def obj(f):
    return parse(read(f+'.json'))

def lines(f):
    return [parse(x) for x in read(f).splitlines()]

manifest = read('PLAN.sha256')
entries = [x.split('  ') for x in manifest.decode().splitlines()]
assert len(entries) == len({f for h,f in entries}) == 66
assert all(digest(read(f)) == h for h,f in entries)
logs = {'run.json','algorithm.jsonl','iso-raw.jsonl'}
for s in S:
    logs.update(f'{a}-{s}.{b}' for a,b in product(('pair','struct'),('events','stderr')))
    logs.update([f'series-{s}/rows.jsonl',f'series-{s}/meta.json',f'struct-{s}.jsonl',f'struct-{s}-warm.json'])
assert names == {f for h,f in entries} | {'PLAN.sha256'} | {M+f for f in logs}
run = obj(M+'run')
host, runtime = obj('evidence/host'), obj('evidence/runtime')
assert run['plan'] == digest(manifest) and run['completed'] is True and 'error' not in run
initial = run['initial']
assert initial == run['restored'] == host['affinity'] == [0,1]
assert all(runtime['tools/gpl/lib/'+f] == h for f,h in obj('evidence/linkage')['bundled_loaded'].items())
assert runtime['tools/gpl/lib/libcvc5.so.1'].encode() in read('native.py')
result = {'integrity':dict(sha256=PIN, files=len(names),plan_sha256=digest(manifest),
          pinned=len(entries),logs=len(logs),run=run,library_reference=runtime['tools/gpl/lib/libcvc5.so.1'],
          binary_rehashed=False)}

def residuals(t, x):
    assert isinstance(x,list) and len(x)==t['n'] and all(type(a) is int and 0<=a<t['p'] for a in x)
    return [sum(term[0]*prod(x[i] for i in term[1:]) for term in eq)%t['p'] for eq in t['eq']]

def oracle(t):
    # Все уравнения заново раскрываются из треугольных форм, не из метки.
    n,p,law,shape = (t[k] for k in ('n','p','law','shape'))
    assert n in N and p in P and len(t['a'])==len(t['b'])==len(t['rhs'])==n
    assert all(0<v<p for v in t['a'])
    eq = t['eq']
    T = t['target']
    weights = t.get('w',[1]*n)
    assert len(eq)==n+(law!='square') and len(weights)==n and p>2*sum(weights)
    assert t['rhs'][:-1]==[1]*(n-1) and (law=='square' or t['rhs'][-1]==1)
    assert (T is None)==(law=='square')
    control = Counter()
    for i in range(n):
        j = {'path':i-1,'star':0,'blocks':i-1 if i%2 else None,'tree':(i-1)//2}[shape] if i else None
        assert t['par'][i]==j
        u = {():t['b'][i],(i,):1}
        if j is not None:
            u[(j,)] = t['a'][i]
        for ix,v in u.items():
            control[ix] += weights[i]*v
        poly = Counter()
        for ix,v in u.items():
            for iy,w in (u if law!='line' else {():1}).items():
                poly[tuple(sorted(ix+iy))] += v*w
        poly[()] -= t['rhs'][i]
        assert eq[i] == [[v%p,*ix] for ix,v in sorted(poly.items()) if v%p]
    if T is not None:
        control[()] -= T
        assert eq[n] == [[v%p,*ix] for ix,v in sorted(control.items()) if v%p] and len(eq[n])==n+1
    if law=='square':
        assert t['rhs'][-1] in (1,2 if p==101 else 3)
        count = prod(squares[p][v] for v in t['rhs'])
    elif law=='line':
        assert T in (n,n-1)
        count = int(n==T)
    else:
        assert T in (0,1)
        # Полный перебор знаков; обратная функция на булевом кубе
        # при UNSAT интерполируется включением-исключением по подмножествам.
        values = [sum(w*(-1 if mask>>i&1 else 1) for i,w in enumerate(weights))-T for mask in range(1<<n)]
        count = sum(v%p==0 for v in values)
        if not count:
            inv = [pow(v,-1,p) for v in values]
            coeff = [sum((-1)**((i^j).bit_count())*v for j,v in enumerate(inv) if j&i==j)%p for i in range(1<<n)]
            degree = 1+max(i.bit_count() for i,v in enumerate(coeff) if v)
            if law=='weighted':
                assert (degree,coeff[-1]) == (truth[t['id']]['degree'],truth[t['id']]['top'])
            else:
                assert degree == n+1
    label = 'sat' if count else 'unsat'
    ref = truth[t['id']]
    assert (ref['status'],ref['count'])==(label,count)
    if count:
        assert not any(residuals(t,ref['witness']))
    else:
        assert ref['witness'] is None
    return label

squares = {}
for p in P:
    assert all(p%d for d in range(2,isqrt(p)+1))
    squares[p] = Counter(i*i%p for i in range(p))
reg,truth = obj('data/tasks'),obj('data/truth')
hold,struct = reg['hold'],reg['structure']
alltasks = hold+struct
assert len(hold)==24 and len(struct)==216 and len({t['id'] for t in alltasks})==len(alltasks)
assert set(truth)=={t['id'] for t in alltasks} and len({(t['p'],str(t['eq'])) for t in alltasks})==240
labels = {t['id']:oracle(t) for t in alltasks}
profiles = ['11112','11123','11223','111112','111223','112234']
for t,(k,p,bit) in zip(hold,product(B,P,(1,0))):
    w = list(map(int,profiles[k]))
    assert (t['shape'],t['law'],t['w'],t['seed'],t['p'])==('tree','weighted',w,63101+1000*k,p)
    assert t['id']==f"W.{p}.{'-'.join(profiles[k])}.{t['seed']}.{bit}" and (labels[t['id']]=='sat')==bit
for t,key in zip(struct,product(P,N,SH,LAWS,SEEDS,(1,0))):
    assert tuple(t[k] for k in ('p','n','shape','law','seed'))==key[:-1] and 'w' not in t
    assert t['id']=='.'.join(map(str,key)) and (labels[t['id']]=='sat')==key[-1]
pilot_ids = {r['id'] for r in lines('evidence/pilot.jsonl')}
assert len(pilot_ids)==32 and not pilot_ids.intersection(labels) and all('.path.' in x for x in pilot_ids)
packet_hash = digest(json.dumps([{k:t[k] for k in ('p','n','eq')} for t in hold],separators=(',',':')).encode())
result['oracle'] = dict(hold=Counter(labels[t['id']] for t in hold),structure=Counter(labels[t['id']] for t in struct),
                        truth_witnesses=sum(v=='sat' for v in labels.values()),pilot_ids_disjoint=len(pilot_ids),packet_sha256=packet_hash)

# Сверка всей последовательности с семенами, а затем журнала с последовательностью.
schedule = obj('data/schedule')
assert len(schedule)==216
rng = Random(605119)
phase_order = []
for s in S:
    orders = [rng.sample(range(24),24) for _ in B]
    variants = list(permutations(MODES))
    rng.shuffle(variants)
    phases = CELLS.copy()
    rng.shuffle(phases)
    phase_order.append(phases)
    for j,(phase,c) in enumerate(phases):
        for b,pos in product(B,S):
            i = s*72+j*18+3*b+pos
            assert schedule[i]==dict(index=i,series=s,block=b,phase=phase,cpus=c,position=pos,mode=variants[b][pos],order=orders[b])
so,ao = obj('data/struct_order'),obj('data/algorithm_order')
rng = Random(611935)
assert so==[rng.sample(range(216),216) for _ in S]
assert ao==[[i,a] for j,i in enumerate(Random(671522).sample(range(216),216)) for a in (('split','gb') if j%2 else ('gb','split'))]

checks = defaultdict(Counter)
probe = dict(n=1,p=5,eq=[[[1,0,0],[-4]]],id='warm')
labels['warm']='sat'

def service(r,t,k,mask,group):
    assert r['affinity']==mask and r['thread_bounds']==[1,1] and r['key']==k
    assert all(type(r[a]) is int and r[a]>0 for a in ('pid','start','end','check_start','peak_kib','cpu_ns','setup_ns','build_ns','check_ns','read_ns','release_ns'))
    assert r['start']+r['setup_ns']+r['build_ns']<=r['check_start']
    assert r['check_start']+r['check_ns']+r['read_ns']+r['release_ns']<=r['end']
    st = r['status']
    assert st in ('sat','unsat','unknown (TIMEOUT)')
    if st=='sat':
        residual = residuals(t,r['model'])
        checks[group]['equations'] += len(residual)
        assert not any(residual)
    else:
        assert r['model'] is None
    code = 'timeout' if st=='unknown (TIMEOUT)' else 'ok' if st==labels[t['id']] else 'wrong'
    checks[group][st] += 1
    checks[group]['code_'+code] += 1
    if group!='H5':
        assert r['code']==code=='ok'
    return code

pids = set()

def fresh(pid):
    assert pid>0 and pid not in pids
    pids.add(pid)

def warm(proc,mask,group):
    w = proc['warmup']
    assert proc['threads']==1 and proc['affinity']==mask and proc['pid']==w['pid']
    service(w,probe,-1,mask,group)
    return w

watch = defaultdict(list)

def events(tag,s,order):
    name = M+f'{tag}-{s}'
    assert not read(name+'.stderr')
    ev = lines(name+'.events')
    assert [e[:2] for e in ev]==[[a,k] for k in order for a in ('start','done')]
    stamps = [e[2] for e in ev]
    assert stamps==sorted(set(stamps))
    spans = list(zip(stamps[::2], stamps[1::2]))
    assert max(y-x for x,y in spans)<=(60 if tag=='pair' else 20)*NS
    return spans

def observe(tag,span,r,duration):
    a,b = span
    # Метка start надзора — момент чтения канала, не начало локального таймера.
    assert r['end']<=b
    watch[tag].append((b-a,r['start']<a,b-a<duration))

def dist(seq):
    v = sorted(seq)
    return dict(n=len(v),min=v[0],p50=median(v),p95=v[ceil(.95*len(v))-1],max=v[-1])

rows = {}
meta_out = []
prev_end = 0
utc = run['begin']
for s in S:
    base = M+f'series-{s}/'
    m = obj(base+'meta')
    assert utc < m['begin'] < m['end'] < run['end'] and m['completed'] is True
    utc = m['begin']
    assert m['packet']==packet_hash and m['initial']==m['restored']==m['selected']==initial
    assert m['host']==host['arch'] and m['python']==host['python'] and m['hash_seed']=='606013'
    assert m['quotas_in']==m['quotas_out']==host['cgroup_leaf_to_root']
    fresh(m['pid'])
    report: dict = dict(pid=m['pid'],load_in=m['load_in'],load_out=m['load_out'],phases=phase_order[s],warm_ns={})
    meta_out.append(report)
    data = lines(base+'rows.jsonl')
    order = list(range(72*s,72*(s+1)))
    spans = events('pair',s,order)
    assert len(data)==72 and len(m['phases'])==4
    for j,(phase,c) in enumerate(phase_order[s]):
        stage = m['phases'][j]
        mask = initial[:c]
        assert utc<=stage['begin']<stage['end']<=m['end']
        utc = stage['begin']
        assert (stage['phase'],stage['affinity'])==(phase,mask)
        pools = stage['pools']
        if phase=='warm':
            assert set(pools)=={'one','two'} and stage['direct']['pid']==m['pid']
            w = warm(stage['direct'],mask,'packet_warm')
            assert prev_end<=w['start'] and w['end']-w['start']<=stage['direct_warm_ns']
            prev_end=w['end']
            costs = {'direct':stage['direct_warm_ns']}
            for mode in MODES[1:]:
                q = pools[mode]
                assert q['start_ns']>0 and q['stop_ns']>0 and len(q['processes'])==MODES.index(mode)
                costs[mode]=[q['start_ns'],q['stop_ns']]
                ws = [warm(x,mask,'packet_warm') for x in q['processes']]
                for w in ws:
                    fresh(w['pid'])
                assert prev_end<=min(w['start'] for w in ws)
                prev_end=max(w['end'] for w in ws)
                assert prev_end-min(w['start'] for w in ws)<=q['start_ns']
            report['warm_ns'][c]=costs
        else:
            assert not pools and 'direct' not in stage
        for h in range(j*18,j*18+18):
            r = data[h]
            spec = schedule[order[h]]
            mode = spec['mode']
            assert all(r[k]==v for k,v in spec.items()) and utc<=r['utc']<=stage['end']
            utc = r['utc']
            assert r['complete'] is True and 'error' not in r and 'partial' not in r
            assert r['coordinator_pid']==m['pid'] and r['affinity']==mask
            assert len(set(r['workers']))==len(r['workers'])==MODES.index(mode)
            if phase=='cold':
                for pid in r['workers']:
                    fresh(pid)
            elif r['workers']:
                assert r['workers']==[x['pid'] for x in pools[mode]['processes']]
            assert prev_end<=r['start']<r['end'] and 0<r['wall_ns']==r['end']-r['start']<=60*NS
            observe('pair',spans[h],r,r['wall_ns'])
            prev_end=r['end']
            assert r['coordinator_cpu_ns']>0 and r['peak_kib']>0
            a,b,d,e,f = [r[k+'_ns'] for k in ('prepare','start_pool','dispatch','validate','shutdown')]
            assert min(a,d,e)>0 and a+b+d+e+f<=r['wall_ns']
            assert (b>0 and f>0) if phase=='cold' and mode!='direct' else b==f==0
            jobs = r['jobs']
            assert [w['key'] for w in jobs]==list(range(24))
            sent = sorted(jobs,key=lambda w:w['sent'])
            assert [w['key'] for w in sent]==spec['order']
            received = sorted(jobs,key=lambda w:w['received'])
            assert received==sorted(jobs,key=lambda w:w['verified_at'])
            assert {w['pid'] for w in jobs}==set(r['workers'] or [m['pid']])
            if r['workers']:
                assert [w['pid'] for w in sent[:len(r['workers'])]]==r['workers']
            # Существует общее начало dispatch, согласующееся со всеми отметками.
            first,last = sent[0]['sent'],received[-1]['received']
            first_v,last_v = received[0]['verified_at'],received[-1]['verified_at']
            assert max(r['start']+a+b,last-d,last_v-d-e)<=min(first,first_v-d,r['end']-f-e-d)
            free = defaultdict(int)
            for w in sent:
                k = w['key']
                service(w,hold[k],k,mask,'packet')
                assert free[w['pid']]<=w['sent']<=w['start']<w['end']<=w['received']<=w['verified_at']<=r['end']
                free[w['pid']]=w['received']
            rows[phase,c,s,r['block'],mode]=r
        utc = stage['end']
    utc = m['end']
assert len(rows)==216

def overlap(r):
    intervals = sorted((w['check_start'],w['check_start']+w['check_ns']) for w in r['jobs'])
    right = total = 0
    for a,b in intervals:
        total += max(0,min(b,right)-a)
        right = max(right,b)
    return total

cells: dict = {}
for ph,c in CELLS:
    for mode in MODES:
        rr = [rows[ph,c,s,b,mode] for s,b in product(S,B)]
        jobs = [w for r in rr for w in r['jobs']]
        wall = dist(r['wall_ns'] for r in rr)
        def partial(r):
            return r['coordinator_cpu_ns']+(sum(w['cpu_ns'] for w in r['jobs']) if r['workers'] else 0)
        cell = dict(wall_ns=wall,per_second=24*NS/wall['p50'],by_60s=len(jobs),
            by_check_2s=sum(w['check_ns']<=2*NS for w in jobs),partial_cpu_ns=dist(map(partial,rr)),
            coordinator_peak_kib=dist(r['peak_kib'] for r in rr),service_peak_kib=dist(w['peak_kib'] for w in jobs),
            partial_cpu_per_wall=dist(partial(r)/r['wall_ns'] for r in rr),check_overlap_ns=dist(map(overlap,rr)),
            batch_ns={k:dist(r[k+'_ns'] for r in rr) for k in ('prepare','start_pool','dispatch','validate','shutdown')},
            task_ns={k:dist(w[k+'_ns'] for w in jobs) for k in ('setup','build','check','read','release')},
            sent_to_received_ns=dist(w['received']-w['sent'] for w in jobs),
            outside_service_roundtrip_ns=dist(w['received']-w['sent']-w['end']+w['start'] for w in jobs))
        if mode=='two':
            shares = []
            for r in rr:
                loads = [sum(w['end']-w['start'] for w in r['jobs'] if w['pid']==pid) for pid in r['workers']]
                shares.append(max(loads)/sum(loads))
            cell['larger_service_share']=dist(shares)
        cells[f'{ph}{c}.{mode}']=cell
result['packet'] = dict(batches=len(rows),jobs=sum(len(r['jobs']) for r in rows.values()),
    warm_calls=checks['packet_warm']['sat'],series=meta_out,cells=cells,
    correct_by_wall=sum(v['by_60s'] for v in cells.values()),correct_by_check=sum(v['by_check_2s'] for v in cells.values()))

# Парные эффекты: хронометраж без подмены отношением непарных медиан.
def paired(ph,c):
    pairs = []
    for s,b in product(S,B):
        d,o,t = [rows[ph,c,s,b,m] for m in MODES]
        x,y,z = [r['wall_ns'] for r in (d,o,t)]
        pairs.append(dict(series=s,block=b,order=''.join(r['mode'][0] for r in sorted([d,o,t],key=lambda r:r['position'])),
            direct_ns=x,two_ns=z,one_ns=y,r=x/z,delta_ns=x-z,one_direct=y/x,two_one=z/y))
    def sub(pred):
        return dist(v['r'] for v in pairs if pred(v))
    strat = {name:sub(lambda v:fn(v['order'])) for name,fn in {
        'direct_first':lambda a:a.index('d')<a.index('t'),'two_first':lambda a:a.index('t')<a.index('d'),
        'one_between':lambda a:a[1]=='o','adjacent':lambda a:a[1]!='o',
        'one_first':lambda a:a[0]=='o','one_last':lambda a:a[2]=='o'}.items()}
    assert strat['direct_first']['n']==strat['two_first']['n']==9
    return dict(pairs=pairs,median=median(v['r'] for v in pairs),delta_ns=median(v['delta_ns'] for v in pairs),
        wins=sum(v['delta_ns']>0 for v in pairs),ties=sum(v['delta_ns']==0 for v in pairs),
        losses=sum(v['delta_ns']<0 for v in pairs),strata=strat,
        series=[sub(lambda v:v['series']==s)['p50'] for s in S],leave_out=[sub(lambda v:v['series']!=s)['p50'] for s in S],
        one_direct=median(v['one_direct'] for v in pairs),two_one=median(v['two_one'] for v in pairs))

contrasts = {ph+str(c):paired(ph,c) for ph,c in CELLS}
h1 = contrasts['cold2']
rng = Random(606013)
boot = []
for _ in range(10000):
    sample = []
    for s in rng.choices(S,k=3):
        sample.extend(h1['pairs'][s*6+b]['r'] for b in rng.choices(B,k=6))
    boot.append(median(sample))
boot.sort()
h1['bootstrap'] = dict(seed=606013,reps=len(boot),ranks=[250,9750],interval=[boot[249],boot[9749]])
h1['descriptive_only']=True
result['H1']=h1
result['H2']=dict(other_cells={k:v for k,v in contrasts.items() if k!='cold2'},
                 sign_change={c:(contrasts['cold'+str(c)]['median']-1)*(contrasts['warm'+str(c)]['median']-1)<0 for c in (1,2)})
result['H3']={}
for ph in PH:
    ab = list(zip(contrasts[ph+'1']['pairs'],contrasts[ph+'2']['pairs']))
    ratios = {}
    for k in ('r','two_ns','direct_ns'):
        v = [y[k]/x[k] if k=='r' else x[k]/y[k] for x,y in ab]
        ratios[{'r':'r2/r1','two_ns':'two1/two2','direct_ns':'direct1/direct2'}[k]] = [median(v)]+[median(v[6*i:6*i+6]) for i in S]
    ratios['first_two_all_gt_1'] = min(ratios['r2/r1']+ratios['two1/two2'])>1
    result['H3'][ph] = ratios

# H4: порядок, статусы и часы по каждому повтору; сравнение после медиан.
obs = defaultdict(list)
pos = []
reps = []
for s in S:
    base = M+f'struct-{s}'
    pr = obj(base+'-warm')
    fresh(pr['pid'])
    w = warm(pr,[0],'H4_warm')
    assert prev_end<=w['start']
    prev_end = w['end']
    data = lines(base+'.jsonl')
    spans = events('struct',s,so[s])
    assert [r['key'] for r in data]==so[s]
    pos.append({k:i for i,k in enumerate(so[s])})
    earliest_finish = prev_end
    for r,span in zip(data,spans):
        k = r['key']
        assert r['pid']==pr['pid'] and prev_end<=r['start']
        service(r,struct[k],k,[0],'H4')
        assert r['end']-r['start']<=r['total_ns']<=20*NS
        # total_ns не имеет абсолютных границ: проверка существования
        # неперекрывающихся окон вокруг service до получения done.
        begin_min=max(earliest_finish,r['end']-r['total_ns'])
        earliest_finish=begin_min+r['total_ns']
        assert begin_min<=r['start'] and earliest_finish<=span[1]
        observe('struct',span,r,r['total_ns'])
        prev_end=r['end']
        obs[k].append(r)
    reps.append(dict(pid=pr['pid'],status=Counter(r['status'] for r in data),codes=Counter(r['code'] for r in data),
                     missing=216-len(data),by_check=sum(r['check_ns']<=2*NS for r in data)))
assert all(len(obs[k])==3 for k in range(216))
keys = {(t['p'],t['n'],t['law'],labels[t['id']],t['seed'],t['shape']):i for i,t in enumerate(struct)}
assert len(keys)==216
metrics = ('check_ns','total_ns')
groups = {}
for g in product(P,N,LAWS,('sat','unsat')):
    tag = '.'.join(map(str,g))
    ids = {h:[keys[g+(seed,h)] for seed in SEEDS] for h in SH}
    def profile(k):
        t = struct[k]
        return [t['a'],t['b'],t['rhs'],t['target'],truth[t['id']]['count'],[sorted(map(len,e)) for e in t['eq']]]
    assert all(profile(i)==profile(j) for i,j in zip(ids['path'],ids['star']))
    group: dict = dict(path_first_by_seed=[[pos[s][i]<pos[s][j] for s in S] for i,j in zip(ids['path'],ids['star'])],
                 solutions=truth[struct[ids['path'][0]]['id']]['count'], shapes={})
    for h,ks in ids.items():
        trials = [r for k in ks for r in obs[k]]
        assert all(r['code']=='ok' and r['check_ns']<=2*NS for r in trials)
        group['shapes'][h] = dict(ok=len(trials),missing=9-len(trials),equations=len(struct[ks[0]]['eq']),
            monomials=sum(map(len,struct[ks[0]]['eq'])),
            **{q:[median(r[q] for r in obs[k]) for k in ks] for q in metrics})
    for q in metrics:
        ratios = [x/y for x,y in zip(group['shapes']['path'][q],group['shapes']['star'][q])]
        group[q] = dict(by_seed=ratios,range=[min(ratios),max(ratios)],median=median(ratios),
                        gt1=sum(v>1 for v in ratios),lt1=sum(v<1 for v in ratios),ties=ratios.count(1))
    groups[tag]=group
result['H4']=dict(calls=sum(map(len,obs.values())),repetitions=reps,seeds=SEEDS,groups=groups,
    **{q:dist(r[q] for kk in obs.values() for r in kk) for q in metrics})
result['watchdog']={k:dict(n=len(v),max_ns=max(x[0] for x in v),start_read_after_local_start=sum(x[1] for x in v),
                        shorter_than_local=sum(x[2] for x in v)) for k,v in watch.items()}

# H5: заново декодировать stdout из первичного следа, сверить с итоговой строкой.
alg = lines(M+'algorithm.jsonl')
raw = lines(M+'iso-raw.jsonl')
assert len(alg)==432 and len(raw)==864
by_key = defaultdict(dict)
counts = defaultdict(Counter)
activity = defaultdict(Counter)
wrong, failures = [],[]
for i,(k,engine) in enumerate(ao):
    r = alg[i]
    launch,v = raw[2*i:2*i+2]
    assert launch==dict(index=i,key=k,launch=launch['launch']) and prev_end<=launch['launch']<=r['start']
    assert (r['index'],r['key'],r['engine'],r['affinity'])==(i,k,engine,[0]) and r['wall_ns']>0
    assert v=={x:r[x] for x in ('engine','start','affinity','returncode','stderr','stdout','process','index','key')}
    prev_end = r['start']+r['wall_ns']
    t = struct[k]
    rc = v['returncode']
    a = None
    if rc==0:
        assert v['process']=='ok' and not v['stderr']
        a = parse(v['stdout'])
        assert a==r['answer'] and a['version']=='1.3.1' and r['start']<=a['start']<a['end']<=prev_end
        fresh(a['pid'])
        code = service(a,t,0,[0],'H5')
        assert code==r['assessment']
        stats = dict(line.split(' = ',1) for line in a['stats'])
        diag = activity[engine+'.'+t['law']]
        diag['with_stats']+=1
        diag['ff_conflicts_positive']+=int(stats['theory::ff::conflicts'])>0
        diag['ff_check_ms_positive']+=int(stats['theory::ff::checkTime'].removesuffix('ms'))>0
        diag['ff_propagations_positive']+=int(stats['theory::ff::propagations'])>0
        if code=='wrong':
            x = truth[t['id']]['witness']
            wrong.append(dict(index=i,key=k,id=t['id'],engine=engine,first=ao[i-i%2][1],returncode=rc,
                         reported=a['status'],actual=labels[t['id']],count=truth[t['id']]['count'],
                         witness=x,residuals=residuals(t,x),check_ns=a['check_ns'],wall_ns=r['wall_ns']))
    else:
        assert rc==-6 and v['process']=='error' and not v['stdout'] and v['stderr']
        assert r['assessment'] is None and 'answer' not in r
        code='error'
    assert code==r['code'] and 'parse_error' not in r
    bc = a is not None and code=='ok' and a['check_ns']<=1500000000
    bw = code=='ok' and r['wall_ns']<=6*NS
    assert r['by_check'] is bc and r['by_wall'] is bw
    assert engine not in by_key[k]
    by_key[k][engine]=code
    c = counts[engine]
    c['calls']+=1
    c[code]+=1
    c['by_check']+=bc
    c['by_wall']+=bw
    c['rc_'+str(rc)]+=1
    if a:
        c[a['status']]+=1
    if code!='ok':
        failures.append([i,k,engine,code,rc,a['check_ns'] if a else None,r['wall_ns']])

matrix = defaultdict(Counter)
for j in range(0,len(ao),2):
    k,first = ao[j]
    law = struct[k]['law']
    x = by_key[k]
    for tag in ('all',first+'_first',law,law+'.'+first+'_first'):
        matrix[tag][x['gb']+'/'+x['split']]+=1
assert len(by_key)==216 and sum(matrix['all'].values())==216
result['H5']=dict(calls=len(alg),counts=counts,wrong=wrong,gb_split=matrix,failures=failures,
    failure_columns=['index','key','engine','code','rc','check_ns','wall_ns'],activity=activity,
    wall_max_ns=max(r['wall_ns'] for r in alg),versions=Counter(r['answer']['version'] for r in alg if 'answer' in r))
result['checks']=checks
result['SAT_substitution']=dict(models=sum(c['sat'] for c in checks.values()),equations=sum(c['equations'] for c in checks.values()))
# Дойти до этой точки можно только при полном и согласованном журнале.
result['admission']='invalid' if wrong else 'eligible'
result['confirmatory_H1']=None
if result['admission']=='eligible':
    v = h1['series']+[h1['strata'][k]['p50'] for k in ('direct_first','two_first')]
    result['confirmatory_H1']='gain' if min(v+[boot[249]])>1 else 'slowdown' if max(v+[boot[9749]])<1 else 'undetermined'
print(json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False))
