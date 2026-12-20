"""Replay arithmetic source certificates against freshly compiled positive fixtures."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

import equivalent
from local import compile_case


def lagrange(n):
    header = f'fn main(x: [Field; {n}], y: [Field; {n}]) -> pub Field'
    gram = f"""{header} {{
    let mut xx: Field = 0;
    let mut yy: Field = 0;
    let mut xy: Field = 0;
    for i in 0..{n} {{
        xx = xx + x[i]*x[i];
        yy = yy + y[i]*y[i];
        xy = xy + x[i]*y[i];
    }}
    xx * yy - xy * xy
}}"""
    terms = [f'(x[{i}]*y[{j}] - x[{j}]*y[{i}])' for i in range(n) for j in range(i+1, n)]
    return gram, header + ' {\n    ' + ' +\n    '.join(f'{t} * {t}' for t in terms) + '\n}'


def check(binary, artifact, source, expected):
    cmd = [binary, 'proof', 'source', artifact, source]
    raw = subprocess.check_output(cmd, timeout=30)
    r = json.loads(subprocess.check_output([*cmd, '--verify', '-'], input=raw, timeout=30))
    s = r['statement']
    if (s != json.loads(raw)['statement'] or s['schema'] != 'dovod-source-bn254-v1'
            or s['fixed'] != 'all-params' or r['status'] != 'verified'
            or r['property'] != 'total_output_agreement_with_source'
            or r['free_parameters'] != 0):
        raise ValueError(f'wrong property for {artifact}')
    for key, f in [('artifact', artifact), ('source', source)]:
        if s[key + '_sha256'] != hashlib.sha256(f.read_bytes()).hexdigest():
            raise ValueError(f'wrong digest for {f}')
    inputs, outputs = expected
    if (s['inputs'] != inputs or s['outputs'] != list(range(len(inputs), len(inputs)+outputs))):
        raise ValueError(f'wrong layout for {source}')
    result = Counter(proofs=1, outputs=outputs, constraints=r['constraint_checks'],
                     definitions=r['interned_definitions'], bytes=len(raw))
    if r.get('diagram_checks'):
        result.update(diagrams=r['diagram_checks'], nodes=r['diagram_nodes'])
    return result


def layout(name):
    group, size = name.split('_')
    n = int(size)
    coords = []
    if group in ('boolean', 'mask'):
        coords += [('bits', i) for i in range(n)]
    for variable in ('x' if group == 'linear' else 'xy'):
        coords += [(variable, i) for i in range(n)] if group == 'lagrange' else [(variable, None)]
    return [dict(name=v, index=i, boolean=v == 'bits', public=group == 'linear', witness=k)
            for k, (v, i) in enumerate(coords)], 2 if group == 'horner' else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('dovod', 'nargo'):
        parser.add_argument('--' + name, type=lambda s: Path(s).resolve(strict=True), required=True)
    args = parser.parse_args()
    totals = defaultdict(Counter)
    with tempfile.TemporaryDirectory() as tmp:
        for name, left, right in equivalent.programs():
            folder = Path(tmp)/name
            for side, program, other in [('left', left, right), ('right', right, left)]:
                d = folder/side
                a = compile_case(args, d, program)
                # The coupled left program contains a hint. Only the independent
                # reference x -> x belongs to the supported source fragment.
                if not name.startswith('linear_') or side == 'right':
                    totals['own'].update(check(args.dovod, a, d/'src/main.nr', layout(name)))
                if not name.startswith('linear_') or side == 'left':
                    ref = d/'reference.nr'
                    ref.write_text(other + '\n')
                    totals['cross'].update(check(args.dovod, a, ref, layout(name)))
            print(name, flush=True)
        for n in (2, 4, 8, 16, 24, 32, 33, 40, 48):
            name = f'lagrange_{n}'
            program, formula = lagrange(n)
            d = Path(tmp)/name
            a = compile_case(args, d, program)
            ref = d/'minors.nr'
            ref.write_text(formula + '\n')
            result = check(args.dovod, a, ref, layout(name))
            totals['lagrange'].update(result)
            print(name, dict(result), flush=True)
    for k, v in totals.items():
        print(k, dict(v))


if __name__ == '__main__':
    main()
