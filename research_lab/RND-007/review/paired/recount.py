"""Автономный пересчёт RND-007. Один аргумент: каталог с данными архива."""
import base64
import gzip
import hashlib
import json
import sys
from collections import Counter, defaultdict
from itertools import permutations
from pathlib import Path
from statistics import median

PIN = '83a32281ec001649a346682936eb6311c0ad9dd12b02d4944ec949731bdd0d86'
P, S = 'positive/series/', 'results/stream/'
BLOCKS = range(12)
MODES = ('C', 'one', 'two')
CPU = (1, 2)


def check(ok, context):
    if not ok:
        raise ValueError(context)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def inputs(root):
    manifest = (Path(__file__).resolve().parents[1] / 'REVIEW.sha256').read_bytes()
    check(sha(manifest) == PIN, 'REVIEW.sha256')
    files = {}
    for line in manifest.decode('ascii').splitlines():
        digest, name = line.split('  ')
        path = root / name
        check(name not in files and path.resolve() == path, name)
        files[name] = path.read_bytes()
        check(sha(files[name]) == digest, name)
    print('REVIEW.sha256', PIN, 'файлов:', len(files), 'OK')
    return files


def parse(blob):
    def unique(items):
        obj = dict(items)
        check(len(obj) == len(items), 'повтор поля JSON')
        return obj
    return json.loads(blob, object_pairs_hook=unique)


def compare(a, b, label):
    """Проверить структуру, типы и значения без округления; вернуть число листьев."""
    check(type(a) is type(b), label + ': тип')
    if isinstance(a, dict):
        check(a.keys() == b.keys(), (label, a.keys() ^ b.keys()))
        return sum(compare(v, b[k], label + '.' + k) for k, v in a.items())
    if isinstance(a, list):
        check(len(a) == len(b), label + ': длина')
        return sum(compare(v, b[i], f'{label}[{i}]') for i, v in enumerate(a))
    check(a == b, (label, a, b))
    return 1


def index(rows, key):
    result = {r[key]: r for r in rows}
    check(len(rows) == len(result) and all(result), 'ключи ' + key)
    return result


def references(files):
    labels = parse(files['results/control.json'])
    compiled = parse(files['compiler/series/results.json'])
    c, m = index(labels['rows'], 'id'), index(compiled['rows'], 'id')
    cases = parse(files['compiler/series/selection.json'])['cases']
    points = parse(files['inputs/observed.json'])
    check(len(c) == 60 and c.keys() == m.keys() == cases.keys() == points.keys(), 'ID')
    groups, expected = defaultdict(list), {}
    for k in sorted(c):
        row, meta, source = c[k], m[k], cases[k]['A']
        raw = gzip.decompress(base64.b64decode(source['bytecode'], validate=True))
        h = sha(raw)
        check(h == source['acir_sha256'] == row['acir'] == meta['ref'] and len(raw) == source['size'], k)
        groups[h].append(k)
        check(meta['matched'] is meta['bytecode_equal'] is meta['ops_equal'] is True and
              meta['warning_count'] == 0 and meta['holdout'] == row['holdout'], k)
        for action in ('compile', 'info'):
            d = meta['details'][action]
            check(d['acir_sha256'] == h and d['rc'] == 0 and d['error'] is None, (k, action))
        check(len(row['steps']) == row['ops'] == source['ops'] == meta['ops'] == meta['expected_ops'], k)
        counts = Counter(t for t, _, _ in row['steps'])
        check(counts == {'define': row['intermediates'], 'return': 1, 'restrict': row['restrictions']}
              and row['returns'] == 1, k)
        check(0 < len(points[k]) == row['points'] == len(row['table']) and
              row['assignments'] == sum(map(len, row['table'])) and
              row['values_verified'] == row['intermediates'] * row['points'], k)
        expected[k] = {i: {'return': 'output', 'define': 'intermediate'}[op]
                       for op, i, _ in row['steps'] if op != 'restrict'}
        check(len(expected[k]) == row['intermediates'] + 1, k)
    check(len(groups) == 57 and groups == compiled['groups'], 'группы ACIR')
    ids = sorted(min(g) for g in groups.values())
    for label, keys in [('all', sorted(c)), ('unique', ids), ('holdout', [k for k in c if c[k]['holdout']])]:
        totals = {f: sum(c[k][f] for k in keys) for f in ('ops', 'intermediates', 'returns', 'restrictions',
                  'points', 'values_verified', 'assignments', 'archived_checked_internal')}
        totals['programs'] = len(keys)
        compare(totals, labels[label], 'control.' + label)
        print('control', label, totals)
    print('ACIR с повторными ID (оставлен первый):', [g for g in groups.values() if len(g) > 1])
    return expected, ids


