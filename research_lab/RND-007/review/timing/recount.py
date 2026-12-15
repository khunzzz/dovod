"""Офлайн-пересчёт журнала и описи. Не исполняет содержимое архива."""
import base64, gzip, io, json, sys, zipfile
from collections import Counter, defaultdict
from fractions import Fraction as F
from hashlib import sha256
from itertools import product, permutations
from math import isclose
from pathlib import Path
from statistics import median, mean

PIN = 'facdd25cd4a9ab1cac7a018e917827b71e72cac7a22821d91c4b75b71e1be624'
ROOT = 'results/timing/'
if not __debug__:
    raise RuntimeError('Нужен Python без -O')


def equal(x, y, key='root'):
    if isinstance(x, dict):
        assert x.keys() == y.keys(), key
        for k in x:
            equal(x[k], y[k], key + '.' + str(k))
    elif isinstance(x, float):
        assert isclose(x, y, rel_tol=1e-14, abs_tol=0), (key, x, y)
    else:
        assert type(x) is type(y) and x == y, (key, x, y)


def inventory(doc, reported):
    items = doc['items']
    ids = [v['id'] for v in items]
    assert sorted(ids) == sorted(f'{g}_{a}' for g in 'AB' for a in (1, 2, 3, 5, 7, 11))
    cases = {v['id']: v for v in reported['cases']}
    assert len(cases) == len(reported['cases']) == len(ids) and set(cases) == set(ids)
    lists = defaultdict(list)
    hashes = set()
    for v in items:
        k = v['id']
        h = sha256(gzip.decompress(base64.b64decode(v['bytecode'], validate=True))).hexdigest()
        assert h == cases[k]['raw_sha'] and h not in hashes
        hashes.add(h)
        assert v['out'] == 3 and v['scale'] == cases[k]['scale'] == (1 if k[0]=='A' else 1+int(k[2:])**2)
        assert len(v['proof']) == cases[k]['factors'] == 5
        lists[json.dumps(v['proof'], sort_keys=True)].append(k)
    expected = {(s,'normal',i,k) for s,n in [('raw',12),('ablation',4)] for i in range(n) for k in ids}
    expected.update(('raw','static',-1,k) for k in ids)
    expected.update((s,'warmup',-1,k) for s in ('raw','ablation') for k in ('A_1','B_1'))
    keys, phases, by_source = set(), Counter(), Counter()
    for s,n,p,i,k,f in doc['claims']:
        assert type(n) is int and 1 <= n <= {'raw':1950,'ablation':582}[s] and (s,n) not in keys
        keys.add((s,n))
        expected.remove((s,p,i,k))
        equal(items[ids.index(k)]['proof'], f, k)
        phases[s+':'+p] += 1
        by_source[s] += 1
    assert not expected and len(keys) == reported['claims'] and dict(by_source) == reported['by_source']
    assert len(lists) == reported['distinct_factor_lists'] and len(ids) == reported['unique_cases']
    print('claims',len(keys),dict(phases),'ids',ids,'proofs',len(lists),'shared',[x for x in lists.values() if len(x)>1])
    return len(ids)


def spans(row, width, n, mode):
    workers = row['workers']
    assert len(workers) == (2 if mode=='P' else 1) == len({w['pid'] for w in workers})
    covered = []
    events = Counter()
    assert type(row['coordinator_cpu_ns']) is int and row['coordinator_cpu_ns'] > 0
    for w in workers:
        assert w['mask'] == list(range(width)) and w['cpu_ns'] > 0
        a,b = w['start_ns'], w['stop_ns']
        assert row['start'] <= a < b <= row['stop'] and w['end']-w['begin'] == n//len(workers)
        events[a] += 1
        events[b] -= 1
        covered.extend(range(w['begin'], w['end']))
    assert covered == list(range(n))
    # Независимое кодирование ожидаемых ответов по границам частей.
    payload = '[' + ','.join('[%d,true]' % i for i in covered) + ']'
    assert sha256(payload.encode('ascii')).hexdigest() == row['reply_sha']
    bins = [0,0,0]
    active, last = 0, row['start']
    for t in sorted(events):
        bins[active] += t-last
        active += events[t]
        last = t
    assert active == 0
    bins[0] += row['stop']-last
    outside,one,both = bins
    total = sum(bins)
    work = one + 2*both
    assert work == sum(w['stop_ns']-w['start_ns'] for w in workers)
    assert total == row['ns'] == work-both+outside
    cpu = sum(w['cpu_ns'] for w in workers)
    return dict(T=total,W=work,U=one+both,O=both,B=outside,pre=min(events)-row['start'],
                post=row['stop']-last,inner=last-min(events)-one-both,cpu=cpu,
                coord=row['coordinator_cpu_ns'],cpu_over_union=cpu/(one+both))


