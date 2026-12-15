"""Offline comparison for the 48 specified arithmetic controls only."""
import base64
from collections import Counter
import csv
import gzip
import io
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from controls import POINTS, digest, expected, grid, source

VERSION = '1.0.0-rc.4+9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
PINS = {
    'forward': 'd5aa5bbb35cdb6d04dcfab60207b6bf683b2cc0dfe71f588cf946018c2b3ee4f',
    'reverse': '1dd500b459742a295620d0e2632c7c17448ef4d0280b82ebb5d6a1a16a85d3b7',
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def pinned(name, pin):
    data = (HERE/name).read_bytes()
    require(digest(data) == pin, name)
    return data


def load(name):
    data = pinned('logs/'+name+'.jsonl.gz', PINS[name])
    return list(map(json.loads, gzip.decompress(data).splitlines()))


def pair(a, b):
    require([tuple(x['key']) for x in a] == list(grid()), 'roster')
    require(a == b[::-1], 'repetition')
    return a


def template(m, k, lit, fold):
    # Exact, closed printout templates; no parser for other circuits.
    def header(i):
        return [f'func {i}', 'private parameters: [w0, w1]', 'public parameters: []',
                'return values: [w2]' if i else 'return values: [w2, w3]',
                'BLACKBOX::RANGE input: w0, bits: 8', 'BLACKBOX::RANGE input: w1, bits: 8']

    n = 3 if fold else 4
    mix = [f'BLACKBOX::XOR lhs: w0, rhs: w1, output: w{n}, bits: 16']
    if m == 7:
        mix += [f'BRILLIG CALL func: 0, predicate: 1, inputs: [w{n}, 8], outputs: [w{n+1}, w{n+2}]',
                f'BLACKBOX::RANGE input: w{n+1}, bits: 13', f'BLACKBOX::RANGE input: w{n+2}, bits: 3',
                f'ASSERT w{n+2} = w{n} - 8*w{n+1}']
        last = n+2
    else:
        mix += [f'BLACKBOX::AND lhs: w{n}, rhs: {m}, output: w{n+1}, bits: 16']
        last = n+1
    main = ['Compiled ACIR for main:'] + header(0)
    main += ['CALL func: 1, predicate: 1, inputs: [w0, w1], outputs: [w4]'] if fold else mix
    z = 4 if fold else last
    if not lit:
        main += [f'BLACKBOX::XOR lhs: w{z}, rhs: {k}, output: w{z+1}, bits: 16']
    main += [f'ASSERT w2 = w{z}', f'ASSERT w3 = {k}' if lit else f'ASSERT w3 = w{z+1}']
    if fold:
        main += header(1) + mix + [f'ASSERT w2 = w{last}']
    return main, [z+int(not lit)] + ([last] if fold else [])


def inspect(row):
    m, k, lit, fold = key = tuple(row['key'])
    require(key in grid() and row['source'] == source(*key), 'source')
    build, static, artifact = row['build'], row['static'], row['artifact']
    require(build['rc'] == static['rc'] == 0 and not static['err'], 'process')
    require(build['args'] == ['compile', '--force', '--print-acir'], 'compiler flags')
    require(static['args'] == ['scan', 'control.json', '--fixed', 'all-params', '--targets', 'all',
                               '--format', 'json', '--no-solve', '--no-refine'], 'flags')
    lines, ends = template(*key)
    printed = build['out'].split('unconstrained func ')[0]
    require([s for s in printed.splitlines() if s] == lines, 'compiled form')
    require(len(row['vm']) == len(POINTS), 'executions')
    for call, (x, y) in zip(row['vm'], POINTS, strict=True):
        require(call['rc'] == 0 and call['args'] == ['execute'] and
                call['out'].splitlines()[-1] == f'[pair] Circuit output: {expected(m,k,lit,x,y)}', 'VM')
    warning = 'warning: Return variable contains a constant value'
    require(not build['err'] or build['err'].startswith(warning), 'diagnostic')
    result = json.loads(static['out'])
    require(result['noir_version'] == artifact['noir_version'] == VERSION, 'version')
    require((result['fixed_mode'], result['target_mode']) == ('all-params', 'all'), 'mode')
    program, = result['programs']
    circuits = program['circuits']
    fields = dict(mask=m, offset=k, literal=int(lit), fold=int(fold),
                  source_sha=digest(row['source'].encode()),
                  acir_sha=digest(gzip.decompress(base64.b64decode(artifact['bytecode'], validate=True))),
                  warning=int(warning in build['err']), constants=circuits[0]['constant_wires'])
    statuses = Counter()
    for i, (c, end) in enumerate(zip(circuits, ends, strict=True)):
        outputs = [2] if i else [2, 3]
        require(c['index'] == i and c['return_values'] == outputs and
                c['private_parameters'] == [0, 1] and not c['public_parameters'], 'function')
        require(sorted(t['witness_index'] for t in c['targets']) == list(range(2, end+1)), 'positions')
        for kind in ['output', 'intermediate']:
            ts = [t for t in c['targets'] if (t['witness_index'] in outputs) == (kind == 'output')]
            for t in ts:
                require(t['category'] == kind and t['status'] in ('verified', 'unknown'), 'target')
                statuses[t['status']] += 1
            label = ('local_' if i else 'main_') + kind
            fields[label] = ''.join('V' if t['status'] == 'verified' else '?' for t in sorted(ts, key=lambda t:t['witness_index']))
    for kind in ('local_output', 'local_intermediate'):
        fields.setdefault(kind, '')
    require(result['summary']['targets'] == statuses.total() and
            all(result['summary'][s] == statuses[s] for s in ('verified', 'unknown')), 'summary')
    return fields


def math_check():
    # Independent 1-bit truth table + quotient and remainder for the low mask.
    comparisons = 0
    for m, k, lit, fold in grid():
        if fold:
            continue
        image = set()
        for u in range(256):
            z = sum(1 << j for j in range(8) if (u >> j) % 2 and (m >> j) % 2)
            if m == 7:
                q, rem = divmod(u, 8)
                require(q < 8192 and rem == z and 8*q + rem == u, 'remainder')
            v = k if lit else sum(1 << j for j in range(8) if ((z >> j) % 2) != ((k >> j) % 2))
            image.add((z, v))
            for x in range(256):
                require(expected(m, k, lit, x, x ^ u) == (z, v), 'enumeration')
                comparisons += 1
        require(len(image) == 2**m.bit_count() and len({b for _, b in image}) == (1 if lit else len(image)), 'image')
    return comparisons


def pilot():
    labels = pinned('../RND-001/evidence/labels.tsv','bb522c85c9135101f24b5f3f06c50e57dc7e1a2b30685036669b3112cc6d4287')
    data = json.loads(pinned('../RND-001/evidence/results.json','e129b38dd4bf2f55a37c4cf6dcc7079c251a98b35e14960e7bd6d888e6d637d9'))
    truth = {r['case']:r for r in csv.DictReader(labels.decode().splitlines(), delimiter='\t')}
    require(sorted(truth) == sorted(r['case'] for r in data['cases']) and data['fixed_mode'] == 'all-params', 'pilot')
    counts = {}
    for group in ['outputs', 'intermediates']:
        cross = Counter()
        for case in data['cases']:
            label = truth[case['case']]
            if label[group] == 'not_applicable' or label['satisfiable'] != 'yes':
                continue
            require(not case['static']['error'], 'pilot error')
            cross[label[group] + '/' + case['static'][group]['status']] += 1
        counts[group] = dict(cross)
    return counts


def compute():
    rows = [inspect(x) for x in pair(load('forward'), load('reverse'))]
    registry = pinned('../RND-038/index.csv','6b8f6588712210cee1a23cfd232acb144042a22e9ae7ef7c1497cad0c4ff8d97')
    old = list(csv.DictReader(registry.decode().splitlines()))
    for key in ['source_sha', 'acir_sha']:
        values = {r[key] for r in rows}
        require(len(values) == len(rows) and values.isdisjoint(r[key] for r in old), 'overlap')
    summary = dict(programs=len(rows), pairs=len(rows)//2, formula_inputs=math_check(),
                   vm_per_pass=len(rows)*len(POINTS), pilot=pilot(), paired_determinism=None)
    summary['operations'] = dict(Counter(s.split()[0].removeprefix('BLACKBOX::') for r in load('forward')
                                         for s in r['build']['out'].splitlines()
                                         if s.startswith(('BLACKBOX::','ASSERT ', 'CALL ', 'BRILLIG '))))
    for i, name in enumerate(['inline', 'fold']):
        view = rows[i::2]
        stats = {'complete':sum(r['main_output']=='VV' for r in view)}
        for role in ('main_output','main_intermediate','local_output','local_intermediate'):
            seq = ''.join(r[role] for r in view)
            stats[role] = dict(total=len(seq), verified=seq.count('V'), unknown=seq.count('?'))
        summary[name] = stats
    summary['literal_warning_anyconstant'] = dict(Counter(f"{r['literal']}/{r['warning']}/{int(r['constants']>0)}" for r in rows))
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return {'scores.csv':out.getvalue(), 'summary.json':json.dumps(summary, sort_keys=True, indent=2)+'\n'}


if __name__ == '__main__':
    files = compute()
    if len(sys.argv) == 2:
        dest = Path(sys.argv[1])
        dest.mkdir()
        for name, text in files.items():
            (dest/name).write_bytes(text.encode())
    else:
        require(len(sys.argv) == 1, 'optional export directory only')
        for name, text in files.items():
            require((HERE/name).read_bytes() == text.encode(), name)
    print(files['summary.json'])
