"""An evidence table, never a replacement for the saved static verdicts."""
from collections import Counter, defaultdict
import csv
import gzip
import io
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capture import ARGS
from series import BINARY, D, VERSION, check, pack, passes, payload, read, roster, sha, table


def metrics(values):
    flags = []
    for status, graph in values:
        check(status in ('verified', 'unknown') and type(graph) is bool, 'bad pair')
        flags.append((status == 'verified', graph))
    n = len(flags)
    static = sum(v for v, _ in flags)
    overlap = sum(v and g for v, g in flags)
    extra = sum(not v and g for v, g in flags)
    missing = n - static
    return dict(total=n, static=static, overlap=overlap, extra=extra,
                uncovered=missing-extra, union=static+extra,
                fraction=f'{extra}/{missing}' if missing else None)


def output(rec, args):
    check(rec['binary'] == BINARY and rec['args'] == args and type(rec['rc']) is int
          and rec['rc'] == 0 and rec['err'] == '' and type(rec['out']) is str, 'process')
    return json.loads(rec['out'])


def graph_map(logs, rows):
    a, b = [json.loads((logs/f'graph{j}.json').read_bytes()) for j in (1, 2)]
    graph = output(a, ['proof-dag', '--jobs', '1'])
    output(b, ['proof-dag', '--jobs', '2'])
    check(a['out'] == b['out'] and pack(graph) == pack(json.loads(read('RND-028/runs/graph.json'))), 'graph')
    entries = {p['id']: p for p in graph['programs']}
    bindings = {}
    for r in rows:
        if r['series'] != '28':
            continue
        p = entries.pop(r['local'])
        check(r['wire'] == p['sha'], 'graph input')
        for func, ref in enumerate(p['refs']):
            for j, step in enumerate(graph['rules'][ref]['steps']):
                for witness in step['outs'] if 'rule' in step else [step['out']]:
                    key = (p['id'], func, witness)
                    check(key not in bindings, 'duplicate assignment')
                    bindings[key] = (p['sha'], ref, j)
    check(not entries, 'unused graph program')
    result = {}
    for item in table('RND-028/bindings.csv'):
        key = (item['id'], int(item['function']), int(item['witness']))
        bind = (item['acir_sha'], int(item['rule']), int(item['step']))
        check(bindings.pop(key) == bind, 'graph binding')
        result[key] = (*bind, item['role'], item['static_status'])
    check(not bindings, 'incomplete graph')
    return result


def extract(rec, r):
    check((rec['id'], rec['wire'], rec['input_sha']) ==
          (r['id'], r['wire'], sha(pack(payload(r)))), 'binding')
    obj = output(rec, ARGS)
    check((obj['schema_version'], obj['fixed_mode'], obj['target_mode'], obj['noir_version'], obj['artifact'])
          == (3, 'all-params', 'all', VERSION, 'control.json'), 'settings')
    program, = obj['programs']
    slots = {}
    for i, c in enumerate(program['circuits']):
        fixed = sorted(c['private_parameters'] + c['public_parameters'])
        check(i == c['index'] and fixed == c['fixed_witnesses'], 'fixed')
        seen = set()
        for t in c['targets']:
            w = t['witness_index']
            role = 'output' if w in c['return_values'] else 'intermediate'
            check(type(w) is int and w not in seen and w not in fixed and t['witness'] == f'w{w}'
                  and role == t['category'] and t['status'] in ('unknown', 'verified'), 'target')
            slots[i, w] = (role, t['status'])
            seen.add(w)
        check(set(c['return_values']) <= seen and sorted(seen | set(fixed)) == list(range(c['witness_wires'])), 'scope')
    counts = Counter(s for _, s in slots.values())
    check(obj['summary'] == dict(targets=len(slots), verified=counts['verified'], unknown=counts['unknown'],
                                 unsafe=0, unsupported=0, error=0), 'counts')
    return slots


def aggregate(detail):
    groups, programs, steps, reports = (defaultdict(list) for _ in range(4))
    flags, changes = [], Counter()
    for x in detail:
        pair = (x['current'], x['step'] != '')
        flags.append(pair)
        groups[x['role']].append(pair)
        changes[x['previous'] + ':' + x['current']] += 1
        reports[x['receipt']].append(x['wire'])
        if x['role'] == 'main_output':
            programs[x['id']].append(pair)
        if pair[1]:
            steps[x['id'], x['function'], x['step']].append(pair)
    shared = [set(v) for v in reports.values() if len(set(v)) > 1]
    return dict(all=metrics(flags), roles={k: metrics(v) for k,v in groups.items()},
                transitions=dict(changes), programs=len(programs),
                full_static=sum(all(s == 'verified' for s,g in v) for v in programs.values()),
                full_evidence=sum(all(s == 'verified' or g for s,g in v) for v in programs.values()),
                steps=len(steps), extra_steps=sum(any(s == 'unknown' for s,g in v) for v in steps.values()),
                distinct_outputs=len(reports), shared_outputs=len(shared),
                affected_inputs=sum(map(len, shared)))


def summarize(logs=D/'logs'):
    rows, slots = roster()
    links = graph_map(logs, rows)
    old = {(s['id'], int(s['function']), int(s['witness'])):s for s in slots}
    check(len(old) == len(slots), 'duplicate reference')
    baseline, result, full = {}, {}, []
    for label, group in passes(rows).items():
        data = gzip.decompress((logs/(label+'.jsonl.gz')).read_bytes()).splitlines()
        check(len(data) == len(group), 'run count')
        selected = []
        for line, r in zip(data, group, strict=True):
            rec = json.loads(line)
            profile = extract(rec, r)
            check(rec['out'] == baseline.setdefault(r['wire'], rec['out']), 'repeat')
            if label == 'unique':
                selected += [x for x in full if x['id'] == r['id']]
                continue
            for (i,w), (role,status) in sorted(profile.items()):
                ref = old.pop((r['id'], i, w))
                check((ref['role'], ref['wire'], ref['series']) == (role, r['wire'], r['series']), 'slot')
                rule = step = ''
                if r['series'] == '28':
                    h,rule,step,category,prev = links.pop((r['local'], i, w))
                    check((h,category,prev) == (r['wire'],role,ref['status']), 'reference')
                selected.append(dict(id=r['id'], wire=r['wire'], function=i, witness=w,
                    role=('helper_' if i else 'main_')+role, previous=ref['status'], current=status,
                    rule=rule, step=step, receipt=sha(rec['out'].encode())))
        if label == 'full':
            full = selected
        result[label] = aggregate(selected)
        check(result[label]['programs'] == len(group), 'empty program')
    check(not old and not links, 'unmatched targets')
    return result, full


def files():
    summary, detail = summarize()
    f = io.StringIO()
    writer = csv.DictWriter(f, list(detail[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(detail)
    return {'summary.json': (json.dumps(summary, sort_keys=True, indent=2)+'\n').encode(),
            'evidence.csv': f.getvalue().encode()}


if __name__ == '__main__':
    sys.stdout.buffer.write(files()['summary.json'])