def ratio(pairs, order, a, b):
    values = [F(v[a]['T'],v[b]['T']) for v in pairs]
    wins, mid = sum(v>1 for v in values), median(values)
    first = {}
    for m,other in ((a,b),(b,a)):
        group = [v for v,o in zip(values,order) if o.index(m)<o.index(other)]
        assert len(group)==6
        first[m] = float(median(group))
    print(a+b, '%.6f'%mid, 'W/T/L',wins,values.count(1),sum(v<1 for v in values),
          'first',*[round(first[x],6) for x in (a,b)],'early/late',*[round(float(median(x)),6) for x in (values[:6],values[6:])],
          'median ms diff', median(v[a]['T']-v[b]['T'] for v in pairs)/1e6,
          'change %',round(float(median(100*(1/v-1) for v in values)),5))
    return dict(ratio=float(mid),wins=wins,passes=mid>=F(11,10) and wins>=10,by_first=first)


def breakdown(pairs):
    terms = []
    for v in pairs:
        p,c = v['P'],v['C']
        loss = p['T']-c['T']
        dw, db = p['W']-c['W'], p['B']-c['B']
        assert loss == dw + db - p['O']
        terms.append(dict(loss=loss,dW=dw,dB=db,Cwork=c['W'],Cout=c['B'],**p))
    print('means ms', {k:round(mean(t[k] for t in terms)/1e6,6) for k in terms[0] if k!='cpu_over_union'})
    print('P cpu/U range',*[round(f(t['cpu_over_union'] for t in terms),5) for f in (min,median,max)],
          'P overlap>0',sum(t['O']>0 for t in terms),'P union<C work',sum(t['U']<t['Cwork'] for t in terms),
          'dB>O',sum(t['dB']>t['O'] for t in terms))


def audit(z):
    assert len(z.namelist())==len(set(z.namelist()))
    plan = json.loads(z.read(ROOT+'plan.json'))
    assert plan['mask']==[0,1] and set(plan['source'])=={'identity.py','speed.py','test_speed.py','nodes.py','studies/TIME.md','inputs/bundle.json'}
    for name,h in plan['source'].items():
        assert sha256(z.read(name)).hexdigest()==h,name
    size = inventory(json.loads(z.read('inputs/bundle.json')),json.loads(z.read('results/nodes.json')))
    rows = [json.loads(x) for x in z.read(ROOT+'raw.jsonl').splitlines()]
    assert [r['job'] for r in rows]==plan['items']
    modes = 'CGSP'
    cells = list(product((1,2),(1,128)))
    expected = {(w,r,i,m) for w,r in cells for i in range(-1,12) for m in modes}
    blocks = defaultdict(dict)
    counts, jobs, positions = Counter(),Counter(),Counter()
    pid = {'P':set(),'direct':set()}
    last = 0
    for row in rows:
        w,r,i,m = row['job']
        expected.remove((w,r,i,m))
        assert row['ok'] is True and last<=row['start']<row['stop']
        last = row['stop']
        blocks[w,r,i][m] = spans(row,w,size*r,m)
        phase = 'warm' if i<0 else 'measured'
        jobs[phase]+=1
        counts[phase]+=size*r
        positions[phase,m]+=size*r
        pid['P' if m=='P' else 'direct'].update(a['pid'] for a in row['workers'])
    assert not expected and pid['P'].isdisjoint(pid['direct'])
    print('rows',len(rows),dict(jobs),'positions',dict(counts),sum(counts.values()),dict(positions),
          'worker records',sum(len(v['workers']) for v in rows),'pids', {k:len(v) for k,v in pid.items()})
    derived = {}
    report = z.read('studies/TIMING_RESULT.md').decode()
    for w,r in cells:
        pairs = [blocks[w,r,i] for i in range(12)]
        order = [''.join(v) for v in pairs]
        assert all(Counter(col)==Counter({m:3 for m in modes}) for col in zip(*order))
        assert Counter(t for seq in order for t in zip(seq,seq[1:]))==Counter({t:3 for t in permutations(modes,2)})
        p50 = {m:median(x[m]['T'] for x in pairs)/1e6 for m in modes}
        print('\nCPU',w,'N',r*size,'p50 ms',p50,'order',Counter(order))
        printed = [str(w),f'{size*r:,}'.replace(',',' ')] + [f'{x:.3f}'.replace('.',',') for x in p50.values()]
        assert '| '+' | '.join(printed)+' |' in report
        stats = {ab:ratio(pairs,order,*ab) for ab in ('GS','CP','CS','GC')}
        derived[w,r] = dict(cpus=w,repeats=r,p50_ms=p50,comparisons=stats)
        breakdown(pairs)
    # Сводка используется только как объект сравнения, не как источник наблюдений.
    reference = json.loads(z.read(ROOT+'summary.json'))
    data = reference.pop('cells')
    equal(dict(records=len(rows),scored=jobs['measured'],cases_per_set=size),reference)
    index = {(v['cpus'],v['repeats']):v for v in data}
    assert len(index)==len(data)
    equal(derived,index)
    derived[2,128]['comparisons']['GS']['ratio'] += 0.01
    try:
        equal(derived,index)
    except AssertionError as e:
        assert 'GS.ratio' in str(e)
    else:
        raise AssertionError('Не обнаружено изменение первичного контраста')
    print('OK: schedule, claims, digests, intervals, summary, rounded table; negative control rejected')


if __name__=='__main__':
    archive = Path(sys.argv[1]).read_bytes()
    if sha256(archive).hexdigest()!=PIN:
        raise SystemExit('Не тот SHA-256')
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        audit(z)
