"""RND-005: replay stored numbers only. Python stdlib. No timing or project imports."""
import hashlib
import json
import random
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
PLAN = 'PLAN.sha256'
RAW = 'evidence/main/raw.jsonl'
RUN = 'evidence/main/run.json'
DATA = 'data/certificates.json'
PINS = {PLAN: 'af5685a03c4765ddd345170c7cace7cead3aac5137d7f5624ee4a5fe2421fd33',
        RAW: '10525dbd5429e16778a4ab14a36d4ba6f98c755e5496067539fc8e52fc128d66',
        RUN: '695231426cca1359193ad971abe73ca4b3e156d268eb969f22b86044e385be48'}
P = 21888242871839275222246405745257275088548364400416034343698204186575808495617
BASIC = ('seq', 'one', 'p8')
GRID = [('warm', n, 21, BASIC + ('static', 'p1', 'p32')) for n in (60, 480, 3840)] + [
    ('cold', 60, 7, BASIC), ('cold', 3840, 7, BASIC), ('cpu1', 3840, 7, BASIC),
    ('micro', 100, 21, ('seq', 'split'))]


def require(ok, context):
    if not ok:
        raise ValueError(context)


def frozen():
    pins = dict(PINS)
    files = {}
    for path in [PLAN, RAW, RUN, 'MISSION.md', 'DESIGN.md', 'DESIGN_ADDENDUM.md', 'schedule.json', DATA]:
        content = (ROOT / path).read_bytes()
        require(hashlib.sha256(content).hexdigest() == pins[path], path)
        files[path] = content
        if path == PLAN:
            for line in content.decode().splitlines():
                digest, name = line.split()
                if name not in PINS:
                    pins[name] = digest
    return files, {k: pins[k] for k in files}


def products(row):
    # Check the zero polynomial by signed integer accumulation, then reduce once.
    residual = Counter()
    for z, v in enumerate(row['f']):
        residual[0, z] += v
    for x, v in enumerate(row['h']):
        residual[x, 0] -= v
    weights = []
    for left, right in [('A', 'M'), ('Q', 'P')]:
        terms = [(0, z, v) for z, v in enumerate(row[right]) if v % P]
        if left == 'Q':
            terms.append((1, 0, -1))
        count = 0
        for x, z, c in row[left]:
            if c % P:
                for i, j, v in terms:
                    residual[x+i, z+j] -= c*v
                    count += 1
        weights.append(count)
    require(all(v % P == 0 for v in residual.values()), row['id'])
    return weights