def response(k, out, expect):
    n = len(expect)
    check(out['artifact'] == k + '.json' and out['schema_version'] == 3 and
          out['fixed_mode'] == 'all-params' and out['target_mode'] == 'all', k)
    compare(out['summary'], dict(targets=n, verified=n, unsafe=0, unknown=0, unsupported=0, error=0), k)
    program, = out['programs']
    cir, = program['circuits']
    ret, = [i for i in expect if expect[i] == 'output']
    check(program['name'] == k and cir['return_values'] == [ret] and cir['fixed_witnesses'] == list(range(ret))
          and cir['public_parameters'] + cir['private_parameters'] == list(range(ret))
          and set(expect) == set(range(ret, cir['witness_wires'])), k)
    check(cir['classification'] == 'strong_determinism' and not cir['unsupported_reasons'] and
          not cir['abstracted_reasons'] and cir['refinement_queries'] == cir['refined_wires'] == 0, k)
    targets = index(cir['targets'], 'witness_index')
    check(targets.keys() == expect.keys(), k)
    for i, target in targets.items():
        check(target['category'] == expect[i] and target['witness'] == f'w{i}' and
              target['status'] == 'verified' and target['decided_by'] == 'linear_propagation' and
              target['query_orig_constraint_count'] == target['query_alt_constraint_count'] == 0, (k, i))
    for kind, count in Counter(expect.values()).items():
        compare(cir['variables'][kind + 's'], dict(total=count, checked=count, verified=count, unsafe=0,
                nondeterministic=0, unresolved=0, status='deterministic'), k + '.' + kind)
    return Counter(t['category'] for t in targets.values())


def journal(rows, schedule, mask):
    compare([r['job'] for r in rows], schedule, 'порядок ключей')
    last = 0
    jobs = {}
    for r in rows:
        key = tuple(r['job'])
        check(key not in jobs and r['mask'] == mask[:key[0]] and last <= r['start'] < r['end'], key)
        jobs[key] = r
        last = r['end']
    return jobs


def overlap(intervals, limit):
    events = sorted((t, delta) for a, b in intervals for t, delta in [(a, 1), (b, -1)])
    active = peak = both = prev = 0
    for t, delta in events:
        if active == 2:
            both += t - prev
        active += delta
        peak = max(peak, active)
        prev = t
    check(active == 0 and peak <= limit, 'одновременные интервалы')
    return peak, both


def pairs(times, w, base, alt, metric):
    # Сопоставляем по номеру блока; порядок берём из начала интервалов, не из чётности.
    cells = [(times[w, b, base], times[w, b, alt]) for b in BLOCKS]
    xy = [(a[metric], b[metric]) for a, b in cells]
    ratios = [x / y for x, y in xy]
    before = [a['start'] < b['start'] for a, b in cells]
    check(sum(before) == 6, 'баланс порядка')
    order = [median(r for r, first in zip(ratios, before) if first == flag) for flag in (True, False)]
    halves = [median(ratios[:6]), median(ratios[6:])]
    wins = sum(x > y for x, y in xy)
    passed = median(ratios) >= 1.10 and wins >= 10 and min(order) > 1
    saving = median(100 * (1 - y / x) for x, y in xy)
    print(f'CPU={w} {base}/{alt} {metric}: n={len(xy)} ничьи={sum(x == y for x,y in xy)}',
          f'медиана Δмс={median(x-y for x,y in xy)/1e6:.6f}, экономии %={saving:.6f},',
          f'блоки 0–5/6–11={halves}, диапазон={min(ratios):.6f}…{max(ratios):.6f}')
    return dict(median=median(ratios), wins=wins, by_order=order, passes=passed, ratios=ratios), halves, saving


def ms(times, w, mode, field):
    return median(times[w, i, mode][field] for i in BLOCKS) / 1e6


