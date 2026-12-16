"""Only the finite set of positive arithmetic controls in PLAN.md."""
from itertools import product
from hashlib import sha256
from pathlib import Path
import gzip
import json
import subprocess
import sys
import tempfile

NARGO = '4cf503b44c53438b64cd64f23e3e2ad77869388bb1047c818c4c916b61827c05'
TOOL = '6fea20f52d86d92d06bf989bdd3307054f443ba5ba4624ea814a53b8d6fec3d1'
POINTS = [(0, 0), (255, 0), (91, 172)]


def grid():
    return product((7, 38, 89, 213), (9, 54, 197), (False, True), (False, True))


def source(m, k, lit, fold):
    second = str(k) if lit else f'z ^ {k}'
    return ('#[fold]\n' if fold else '') + f'''fn mix(x: u8, y: u8) -> u16 {{
    ((x as u16) ^ (y as u16)) & {m}
}}
fn main(x: u8, y: u8) -> pub (u16, u16) {{
    let z = mix(x, y);
    (z, {second})
}}
'''


def expected(m, k, lit, x, y):
    z = (x ^ y) & m
    return z, k if lit else z ^ k


def digest(data):
    return sha256(data).hexdigest()

import base64
from collections import Counter
import csv
import gzip
import io
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent / "RND-041/raw"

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
    data = pinned(name+'.jsonl.gz', PINS[name])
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