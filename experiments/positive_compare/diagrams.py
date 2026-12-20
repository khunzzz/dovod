"""Positive identities with large expanded support, with optional same-input baseline."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

import source
from local import compile_case

WIDTHS = (8, 12, 16, 24, 32, 48, 64, 96, 128)


def fold(header, terms, end='m'):
    body = ''.join(f'    m = m * ({v});\n' for v in terms)
    return header + ' {\n    let mut m: Field = 1;\n' + body + '    ' + end + '\n}'


def zero_mask(n):
    header = f'fn main(b: [bool; {n}], x: Field, y: Field) -> pub Field'
    terms = [f'1 - (b[{i}] as Field)' for i in range(n)]
    return (fold(header, terms, 'let t = y + m * (x-y); t*t'),
            fold(header, reversed(terms), 'y*y + m * (x*x - y*y)'))


def cases():
    for n in WIDTHS:
        header = f'fn main(x: [Field; {n}]) -> pub Field'
        plus = [f'x[{i}] + {i+2}' for i in range(n)]
        minus = [f'x[{i}] - {i+2}' for i in range(n)]
        squares = [f'x[{i}] * x[{i}] - {(i+2)**2}' for i in range(n)]
        yield 'reverse', n, fold(header, plus), fold(header, reversed(plus))
        yield 'squares', n, fold(header, squares), fold(header, plus + minus)
        yield 'choose', n, *zero_mask(n)


def layout(group, n):
    coords = ([('b', i) for i in range(n)] + [('x', None), ('y', None)]
              if group == 'choose' else [('x', i) for i in range(n)])
    return [dict(name=v, index=i, boolean=v == 'b', public=False, witness=k)
            for k, (v, i) in enumerate(coords)], 1


def baseline(binary, artifact, ref, expected):
    try:
        source.check(binary, artifact, ref, expected)
    except subprocess.CalledProcessError as e:
        if e.returncode != 1:
            raise
        return 'unproved'
    return 'verified'


def control(binary, artifact, ref, group, n):
    """Rebind a valid certificate after changing a single term in the reference."""
    cmd = [binary, 'proof', 'source', artifact]
    proof = json.loads(subprocess.check_output([*cmd, ref], timeout=30))
    formula = ref.read_text()
    if group == 'choose':
        changed = formula.replace(f'b[{n-1}]', f'b[{n-2}]', 1)
        output = n+2
    else:
        changed = formula.replace('x[0] + 2', 'x[0] + 3', 1)
        output = n
    bad = ref.with_name('changed.nr')
    bad.write_text(changed)
    proof['statement']['source_sha256'] = hashlib.sha256(bad.read_bytes()).hexdigest()
    r = subprocess.run([*cmd, bad, '--verify', '-'], input=json.dumps(proof), timeout=30,
                       text=True, capture_output=True)
    if (r.returncode != 1 or r.stdout or
            f'source identity unproved for w{output}' not in r.stderr.splitlines()):
        raise ValueError(f'expected identity rejection for {bad}: {r.stderr[:200]}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('dovod', 'nargo', 'baseline'):
        parser.add_argument('--' + name, type=lambda s: Path(s).resolve(strict=True),
                            required=name != 'baseline')
    args = parser.parse_args()
    total, previous = Counter(), Counter()
    with tempfile.TemporaryDirectory() as tmp:
        for group, n, program, formula in cases():
            d = Path(tmp)/f'{group}_{n}'
            a = compile_case(args, d, program)
            ref = d/'reference.nr'
            ref.write_text(formula + '\n')
            expected = layout(group, n)
            if args.baseline:
                previous[baseline(args.baseline, a, ref, expected)] += 1
            r = source.check(args.dovod, a, ref, expected)
            control(args.dovod, a, ref, group, n)
            r.update(rejected=1)
            print(group, n, dict(r), flush=True)
            total.update(r)
    if args.baseline:
        print('BASELINE', dict(previous))
    print('TOTAL', dict(total))


if __name__ == '__main__':
    main()