def dist(values):
    a = sorted(values)
    return dict(min=a[0], p50=median(a), p95=a[(95*len(a)-1)//100], max=a[-1])


def validate_row(r, weights, mask):
    m, n, ws = r['mode'], r['n'], r['workers']
    count = 0 if m == 'seq' else 1 if m == 'one' else 2
    require(r['completed'] == n and r['status'] == 'ok' and 0 < r['wall_ns'] <= 60_000_000_000,
            ('completion', r['index']))
    require(r['affinity'] == mask and r['worker_affinity'] == [mask]*count,
            ('affinity', r['index']))
    require(len(ws) == len({w['pid'] for w in ws}) == count and r['parent_cpu_ns'] > 0
            and r['parent_rss_kib'] > 0 and all(w['cpu_ns'] > 0 and w['rss_kib'] > 0 for w in ws),
            ('resources', r['index']))
    if m == 'seq':
        return []
    if m == 'split':
        require(all(w['indices'] == [j] and w['items'] == w['blocks'] == n
                    for j, w in enumerate(ws)), ('two branches', r['index']))
        return [n*v for v in weights]
    size = {'static': n//2, 'p1': 1, 'p8': 8, 'p32': 32, 'one': 8}[m]
    lengths = [min(size, n-start) for start in range(0, n, size)]
    require(sorted(k for w in ws for k in w['indices']) == list(range(len(lengths))),
            ('partition', r['index']))
    loads = []
    for j, w in enumerate(ws):
        ids = w['indices']
        require(len(ids) == w['blocks'] and w['items'] == sum(lengths[k] for k in ids)
                and (m != 'static' or ids == [j]), ('assignment', r['index']))
        loads.append(sum(weights[i % len(weights)] for k in ids
                         for i in range(k*size, k*size+lengths[k])))
    return loads


def summary(rows, ref, loads, n):
    workers = len(rows[0]['workers'])
    wall = [r['wall_ns'] for r in rows]
    pairs = list(zip(ref, rows, strict=True))
    ratios = [a['wall_ns']/b['wall_ns'] for a,b in pairs]
    delta = [a['wall_ns']-b['wall_ns'] for a,b in pairs]
    order = {}
    for first in (True, False):
        sub = [s for s,(a,b) in zip(ratios,pairs) if (a['position'] < b['position']) == first]
        if sub and rows[0]['mode'] != 'seq':
            order['seq_first' if first else 'other_first'] = dict(count=len(sub), median=median(sub))
    resource = []
    for j in range(workers):
        part = [r['workers'][j] for r in rows]
        resource.append({**{k:dist(w[k] for w in part) for k in ('cpu_ns','items','blocks','rss_kib')},
                         'products':dist(loads[r['index']][j] for r in rows)})
    cpu = [sum(w['cpu_ns'] for w in r['workers']) for r in rows]
    return dict(wall_ns=dist(wall), ns_per_presentation=median(wall)/n, rate_per_s=n*10**9/median(wall),
                paired_speed=dist(ratios), paired_diff_ns=dist(delta), efficiency=median(ratios)/max(workers,1),
                faster=sum(d>0 for d in delta), faster_fraction=sum(d>0 for d in delta)/len(delta),
                ties=delta.count(0), order=order, order_flip=len(order)==2 and
                min(o['median'] for o in order.values()) <= 1 <= max(o['median'] for o in order.values()),
                parent_cpu_ns=dist(r['parent_cpu_ns'] for r in rows), worker_compute_cpu_ns=dist(cpu),
                parent_peak_kib=dist(r['parent_rss_kib'] for r in rows), workers=resource,
                counted_cpu_per_wall=dist((r['parent_cpu_ns']+c)/t for r,c,t in zip(rows,cpu,wall)),
                largest_work_share=dist(max(loads[r['index']])/sum(loads[r['index']]) for r in rows)
                if workers else None)


def bootstrap(ref, target, stats):
    pairs = [(a['wall_ns'], b['wall_ns']) for a,b in zip(ref,target,strict=True)]
    rng = random.Random(51906)
    reps = sorted(median(x/y for x,y in rng.choices(pairs,k=len(pairs))) for _ in range(10000))
    lo, hi = reps[249], reps[9749]
    ratios = [x/y for x,y in pairs]
    return dict(phase='warm', n=60, mode='p8', seed=51906, samples=len(reps), ranks=[250,9750],
                ratios=ratios, median=median(ratios), interval=[lo,hi],
                paired_diff_ns=median(x-y for x,y in pairs), faster=sum(x>y for x,y in pairs),
                order=stats['order'], decision='uncertain' if stats['order_flip'] else
                'gain' if lo>1 else 'slowdown' if hi<1 else 'uncertain')


def main():
    files, pins = frozen()
    run = json.loads(files[RUN])
    plan = json.loads(files['schedule.json'])
    raw = [json.loads(line) for line in files[RAW].splitlines()]
    corpus = json.loads(files[DATA])
    by_id = {r['id']:products(r) for r in corpus}
    require(len(corpus) == len(by_id) == 60 and all(by_id), 'corpus')
    top = min(by_id, key=lambda i:(-sum(by_id[i]),i))
    weights = [sum(w) for w in by_id.values()]
    require(top == run['micro_id'] == 'I_7_sym_16' and by_id[top] == [36,182], 'micro')
    require(run['run_id'] == pins[PLAN] and run['complete'] is True and
            run['original_affinity'] == run['cpu'] == run['restored_affinity'] == [0,1], 'run')
    require(len(plan) == len(raw), 'length')
    times = [datetime.fromisoformat(t) for t in [run['start'], *(r['utc'] for r in raw), run['end']]]
    require(times == sorted(times), 'date order')
    digest, loads, groups = {}, {}, []
    ix = rows = total = warm_count = warm_items = 0
    all_pids = set()
    thresholds = {}
    for phase,n,reps,modes in GRID:
        table = {m:[] for m in modes}
        mask = [min(run['cpu'])] if phase=='cpu1' else run['cpu']
        pool = set()
        for block in range(0 if phase=='cold' else -1, reps):
            seen = set()
            for position in range(len(modes)):
                r = raw[ix]
                m = r['mode']
                expected = dict(index=ix,phase=phase,n=n,block=block,position=position,mode=m,warmup=block<0)
                require(plan[ix] == expected and all(r[k]==v for k,v in expected.items())
                        and m in modes and m not in seen, ('schedule',ix))
                seen.add(m)
                loads[ix] = validate_row(r, by_id[top] if phase=='micro' else weights, mask)
                require(len(r['digest']) == 64 and digest.setdefault(n,r['digest']) == r['digest'], ('digest',ix))
                pids = {w['pid'] for w in r['workers']}
                if phase=='cold':
                    require(not pool & pids, ('fresh pool',ix))
                pool.update(pids)
                if block<0:
                    warm_count += 1
                    warm_items += n
                else:
                    table[m].append(r)
                    total += r['completed']
                    rows += 1
                ix += 1
        require(not pool & all_pids and len(pool)==(reps*3 if phase=='cold' else 2), 'pool reuse')
        all_pids.update(pool)
        stats = {m:summary(table[m], table['seq'], loads,n) for m in modes}
        contrast = 'split' if phase=='micro' else 'p8'
        require(sorted(s['count'] for s in stats[contrast]['order'].values()) == [reps//2,reps//2+1], 'order')
        if phase=='warm' and n==60:
            primary = bootstrap(table['seq'],table['p8'],stats['p8'])
        if phase in ('warm','cold'):
            for m in modes[1:]:
                key = phase+'/'+m
                thresholds.setdefault(key,None)
                if thresholds[key] is None and stats[m]['paired_speed']['p50']>1:
                    thresholds[key] = dict(n=n, order_flip=stats[m]['order_flip'])
        groups.append(dict(phase=phase,n=n,blocks=reps,affinity=mask,distinct_worker_pids=len(pool),modes=stats))
    require(ix == len(raw) and (rows,total)==(483,718620), 'coverage')
    return dict(sha256=pins, journal_rows=ix, rows=rows, presentations=total,
                warmup_rows=warm_count, warmup_presentations=warm_items, status=dict(Counter(r['status'] for r in raw)),
                digest_by_n=digest, data_prep_ns=run['data_prep_ns'], identities=len(weights),
                products_per_batch60=sum(weights), static_halves=[sum(weights[:30]),sum(weights[30:])],
                micro_id=top, micro_products=by_id[top], primary=primary, groups=groups,
                first_tested_median_above_one=thresholds)


if __name__ == '__main__':
    print(json.dumps(main(), indent=2, ensure_ascii=False, allow_nan=False))
