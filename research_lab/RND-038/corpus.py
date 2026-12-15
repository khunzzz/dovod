"""Fixed RND-031 inputs. Never follow path fields supplied by CSV."""
import csv
import hashlib
import json
from pathlib import Path

D = Path(__file__).resolve().parent
OLD = '0072a604082067dcd26b3d755e216679eaaa9e218914e3ae8ae097486c42cd28'
JOURNALS = {
    'forward': 'b4c92344d3c16ce82f944f18f714d0a0edad15dc8345412f5279e7d0154d37ac',
    'reverse': '9e28d0480e327d6f050277d345509756d8c0427d46b1d448cbc4d08da0205b50',
}
MODES = ('normal', 'comptime')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def inputs(lab=D.parent):
    data = (lab / 'RND-032/index.csv').read_bytes()
    require(sha(data) == OLD, 'old index')
    old = list(csv.DictReader(data.decode().splitlines()))
    ids = {r['id']: r for r in old}
    keys = [f'r31_{i:02}_{m}' for i in range(32) for m in MODES]
    require(len(ids) == len(old) == 365 and
            {r['id'] for r in old if r['acir_state'] == 'not_attempted'} == set(keys), 'scope')
    texts, seeds = {}, {}
    for folder, pin in JOURNALS.items():
        src = lab / 'RND-031' / folder
        raw = (src / 'attempts.jsonl').read_bytes()
        require(sha(raw) == pin, folder)
        journal = list(map(json.loads, raw.splitlines()))
        order = keys if folder == 'forward' else keys[::-1]
        for key, rec in zip(order, journal, strict=True):
            stem = key[4:]
            row = ids[key]
            text = (src / (stem + '.txt')).read_bytes()
            require(f"{rec['number']:02}_{rec['mode']}" == stem and rec['status'] == 'text'
                    and rec['rc'] == 0 and row['origin'] == 'seeded_' + rec['mode']
                    and row['path'] == 'RND-031.zip!RND-031/forward/' + stem + '.txt'
                    and rec['input'] == seeds.setdefault(rec['number'], rec['input'])
                    and sha(text) == rec['stdout'] == row['source_sha']
                    and len(text) == rec['length'] == int(row['source_bytes'])
                    and texts.setdefault(key, text) == text, key)
    require(len(set(seeds.values())) == 32 and len(set(texts.values())) == 64, 'unique')
    return old, texts
