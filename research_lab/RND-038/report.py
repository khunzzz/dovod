"""Join every recorded attempt before computing paired and unpaired yields."""
import csv
import io
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from corpus import D, MODES, inputs, require, sha
from runs import ARGS, encode, status, unpack


def count(selected, prior):
    complete = [i for i in range(32) if all(f'r31_{i:02}_{m}' in selected for m in MODES)]
    joint = {selected[f'r31_{i:02}_{m}'] for i in complete for m in MODES}
    unique = set(selected.values())
    return dict(built=len(selected), distinct=len(unique), duplicates=len(selected)-len(unique),
                overlap=len(unique & prior), new=len(unique - prior), both_numbers=len(complete),
                paired_new=len(joint - prior), lost_new=len(unique - prior - joint),
                by_generator={m: sum(k.endswith('_'+m) for k in selected) for m in MODES})


def build(forward, reverse):
    old, texts = inputs()
    prior = {r['acir_sha'] for r in old if r['acir_sha']}
    require(len(forward) == len(reverse) == 128, 'attempt count')
    require(encode(forward) == encode(reverse[::-1]), 'pass mismatch')
    expected = [(k, m) for k in texts for m in ARGS]
    found = {m: {} for m in ARGS}
    entries = {}
    for q, (k, m) in zip(forward, expected, strict=True):
        require(set(q) == {'id','mode','args','source','out','err','artifact','rc'} and
                (q['id'], q['mode'], q['args'], q['source']) == (k, m, ARGS[m], sha(texts[k]))
                and isinstance(q['out'], str) and isinstance(q['err'], str), (k,m))
        a = q['artifact']
        if status(q['rc'], a, q['err']) == 'built':
            found[m][k] = sha(unpack(a))
            entries[k,m] = a
    standard, enums = found['standard'], found['enums']
    both = standard.keys() & enums.keys()
    selected = enums | standard
    totals = {m: count(x, prior) for m, x in {**found, 'selected': selected}.items()}
    totals['comparison'] = dict(both=len(both), neither=len(texts)-len(selected),
        only_standard=len(standard)-len(both), only_enums=len(enums)-len(both),
        same_raw=sum(unpack(entries[k,'standard']) == unpack(entries[k,'enums']) for k in both),
        same_abi=sum(encode(entries[k,'standard']['abi']) == encode(entries[k,'enums']['abi']) for k in both))
    pairs = []
    for i in range(32):
        line = {'number': i}
        for gen in MODES:
            k = f'r31_{i:02}_{gen}'
            line[gen + '_id'] = k
            for m, mp in found.items():
                line[gen + '_' + m] = mp.get(k, 'rejected')
        pairs.append(line)
    for row in old:
        k = row['id']
        if k not in texts:
            continue
        row.update(acir_state='no_build', standard_outcome='rejected')
        if k in selected:
            m = 'standard' if k in standard else 'enums'
            row.update(acir_state='standard' if k in standard else 'control_enums',
                       standard_outcome='built' if k in standard else 'rejected',
                       acir_sha=selected[k], acir_bytes=str(len(unpack(entries[k,m]))),
                       artifact_path=f'logs/forward.jsonl#{k}:{m}:artifact')
    kept = [r['acir_sha'] for r in old if r['acir_sha']]
    totals['registry'] = dict(texts=len(old), artifacts=len(kept), distinct=len(set(kept)),
                              no_build=sum(r['acir_state']=='no_build' for r in old))
    return old, pairs, totals


def table(rows):
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode()


def outputs():
    x, y = (list(map(json.loads, (D / 'logs' / (s+'.jsonl')).read_bytes().splitlines()))
            for s in ('forward', 'reverse'))
    index, pairs, summary = build(x, y)
    return {'index.csv': table(index), 'pairs.csv': table(pairs),
            'summary.json': (json.dumps(summary, indent=2, sort_keys=True)+'\n').encode()}


if __name__ == '__main__':
    sys.stdout.buffer.write(outputs()['summary.json'])
