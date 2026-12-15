"""Fixed published positive controls; no arbitrary cases or executable selection."""
import base64
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path

D = Path(__file__).resolve().parent
LAB = D.parent
VERSION = '1.0.0-rc.4+9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
BINARY = '6fea20f52d86d92d06bf989bdd3307054f443ba5ba4624ea814a53b8d6fec3d1'
PINS = {
    'RND-039/PLAN.md': 'c92f5c305f684f6f058f523280ae28976cd272ef7bb12d414ff8fe20e21af1b8',
    'RND-033/inputs.json': '56ce4676c549d08470c4eb22205f85d2189401bf5d5c70d9c25e411124d8fd9a',
    'RND-033/programs.csv': '493bea43cd613cf1606d0c0060a869f991825fd01e6e612eab90fd019371ae1a',
    'RND-033/targets.csv': '44b2b24d43e388e686ae1b105b13345c3c3504930f7fe7a97a533581cc83aadb',
    'RND-037/build.json': '5c488185930e528cb199dfe1c478d7f1255efb933954ec79060326c9e5f187c0',
}


def check(ok, key):
    if not ok:
        raise ValueError(key)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def pack(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n').encode()


def binary(path):
    p = path.resolve(strict=True)
    check(sha(p.read_bytes()) == BINARY, 'binary')
    return p


def read(name):
    check(name in PINS, 'unknown file')
    p = LAB / name
    check(p.resolve() == p, name)
    b = p.read_bytes()
    check(sha(b) == PINS[name], name)
    return b


upstream = json.loads(read('RND-033/inputs.json'))
check(not upstream.keys() & PINS.keys(), 'overlap')
PINS.update(upstream)


def table(name):
    return list(csv.DictReader(io.StringIO(read(name).decode())))


def roster():
    read('RND-039/PLAN.md')
    check(json.loads(read('RND-037/build.json'))['binary'] == BINARY, 'build')
    rows = table('RND-033/programs.csv')
    slots = table('RND-033/targets.csv')
    check(len({r['id'] for r in rows}) == len(rows) == 161, 'programs')
    check(len({r['wire'] for r in rows}) == 159, 'ACIR')
    return rows, slots


def artifact_path(row):
    n, k = int(row['series']), row['local']
    if n == 23:
        return f"RND-022/runs/{row['mode']}/{k}.json"
    if n == 28:
        if row['id'].startswith('012_b_'):
            return f'RND-009/series/{k}.json'
        if row['id'].startswith('014_'):
            return f'RND-014/data/log/{k}/object.json'
        if row['id'].startswith('015_'):
            return f'RND-015/data/{k}/object.json'
        n = 24
    return f'RND-{n:03}/data/{k}.json'


def payload(row):
    path = artifact_path(row)
    q = json.loads(read(path))
    a = q.get('artifact', q)
    check(a.get('noir_version', a.get('version')) == VERSION, 'version')
    raw = gzip.decompress(base64.b64decode(a['bytecode'], validate=True))
    check(sha(raw) == row['wire'], 'wire')
    return dict(noir_version=VERSION, bytecode=a['bytecode'])


def passes(rows):
    chosen = {}
    for r in rows:
        chosen.setdefault(r['wire'], r)
    return {'full': rows, 'unique': list(chosen.values())[::-1]}
