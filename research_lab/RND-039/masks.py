"""Additional question: what can a whole normalized report identify?"""
from collections import Counter, defaultdict
import csv
import gzip
import io
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare import extract
from series import D, LAB, check, passes, roster, sha

PIN = '225555179bee6d1ff9c18916085b4320bc3c29c6b9f3064d5fc7bd5dfd0cfae1'


def bound(values):
    groups = defaultdict(Counter)
    for out, flag, mask in values:
        check(flag in ('0','1') and mask and set(mask) <= {'0','1'}, 'mask')
        groups[out, flag][mask] += 1
    maximum = 0
    mixed = []
    for (out, flag), counts in groups.items():
        maximum += max(counts.values())
        if len(counts) > 1:
            mixed.append(dict(receipt=sha(out.encode()), warned=flag, counts=dict(counts)))
    return dict(texts=len(values), groups=len(groups), maximum=maximum,
                mixed_groups=len(mixed), mixed=mixed)


def analyze():
    raw = (LAB/'RND-036/samples.csv').read_bytes()
    check(sha(raw) == PIN, 'labels')
    ref = {r['id']: r for r in csv.DictReader(io.StringIO(raw.decode()))}
    rows, _ = roster()
    records = gzip.decompress((D/'logs/full.jsonl.gz').read_bytes()).splitlines()
    by_id, by_wire = {}, {}
    for row, line in zip(rows, records, strict=True):
        q = json.loads(line)
        slots = extract(q, row)
        r = ref.pop(row['id'])
        width = sum(i == 0 and role == 'output' for (i,w),(role,s) in slots.items())
        check(width == len(r['mask']) == int(r['width']), 'width')
        check(all(r[k] == row[k] for k in ('wire','mode','series','warned')), 'pair')
        values = (q['out'], r['warned'], r['mask'])
        check(by_wire.setdefault(r['wire'], values) == values, 'inconsistent repeats')
        by_id[r['id']] = values
    check(not ref, 'unmatched labels')
    return {key: bound([by_id[r['id']] for r in group]) for key,group in passes(rows).items()}


def result():
    return (json.dumps(analyze(), sort_keys=True, indent=2)+'\n').encode()


if __name__ == '__main__':
    sys.stdout.buffer.write(result())
