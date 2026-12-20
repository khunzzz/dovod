"""Compare replayable ACIR return proofs on weighted cycles with known rank."""
import argparse
from collections import Counter
import hashlib
import json
from math import gcd
from pathlib import Path
import subprocess
import tempfile

from coupled import encode_rows
from local import compile_case

SIZES = (32, 64, 65, 128, 256, 1024)
ORDERS = ('plain', 'reverse', 'even', 'stride')


def edges(n, order):
    indexes = list(range(n))
    if order == 'even':
        indexes = indexes[::2] + indexes[1::2]
    elif order == 'reverse':
        indexes.reverse()
    elif order == 'stride':
        step = next(i for i in range(7, n) if gcd(n, i) == 1)
        indexes = [i * step % n for i in range(n)]
    elif order != 'plain':
        raise ValueError(order)
    return list(zip(indexes, indexes[1:] + indexes[:1]))


def source(n, order, control):
    values = ', '.join(f'x + {j}' for j in range(n))
    eqs = []
    for j, k in edges(n, order):
        # Let d[j] = a[j] - x - j. Controls require d[k] = d[j], so
        # any constant offset satisfies them. Positives require d[k] = 2*d[j].
        if control:
            eqs.append(f'    assert(a[{j}] + {k} == a[{k}] + {j});')
        else:
            eqs.append(f'    assert(2*a[{j}] + {k} == a[{k}] + x + {j*2});')
    return f"""unconstrained fn hint(x: Field) -> [Field; {n}] {{
    [{values}]
}}
fn main(x: pub Field) -> pub Field {{
    // Safety: every element is checked by the cyclic equations below.
    let a = unsafe {{ hint(x) }};
{chr(10).join(eqs)}
    a[0]
}}"""


def pair_source(n, direct):
    conditions = [line for line in direct.splitlines() if line.startswith('    assert(')]
    return '\n'.join([
        f'fn main(x: pub Field, a: [Field; {n}], b: [Field; {n}]) {{',
        *conditions,
        *(line.replace('a[', 'b[') for line in conditions),
        '    // Safety: this records a condition for formal verification.',
        '    unsafe { verify_assert(a[0] == b[0]); }',
        '}',
        'unconstrained fn verify_assert(b: bool) { assert(b); }',
        '',
    ])


def system(n, prime):
    """The direct cycle in Noir, the two-copy assertion and standalone R1CS."""
    if n not in SIZES:
        raise ValueError(n)
    direct = source(n, 'plain', False)
    def wire(i):
        return 1 if not i else i + 2

    # 2*a[i] + j = a[j] + x + 2*i. Omit zero constant terms.
    rows = []
    for i, j in edges(n, 'plain'):
        left = ([(0, j)] if j else []) + [(wire(i), 2)]
        right = ([(0, 2*i)] if i else []) + [(2, 1), (wire(j), 1)]
        rows.append((left, sorted(right)))
    return direct, pair_source(n, direct), encode_rows(rows, prime)


def check(binary, verifier, artifact):
    claim = ['--local', '--witness', '1', '--fixed', 'all-params']
    run = subprocess.run([binary, 'proof', 'create', artifact, *claim],
                         capture_output=True, timeout=15)
    if run.returncode:
        if run.returncode != 1 or run.stdout or b'no local certificate' not in run.stderr:
            raise ValueError(f'unexpected refusal for {artifact}: {run.stderr[-400:]}')
        return 0
    receipt = json.loads(subprocess.check_output(
        [verifier, 'proof', 'verify', artifact, '-', *claim], input=run.stdout, timeout=10))
    expected = dict(status='verified', program=0, circuit=0, witness=1, fixed='all-params',
                    artifact_sha256=hashlib.sha256(artifact.read_bytes()).hexdigest())
    if not expected.items() <= receipt.items():
        raise ValueError('unexpected receipt')
    return len(run.stdout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('nargo', 'dovod', 'base'):
        parser.add_argument('--' + name, type=lambda s: Path(s).resolve(strict=True),
                            required=name != 'base')
    args = parser.parse_args()
    counts = Counter()
    with tempfile.TemporaryDirectory() as tmp:
        for n in SIZES:
            for order in ORDERS:
                for control in (False, True):
                    name = f"ring{n}_{order}_{'control' if control else 'unique'}"
                    artifact = compile_case(args, Path(tmp) / name, source(n, order, control))
                    old = check(args.base, args.dovod, artifact) if args.base else None
                    new = check(args.dovod, args.dovod, artifact)
                    print(name, old, new, flush=True)
                    if control:
                        if old or new:
                            raise ValueError(f'accepted free offset for {name}')
                        counts['controls'] += 1
                    else:
                        if not new:
                            raise ValueError(f'unproved return for {name}')
                        counts['verified'] += 1
                        if old:
                            counts['base_verified'] += 1
    print(dict(counts))


if __name__ == '__main__':
    main()