def positive(files):
    print('\nPOSITIVE: 1 — прямо, 2 — очередь; порядок: база раньше / вариант раньше')
    expected, ids = references(files)
    plan = parse(files[P + 'plan.json'])
    check(plan['exe'] == 'e554cf3c7dadeff19af0edcd2754c76a6c29aee04b7431a2fe397ef1429ed57c' and
          plan['flags'] == '--fixed all-params --targets all --no-solve --no-refine --format json'.split(), 'flags')
    check(plan['pins'] == {k: sha(files['positive/' + k]) for k in ('PLAN.md','closed.py','test_closed.py','pilot.json')}, 'pins')
    schedule = [[w, b, m] for w in CPU for b in range(-1, 12) for m in ((2, 1) if b % 2 else (1, 2))]
    compare(schedule, plan['jobs'], 'positive.plan')
    rows = [parse(line) for line in gzip.decompress(files[P + 'raw.jsonl.gz']).splitlines()]
    jobs = journal(rows, [[2, -2, 1]] + schedule, [0, 1])
    refs, times, calls = {}, {}, Counter()
    counts = defaultdict(Counter)
    longest = 0
    for key, r in jobs.items():
        w, b, m = key
        section = 'эталон' if b == -2 else 'прогрев' if b == -1 else 'зачёт'
        wanted = sorted(expected) if b == -2 else ids[b:] + ids[:b]
        check([x['key'] for x in r['rows']] == wanted, key)
        spans = []
        for x in r['rows']:
            k = x['key']
            check('failure' not in x and x['rc'] == 0 and x['err'] == '' and x['mask'] == r['mask'], (key, k))
            check(r['start'] <= x['start'] < x['end'] <= r['end'], (key, k))
            spans.append((x['start'], x['end']))
            longest = max(longest, x['end'] - x['start'])
            obj = parse(x['out'])
            counts[section].update(response(k, obj, expected[k]))
            if b == -2:
                refs[k] = obj
            else:
                compare(obj, refs[k], f'{key}/{k}')
            calls[section] += 1
        peak, both = overlap(spans, m)
        check(peak == m and spans == sorted(spans), key)
        if b >= 0:
            times[key] = dict(start=r['start'], full=r['end'] - r['start'], overlap=both)
    compare(refs['I_2_sym_4'], parse(files['positive/pilot.json']), 'pilot')
    check(longest < 10**10, 'интервал вызова ≥10 с')
    print('Пакеты:', len(rows), 'вызовы:', dict(calls), 'макс. мс:', longest / 1e6)
    print('Проверенные координаты:', {k: dict(v) for k, v in counts.items()}, 'повторы JSON и пилот OK')
    by_cpu = {}
    for w in CPU:
        stats, halves, saving = pairs(times, w, 1, 2, 'full')
        print('Парные отношения:', stats['ratios'], 'перекрытие двух, мс:', ms(times, w, 2, 'overlap'))
        by_cpu[str(w)] = dict(direct_ms=ms(times,w,1,'full'), two_ms=ms(times,w,2,'full'),
            ratio=stats['median'], wins=stats['wins'], order=stats['by_order'], halves=halves,
            saving_pct=saving, passed=stats['passes'])
    return dict(calls=sum(calls.values()), measured_batches=len(times), cases=len(refs), by_cpu=by_cpu)


