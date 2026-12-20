"""Prove the equivalence of pairs of independently compiled positive arithmetic programs."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

import coupled
from local import compile_case


def programs():
    for n in coupled.SIZES:
        yield f'linear_{n}', coupled.sources(n)[0], 'fn main(x: pub Field) -> pub Field { x }'
    for n in (2, 3, 4, 6, 8, 12, 16, 24, 32):
        # Horner form versus separate powers, with two distinct outputs.
        header = 'fn main(x: Field, y: Field) -> pub (Field, Field)'
        left, right = [], []
        for var in ['x', 'y']:
            expr = str(n+1)
            for i in reversed(range(n)):
                expr = f'({expr} * {var} + {i+1})'
            left.append(expr)
            right.append(' + '.join(' * '.join([str(i+1)] + [var]*i) for i in range(n+1)))
        yield f'horner_{n}', *(f"{header} {{ ({', '.join(side)}) }}" for side in [left, right])
    for n in (2, 3, 4, 6, 8, 10, 12, 16):
        header = f'fn main(bits: [bool; {n}], x: Field, y: Field) -> pub Field'
        # Squaring commutes with selection by a bit.
        def choose(x, y):
            return f'if bits[0] {{ {x} }} else {{ {y} }}'
        left, right = choose('x', 'y'), choose('x*x', 'y*y')
        for i in range(1, n):
            left = f'if bits[{i}] {{ {left} }} else {{ y }}'
            right = f'if bits[{i}] {{ {right} }} else {{ y*y }}'
        yield f'boolean_{n}', f'{header} {{ let a = {left}; a*a }}', f'{header} {{ {right} }}'
    for n in (8, 16, 32, 64, 96, 128):
        header = f'fn main(bits: [bool; {n}], x: Field, y: Field) -> pub Field'
        prefix = f'let mut m: Field = 1; for i in 0..{n} {{ m = m * (bits[i] as Field); }}'
        yield (f'mask_{n}', f'{header} {{ {prefix} let t = y + m * (x-y); t*t }}',
               f'{header} {{ {prefix} y*y + m * (x*x - y*y) }}')
    for n in (4, 8, 16, 32, 64, 128, 256, 512):
        header = 'fn main(x: Field, y: Field) -> pub Field'
        # Equal seeds, then n quadratic iterations. The unreduced formal
        # degree is 2^(n+1), but the repeated subexpressions coincide.
        tail = f'for _ in 0..{n} {{ a = a * a + 1; }} a'
        yield (f'iterate_{n}', f'{header} {{ let t = x+y; let mut a = t*t; {tail} }}',
               f'{header} {{ let mut a = x*x + 2*x*y + y*y; {tail} }}')


def check(binary, a, b, name=None):
    cmd = [binary, 'proof', 'equivalent', a, b]
    raw = subprocess.check_output(cmd, timeout=30)
    proof = json.loads(raw)
    r = json.loads(subprocess.check_output([*cmd, '--verify', '-'], input=raw, timeout=30))
    s = r['statement']
    if (s != proof['statement'] or s['schema'] != 'dovod-equivalent-bn254-v1'
            or s['fixed'] != 'all-params' or not s['outputs']
            or r['status'] != 'verified' or r['property'] != 'total_output_equivalence_on_domain'):
        raise ValueError(f'wrong property: {a}')
    if name:
        group, n = name.split('_')
        bits = int(n) if group in ('boolean', 'mask') else 0
        inputs = 1 if group == 'linear' else bits + 2
        outputs = 2 if group == 'horner' else 1
        if (s['inputs'] != [[i, i] for i in range(inputs)] or
                s['outputs'] != [[inputs+i, inputs+i] for i in range(outputs)] or
                s['ranges'] != [[i, 1] for i in range(bits)] or r['free_parameters'] != [0, 0]):
            raise ValueError(f'wrong input or output mapping for {name}')
    for k, f in [('left', a), ('right', b)]:
        expected = dict(artifact_sha256=hashlib.sha256(f.read_bytes()).hexdigest(), program=0, circuit=0)
        if s[k] != expected:
            raise ValueError(f'wrong artifact: {f}')
    return Counter(pairs=1, outputs=len(s['outputs']), constraints=sum(r['constraint_checks']),
                   definitions=r['interned_definitions'], bytes=len(raw))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('dovod', 'nargo'):
        parser.add_argument('--' + name, type=lambda s: Path(s).resolve(strict=True), required=True)
    args = parser.parse_args()
    total = Counter()
    with tempfile.TemporaryDirectory() as tmp:
        for name, left, right in programs():
            folder = Path(tmp)/name
            a = compile_case(args, folder/'left', left)
            b = compile_case(args, folder/'right', right)
            result = check(args.dovod, a, b, name)
            total.update(result)
            print(name, dict(result), flush=True)
    print('TOTAL', dict(total))


if __name__ == '__main__':
    main()
