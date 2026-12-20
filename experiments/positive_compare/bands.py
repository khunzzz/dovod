"""Check ACIR return uniqueness against a small independent recurrence."""
import argparse
from collections import Counter
import json
from pathlib import Path
import random
from statistics import median
import subprocess
import tempfile

from compare import P, invoke, sha
from local import compile_case
from rings import check, pair_source
from coupled import encode_rows

SIZES = (32, 65, 128, 256, 1024)
WIDTHS = (3, 4, 6, 9)


def unique(n, width, diagonal):
    """d[i] = sum(previous width-1 terms) / diagonal, with period n.

    The state has width-1 coordinates. Compute the image of its standard
    basis after a period, then test det(T**n-I) in the ACIR scalar field.
    This uses no ACIR rows, witness indices or DOVOD elimination order.
    """
    k = width - 1
    state = [[int(i == j) for j in range(k)] for i in range(k)]
    scale = pow(diagonal, -1, P)
    for _ in range(n):
        new = [scale * sum(column) % P for column in zip(*state)]
        state = state[1:] + [new]
    # Fraction-free Bareiss determinant over the integers. Reduce only
    # the final determinant mod P to avoid divisions in the field.
    for i in range(k):
        state[i][i] -= 1
    previous = 1
    for j in range(k - 1):
        pivot = next((i for i in range(j, k) if state[i][j]), None)
        if pivot is None:
            return False
        state[j], state[pivot] = state[pivot], state[j]
        for i in range(j + 1, k):
            for col in range(j + 1, k):
                num = state[i][col] * state[j][j] - state[i][j] * state[j][col]
                value, remainder = divmod(num, previous)
                if remainder:
                    raise ArithmeticError('inexact determinant division')
                state[i][col] = value
        previous = state[j][j]
    return state[-1][-1] % P != 0


def source(n, width, shuffled, control):
    perm = list(range(n))
    if shuffled:
        random.Random(2026).shuffle(perm)
    values = ', '.join(f'x + {j}' for j in range(n))
    rows = []
    for j, k in enumerate(perm):
        prev = [perm[(j-i) % n] for i in range(1, width)]
        coeff = width - int(control)
        lhs = f'{coeff}*a[{k}] + {sum(prev)}'
        rhs = ' + '.join([f'a[{i}]' for i in prev] + ([] if control else ['x']) + [str(coeff*k)])
        rows.append(f'    assert({lhs} == {rhs});')
    return f"""unconstrained fn hint(x: Field) -> [Field; {n}] {{
    [{values}]
}}
fn main(x: pub Field) -> pub Field {{
    // Safety: every element is checked by the equations below.
    let a = unsafe {{ hint(x) }};
{chr(10).join(rows)}
    a[0]
}}"""


def system(n, prime):
    """Width nine, direct order, one output, common input x."""
    if n not in SIZES or prime != P or not unique(n, 9, 9):
        raise ValueError(n)
    direct = source(n, 9, False, False)

    def wire(i):
        return 1 if not i else i + 2

    rows = []
    for i in range(n):
        prev = [(i-j) % n for j in range(1, 9)]
        left = [(0, sum(prev)), (wire(i), 9)]
        right = ([(0, 9*i)] if i else []) + [(2, 1)] + [(wire(k), 1) for k in prev]
        rows.append((left, sorted(right)))
    return direct, pair_source(n, direct), encode_rows(rows, prime)


def scan(binary, artifact):
    raw = subprocess.check_output([binary, 'scan', artifact, '--no-solve', '--format', 'json',
                                   '--targets', 'returns', '--fixed', 'all-params'], timeout=15)
    report = json.loads(raw)
    program, = report['programs']
    circuit, = program['circuits']
    output, = circuit['targets']
    if (report['summary']['targets'] != 1 or output['witness_index'] != 1
            or output['status'] not in ('unknown', 'verified')):
        raise ValueError(f'unexpected scan outcome for {artifact}')
    return output['status'] == 'verified'


def timing(binary, artifact, repeats, shuffled):
    """Alternate creation and replay of the same proof in fresh processes."""
    digest = sha(artifact)
    claim = ['--local', '--witness', '1', '--fixed', 'all-params']
    create = ['proof', 'create', str(artifact), *claim]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        proof = root / 'certificate.json'
        reference = subprocess.check_output([binary, *create], timeout=15)
        proof.write_bytes(reference)
        data = json.loads(reference)
        expected = dict(program=0, circuit=0, witness=1, fixed='all-params', artifact_sha256=digest)
        if (not expected.items() <= data.items() or data.get('schema') != 'dovod-local-bn254-v6'
                or data.get('steps') != [{'sparse_rank': [[1, 1537 if shuffled else 2042]]}]):
            raise ValueError('unexpected proof for the 1024 x 9 benchmark')
        verify = ['proof', 'verify', str(artifact), str(proof), *claim]
        jobs = [('create', create), ('verify', verify)]
        times = {key: [] for key, _ in jobs}
        for i in range(repeats):
            for key, cmd in (jobs if i % 2 == 0 else jobs[::-1]):
                run = invoke(binary, cmd, root, 5)
                if run['status'] != 'completed':
                    raise ValueError(run)
                if key == 'create':
                    if run['stdout'].encode() != reference:
                        raise ValueError('changed certificate')
                elif not dict(expected, status='verified').items() <= json.loads(run['stdout']).items():
                    raise ValueError('unexpected receipt')
                times[key].append(run['ns'] / 1e6)
    return {k: (min(v), median(v), max(v)) for k, v in times.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('nargo', 'dovod', 'base'):
        parser.add_argument('--' + name, type=lambda s: Path(s).resolve(strict=True),
                            required=name != 'base')
    parser.add_argument('--timings', type=int, metavar='REPEATS',
                        help='only measure creation and replay for 1024 x 9 in both orders')
    args = parser.parse_args()
    counts = Counter()
    with tempfile.TemporaryDirectory() as tmp:
        if args.timings is not None:
            if args.timings <= 0 or args.base:
                parser.error('timings require positive repeats and only the new binary')
            for shuffled in (False, True):
                artifact = compile_case(args, Path(tmp) / str(shuffled),
                                        source(1024, 9, shuffled, False))
                print('shuffled', shuffled, 'ms (min, median, max)',
                      timing(args.dovod, artifact, args.timings, shuffled))
            return
        for n in SIZES:
            for width in WIDTHS:
                if not unique(n, width, width) or unique(n, width, width - 1):
                    raise ValueError(f'unexpected reference rank for {n} x {width}')
                for shuffled in (False, True):
                    for control in (False, True):
                        name = f"band{n}_{width}_{int(shuffled)}_{int(control)}"
                        code = source(n, width, shuffled, control)
                        artifact = compile_case(args, Path(tmp) / name, code)
                        results = {}
                        for label, binary in [('base', args.base), ('new', args.dovod)]:
                            if not binary:
                                continue
                            size = check(binary, args.dovod, artifact)
                            verified = scan(binary, artifact)
                            if control and (size or verified):
                                raise ValueError(f'free offset accepted for {name} by {label}')
                            if not control and label == 'new' and not (size and verified):
                                raise ValueError(f'missing result for {name}')
                            results[label] = dict(bytes=size, verified=verified)
                            counts[label + '_proof'] += int(bool(size))
                            counts[label + '_scan'] += int(verified)
                        counts['controls' if control else 'positives'] += 1
                        print(name, results, flush=True)
    print(dict(counts))


if __name__ == '__main__':
    main()