def stream(files):
    print('\nSTREAM: порядок — C раньше / вариант раньше')
    plan = parse(files[S + 'plan.json'])
    check((plan['n'], plan['batches'], plan['mask']) == (1536, 8, [0, 1]), 'размер потока')
    pins = plan['sources']
    for k in files.keys() & pins.keys():
        check(sha(files[k]) == pins[k], k)
    print('Вне REVIEW.sha256 (не читались):', sorted(pins.keys() - files.keys()))
    orders = list(permutations(MODES))
    schedule = [[w, i, m] for w in CPU for i, seq in enumerate([MODES] + orders + orders[::-1], -1) for m in seq]
    compare(schedule, plan['jobs'], 'stream.plan')
    rows = [parse(line) for line in files[S + 'raw.jsonl'].splitlines()]
    jobs = journal(rows, schedule, plan['mask'])
    n = plan['n'] * plan['batches']
    digest = sha(('[' + ','.join(f'[{i},true]' for i in range(n)) + ']').encode('ascii'))
    times, scored = {}, 0
    for key, r in jobs.items():
        w, b, mode = key
        check(r['ok'] is True and r['count'] == n and r['fingerprint'] == digest, key)
        check(r['start'] <= r['begin'] < r['done'] <= r['end'] and r['end'] - r['start'] < 20*10**9, key)
        workers = 2 if mode == 'two' else 1
        pids, chunks = r['ready'], r['work']
        check(len(set(pids)) == len(pids) == workers and min(pids) > 0 and len(chunks) == 8*workers, key)
        step = plan['n'] // workers
        prev = r['begin']
        spans = []
        for batch in range(8):
            for slot, pid in enumerate(pids):
                j = batch*workers + slot
                z = chunks[j]
                check((z['begin'], z['end'], z['pid'], z['mask']) == (j*step, (j+1)*step, pid, r['mask']), (key,j))
                check(z['cpu_ns'] > 0 and z['rss_kib'] > 0 and prev <= z['start_ns'] < z['stop_ns'] <= r['done'], (key,j))
                spans.append((z['start_ns'], z['stop_ns']))
            prev = max(stop for _, stop in spans[-workers:])
        _, both = overlap(spans, workers)
        if b >= 0:
            scored += sum(z['end'] - z['begin'] for z in chunks)
            times[key] = dict(start=r['start'], full=r['end'] - r['start'], ready=r['done'] - r['begin'],
                              extra=r['begin'] - r['start'] + r['end'] - r['done'], overlap=both,
                              cpu=sum(z['cpu_ns'] for z in chunks))
    print('Отпечаток:', digest, 'диапазонов:', sum(len(r['work']) for r in rows), 'включая прогрев')
    detail = []
    report = files['studies/STREAM_RESULT.md'].decode('utf-8')
    volume = f'{scored:,}'.replace(',', ' ')
    totals = f'{len(rows)} запусков с разминками, из них {len(times)} зачётных, {volume} предъявлений'
    check(totals in report, 'STREAM_RESULT.md: объём')
    for w in CPU:
        durations = {m: {f: ms(times,w,m,f) for f in ('full','ready','extra','overlap','cpu')} for m in MODES}
        tests = {m+'_'+f: pairs(times,w,'C',m,f)[0] for m in MODES[1:] for f in ('full','ready')}
        group = dict(cpus=w, milliseconds=durations, comparisons=tests)
        detail.append(group)
        util = median(times[w,i,'two']['cpu']/times[w,i,'two']['ready'] for i in BLOCKS)
        print('CPU', w, 'two, медиана суммы cpu_ns / ready:', util)
        printed(report, group, util)
    return dict(scheduled=len(rows), scored=len(times), work=scored, detail=detail)


def printed(text, group, util):
    w, d, tests = group['cpus'], group['milliseconds'], group['comparisons']
    t = tests['two_full']
    def fmt(x, digits):
        return f'{x:.{digits}f}'.replace('.', ',')
    cells = [str(w)] + [fmt(d[m]['full'], 3) for m in MODES] + [fmt(t['median'], 4), f"{t['wins']}/12"]
    lines = [[x.strip().replace(' ', '') for x in line.strip('|').split('|')]
             for line in text.splitlines() if line.startswith(f'| {w} |')]
    check(lines == [cells], 'STREAM_RESULT.md: таблица')
    extra = [fmt(util, 3), fmt(tests['two_ready']['median'], 4)]
    if w == 2:
        extra += [fmt(d['two']['ready'], 3)] + [fmt(x, 4) for x in t['by_order']]
    check(all(value in text for value in extra), 'STREAM_RESULT.md: текст')
    print('STREAM_RESULT.md: строка таблицы OK; найдены значения в тексте:', extra)


def main(root):
    files = inputs(root.resolve(strict=True))
    for path, compute in ((P, positive), (S, stream)):
        result = compute(files)
        name = path + 'summary.json'
        leaves = compare(result, parse(files[name]), name)
        print(name, 'совпали структура, типы и все значения:', leaves, 'OK')
        print(json.dumps(result, ensure_ascii=False, indent=2))
    print('OK: пересчёт обоих журналов завершён.')


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('python3 -IB recount.py ROOT')
    main(Path(sys.argv[1]))
