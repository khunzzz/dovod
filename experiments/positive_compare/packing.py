"""Paired ACIR proof replay for Noir positional conversions and upstream programs."""
import argparse
import json
import subprocess
import tempfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from local import compile_case
from strong import expected, replay, replay_coverage

UPSTREAM = [
    "bit_and",
    "bit_not",
    "bit_shifts_comptime",
    "bit_shifts_runtime",
    "bit_shifts_u128",
    "cast_regression_7776",
    "inactive_signed_bitshift",
    "inline_decompose_hint_brillig_call",
    "shift_left_rhs_value_casted_from_smaller_type",
    "shift_right_overflow",
    "signed_bitshift",
    "signed_integer_or_max",
    "simple_radix",
    "to_be_bytes",
    "to_bytes_consistent",
    "to_bytes_integration",
    "to_le_bytes",
    "unsigned_to_signed_cast",
    "u16_support",
]


def programs(previous=False):
    if previous:
        import pivot
        for group, name, src in pivot.programs(True):
            yield group, name, src, None
        for name in pivot.EXTRA:
            yield 'extra', name, None, None
        return
    for name in UPSTREAM:
        yield 'noir', name, None, None
    for kind, width, scalar in [('bits', 254, 'bool'), ('bytes', 32, 'u8')]:
        for n in range(1, width + 1):
            for order in ['le', 'be']:
                src = f'fn main(x: Field) -> pub [{scalar}; {n}] {{ x.to_{order}_{kind}() }}'
                yield kind, f'{kind}_{order}_{n}', src, n


def scan(binary, checker, artifact, agreement=None):
    plain = json.loads(subprocess.check_output([binary, 'scan', artifact, '--no-solve',
                                                '--format', 'json', '--fixed', 'all-params',
                                                '--targets', 'all'], timeout=30))
    plain_program, = plain['programs']
    first, = (c for c in plain_program['circuits'] if c['index'] == 0)
    static = {t['witness_index'] for t in first['targets'] if t['status'] == 'verified'}
    raw = subprocess.check_output([binary, 'scan', artifact, '--no-solve', '--format', 'json',
                                   '--coverage-proofs', '--fixed', 'all-params', '--targets', 'all'],
                                  timeout=30)
    report = json.loads(raw)
    if (report['schema_version'], report['target_mode'], report['fixed_mode']) != (12, 'all', 'all-params'):
        raise ValueError(f'wrong mode {artifact}')
    program, = report['programs']
    circuits = {c['index']: c for c in program['circuits']}
    items = circuits[0]['targets']
    scope = {t['witness_index']: t['category'] for t in items}
    verified = {t['witness_index'] for t in items if t['status'] == 'verified'}
    if len(scope) != len(items):
        raise ValueError(f'duplicate witness {artifact}')
    if (plain['schema_version'] != 3 or not static <= verified or
            {t['witness_index']: t['category'] for t in first['targets']} != scope):
        raise ValueError(f'static and proof-bearing scan disagree {artifact}')
    proofs, _ = replay_coverage(checker, artifact, raw, report, circuits)
    covered = {w for _, c, w in proofs if c == 0}
    outputs = {w for w, kind in scope.items() if kind == 'output'}
    strong = subprocess.run([binary, 'proof', 'strong', artifact], capture_output=True, timeout=30, check=False)
    full = bool(scope) and len(covered) == len(scope)
    if full:
        strong.check_returncode()
        replay(checker, artifact, strong.stdout,
               expected(artifact, 0, len(outputs), len(scope) - len(outputs)))
    elif (strong.returncode != 1 or strong.stdout
          or not any(msg in strong.stderr for msg in
                     (b'no strong certificate', b'local row too wide', b'requires at least one target'))):
        raise ValueError(f'unexpected strong result {artifact}: {strong.stderr[:200]}')
    counts = Counter(programs=1, nonempty=int(bool(scope)), targets=len(scope), verified=len(verified),
                     static=len(static), static_full=int(bool(scope) and len(static) == len(scope)),
                     static_outputs=len(outputs & static),
                     covered=len(covered), strong=int(full), outputs=len(outputs),
                     outputs_covered=len(outputs & covered), weak=int(bool(outputs) and outputs <= covered))
    if agreement is not None:
        counts.update(agreement(checker, artifact, counts, report['coverage_proofs']))
    return counts, scope, verified, covered, static


def compare(args, artifact, group, n, agreement=None):
    counts, scope, verified, covered, static = scan(args.dovod, args.dovod, artifact, agreement)
    if n is not None:
        if counts['outputs'] != n or not counts['weak']:
            raise ValueError(f'missing output proof {artifact}')
        if (group == 'bits' or n < 32) and not counts['strong']:
            raise ValueError(f'missing full proof {artifact}')
    if args.base:
        old, before, proven, evidence, prior = scan(args.base, args.dovod, artifact)
        if before != scope or not proven <= verified or not evidence <= covered or not prior <= static:
            raise ValueError(f'changed scope or lost proofs {artifact}')
        counts.update({'old_' + k: v for k, v in old.items()})
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('dovod', 'base', 'nargo', 'noir'):
        parser.add_argument('--' + name, type=lambda s: Path(s).resolve(strict=True),
                            required=name != 'base')
    parser.add_argument('--jobs', type=int, default=1)
    parser.add_argument('--previous', action='store_true', help='repeat the earlier 58 and 16 cases')
    args = parser.parse_args()
    totals = defaultdict(Counter)
    with tempfile.TemporaryDirectory() as tmp:
        def run(case):
            group, name, src, n = case
            artifact = compile_case(args, Path(tmp) / name, src)
            return group, name, compare(args, artifact, group, n)

        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            for group, name, result in pool.map(run, programs(args.previous)):
                totals[group].update(result)
                print(name, dict(result), flush=True)
    for group, result in totals.items():
        print('TOTAL', group, dict(result))


if __name__ == '__main__':
    main()
