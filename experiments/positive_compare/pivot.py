"""Paired, positive ACIR checks for nonzero coefficients. Same bytes, same targets."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess
import tempfile

from local import cases, compile_case, memory_cases
from scan import replay_local
from strong import replay_coverage, expected, replay

EXTRA = """
assert assert_statement bool_not bool_or conditional_regression_421
conditional_regression_547 conditional_regression_661 conditional_regression_short_circuit
conditional_regression_underflow if_else_chain signed_arithmetic signed_comparison
signed_division signed_inactive_division_by_zero u128_type u16_support
""".split()


def programs(original):
    if original:
        for _, name, src in [*cases(), *memory_cases()]:
            yield 'original', name, src
        return
    for name in EXTRA:
        yield 'noir', name, None
    yield 'positive', 'literal', 'fn main(x: Field) -> pub bool { assert(x == 3); x==10 }'
    yield 'positive', 'forbid', 'fn main(x: Field) -> pub Field { if x == 3 { assert(false); } x+1 }'
    yield 'positive', 'indirect', 'fn main(x: Field, y: Field) -> pub bool { assert(x+y==7); x+y==6 }'
    yield 'positive', 'inverse', 'fn main(x: u8) -> pub Field { 1 / ((x as Field) + 1) }'
    yield 'control', 'permit', 'fn main(x: Field) -> pub bool { x == 3 }'
    for name, expr, out, inside in [('offset', 'x as Field', 256, 255),
                                     ('sum', '(x as Field) + 2 * (y as Field)', 766, 765),
                                     ('odd', '2*(x as Field) + 6*(y as Field)', 41, 42)]:
        args = 'x: u8, y: u8' if 'y' in expr else 'x: u8'
        for group, value in [('positive', out), ('control', inside)]:
            yield group, name + str(value), f'fn main({args}) -> pub bool {{ ({expr}) == {value} }}'


def scan(binary, checker, artifact):
    raw = subprocess.check_output(
        [binary, 'scan', artifact, '--no-solve', '--format', 'json',
         '--fixed', 'all-params', '--targets', 'all', '--coverage-proofs', '--local-proofs'],
        timeout=15)
    doc = json.loads(raw)
    if (doc['schema_version'], doc['fixed_mode'], doc['target_mode']) != (12, 'all-params', 'all'):
        raise ValueError('unexpected coverage mode')
    program, = doc['programs']
    circuits = {c['index']: c for c in program['circuits']}
    items = {(0, i, t['witness_index']): t for i, c in circuits.items() for t in c['targets']}
    scope = {k: t['category'] for k, t in items.items()}
    states = {k: (t['status'], t['decided_by']) for k, t in items.items()}
    verified = {k for k, v in states.items() if v[0] == 'verified'}
    if len(scope) != doc['summary']['targets'] or len(verified) != doc['summary']['verified']:
        raise ValueError(f'bad summary for {artifact}')
    local = replay_local(checker, artifact, raw, doc, states)
    covered, _ = replay_coverage(checker, artifact, raw, doc, circuits)
    main = {k for k in scope if k[1] == 0}
    complete = bool(main) and main <= verified
    if main and complete != (circuits[0]['classification'] == 'strong_determinism'):
        raise ValueError('inconsistent full classification')
    main_proof = next((p for p in doc['coverage_proofs'] if p['statement']['circuit'] == 0), None)
    pivots = sum(isinstance(s, dict) and 'pivot' in s for s in (main_proof or {}).get('steps', []))
    stats = Counter(programs=1, empty=int(not main), targets=len(main),
                    verified=len(main & verified), certified=len(main & covered),
                    complete=int(complete), pivots=pivots, returns_replayed=len(local),
                    coverage_replayed=len(doc['coverage_proofs']))
    return scope, verified, covered, local, stats


def check(args, artifact, group):
    scope, verified, covered, local, after = scan(args.dovod, args.dovod, artifact)
    if args.base:
        prior, old_verified, old_covered, old_local, before = scan(args.base, args.dovod, artifact)
        if (scope != prior or not old_verified <= verified or not old_covered <= covered
                or not old_local <= local):
            raise ValueError(f'changed scope or lost evidence for {artifact}')
        for k in ('verified', 'certified', 'complete', 'returns_replayed', 'coverage_replayed'):
            after['old_' + k] = before[k]
    if group == 'control' and (after['complete'] or after['certified'] + 1 != after['targets']):
        raise ValueError(f'unexpected control result for {artifact}')
    if group == 'positive' and not after['complete']:
        raise ValueError(f'missing complete proof for {artifact}')
    if after['certified'] == after['targets'] and after['targets']:
        raw = subprocess.check_output([args.dovod, 'proof', 'strong', artifact], timeout=15)
        outputs = sum(category == 'output' for (_, i, _), category in scope.items() if i == 0)
        goal = expected(artifact, 0, outputs, after['targets'] - outputs)
        replay(args.dovod, artifact, raw, goal)
        after['strong_replayed'] += 1
    return after


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('dovod', 'base', 'nargo', 'noir'):
        parser.add_argument('--' + name, type=lambda s: Path(s).resolve(strict=True),
                            required=name != 'base')
    parser.add_argument('--original', action='store_true', help='use the earlier 58 programs')
    args = parser.parse_args()
    totals = defaultdict(Counter)
    with tempfile.TemporaryDirectory() as tmp:
        for group, name, src in programs(args.original):
            artifact = compile_case(args, Path(tmp) / name, src)
            result = check(args, artifact, group)
            totals[group].update(result)
            print(name, dict(result), flush=True)
    for group, counts in totals.items():
        print('TOTAL', group, dict(counts))


if __name__ == '__main__':
    main()
