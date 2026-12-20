"""Prove a caller-supplied reference relation for unsigned Noir arithmetic."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from local import compile_case
from partition import programs


def spec_for(name):
    kind, width = name.split('_')
    flags = {'branch': [0], 'select': [0], 'nested': [0, 1]}.get(kind, [])
    variables = 'xy' if kind in ('div', 'rem', 'both') else 'xyz'
    start = len(flags)
    out = start + len(variables)
    cases = []
    for mask in range(1 << start):
        ops = [['x', 'y', 'q', 'r']]
        results = {'rem': ['r'], 'both': ['q', 'r']}.get(kind, ['q'])
        if kind == 'chain':
            ops.append(['q', 'z', 't', 's'])
            results = ['t']
        if (kind == 'branch' and mask == 0) or (kind == 'nested' and mask == 1):
            ops, results = [], ['z']
        if kind in ('select', 'nested') and not mask & 1:
            ops = [['x', 'z', 'q', 'r']]
        cases.append(dict(divisions=ops, outputs=[[var, out+i] for i, var in enumerate(results)]))
    return dict(bits=int(width[1:]), inputs=[[x, i+start] for i, x in enumerate(variables)],
                selectors=flags, cases=cases)


def examples():
    for group, name, source in programs():
        if group == 'generated' and '_u' in name:
            yield name, source, spec_for(name)
    for n in (8, 16, 32, 64, 128):
        for count in (3, 8, 16):
            params = ','.join(f'x{i}:u{n}' for i in range(count+1))
            expr = 'x0'
            ops = []
            for i in range(1, count+1):
                op = '/' if i % 2 else '%'
                expr = f'({expr} {op} x{i})'
                ops.append([f'x{i-1}' if i == 1 else result, f'x{i}', f'q{i}', f'r{i}'])
                result = f'q{i}' if op == '/' else f'r{i}'
            spec = dict(bits=n, inputs=[[f'x{i}', i] for i in range(count+1)], selectors=[],
                        cases=[dict(divisions=ops, outputs=[[result, count+1]])])
            yield f'cascade{count}_u{n}', f'fn main({params}) -> pub u{n} {{ {expr[1:-1]} }}', spec


def check(binary, artifact, spec, folder):
    path = folder / 'spec.json'
    path.write_text(json.dumps(spec))
    cmd = [binary, 'proof', 'reference', artifact, '--spec', path]
    raw = subprocess.check_output(cmd, timeout=30)
    proof = json.loads(raw)
    receipt = json.loads(subprocess.check_output([*cmd, '--verify', '-'], input=raw, timeout=30))
    statement = dict(schema='dovod-reference-bn254-v1', program=0, circuit=0, fixed='all-params',
                     artifact_sha256=hashlib.sha256(artifact.read_bytes()).hexdigest(), spec=spec)
    size = 0
    for case in spec['cases']:
        active = {d for _, d, _, _ in case['divisions']}
        count = 1
        for name, _ in spec['inputs']:
            count *= (1 << spec['bits']) - int(name in active)
        size += count
    if (receipt['domain_size'] != str(size) or proof['statement'] != statement or receipt['statement'] != statement or
            receipt['status'] != 'verified' or receipt['property'] != 'total_output_correctness_on_domain'
            or receipt['outputs'] != len(spec['cases'][0]['outputs'])
            or receipt['cases'] != len(spec['cases']) or receipt['constraint_checks'] == 0):
        raise ValueError(f'wrong statement for {artifact}')
    return Counter(programs=1, outputs=receipt['outputs'], cases=receipt['cases'],
                   constraints=receipt['constraint_checks'], bytes=len(raw))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('dovod', 'nargo'):
        parser.add_argument('--' + name, type=lambda s: Path(s).resolve(strict=True), required=True)
    args = parser.parse_args()
    total = Counter()
    with tempfile.TemporaryDirectory() as tmp:
        for name, src, spec in examples():
            folder = Path(tmp)/name
            result = check(args.dovod, compile_case(args, folder, src), spec, folder)
            total.update(result)
            print(name, dict(result), flush=True)
    print('TOTAL', dict(total))


if __name__ == '__main__':
    main()
