"""Measure full function coverage, replay every certificate and keep empty goals separate."""
import argparse
from collections import Counter, defaultdict
from itertools import chain
import json
from pathlib import Path
import subprocess
import tempfile

from compare import sha
from local import cases, compile_case, memory_cases
from orders import SIZES, variants
from scan import replay_local


def replay(binary, artifact, raw, statement, scan_proof=None):
    cmd = [binary, 'proof', 'strong', artifact, '--verify', '-', '--program',
           str(statement['program']), '--circuit', str(statement['circuit'])]
    if scan_proof is not None:
        cmd.append('--from-scan')
    proof = scan_proof if scan_proof is not None else json.loads(raw)
    receipt = json.loads(subprocess.check_output(cmd, input=raw, timeout=15))
    # Omitted operations are reconstructed from ACIR by the verifier.
    # Their presence alone needs v3, even with only linear steps.
    tower = tower_version(proof)
    sites = functional_sites(proof, receipt)
    if uses_branch(proof):
        statement = dict(statement, schema='dovod-strong-bn254-v10')
    elif sites:
        statement = dict(statement, schema='dovod-strong-bn254-v9')
    elif tower:
        statement = dict(statement, schema=f'dovod-strong-bn254-v{tower}')
    elif uses_partition_version(proof):
        statement = dict(statement, schema='dovod-strong-bn254-v5')
    elif uses_packing_version(proof):
        statement = dict(statement, schema='dovod-strong-bn254-v4')
    elif uses_pivot_version(proof) or receipt.get('omitted_black_boxes'):
        statement = dict(statement, schema='dovod-strong-bn254-v3')
    elif any(isinstance(s, dict) and 'indicator' in s for s in proof['steps']):
        statement = dict(statement, schema='dovod-strong-bn254-v2')
    total = statement['outputs'] + statement['intermediates']
    if (not total or proof['statement'] != statement
            or receipt['status'] != 'verified' or receipt['targets'] != total
            or receipt['classification'] != 'strong_determinism' or receipt['statement'] != statement):
        raise ValueError(f'incorrect replay receipt for {artifact}')


def expected(artifact, circuit, outputs, intermediates):
    return dict(schema='dovod-strong-bn254-v1', program=0, circuit=circuit, fixed='all-params',
                artifact_sha256=sha(artifact), outputs=outputs, intermediates=intermediates)


def functional_sites(proof, receipt):
    sites = sorted(s['functional'] for s in proof['steps'] if isinstance(s, dict) and 'functional' in s)
    if (sites != receipt.get('functional_black_boxes', []) or len(set(sites)) != len(sites)
            or set(sites).intersection(receipt.get('omitted_black_boxes', []))):
        raise ValueError('inconsistent functional operations')
    return sites


def tower_version(proof):
    version = None
    for steps in [proof['steps'], *(d[1] for d in proof.get('dependencies', []))]:
        for step in steps:
            if not isinstance(step, dict):
                continue
            if 'monic_tower' in step:
                if any('reduce' in block for block in step['monic_tower']):
                    return 8
                version = 7
            elif 'quadratic_tower' in step and not version:
                version = 6
    return version


def uses_branch(proof):
    return any(isinstance(s, dict) and 'branch' in s
               for steps in [proof['steps'], *(d[1] for d in proof.get('dependencies', []))]
               for s in steps)


def uses_partition_version(proof):
    return any(isinstance(s, dict) and 'partition' in s
               for steps in [proof['steps'], *(d[1] for d in proof.get('dependencies', []))]
               for s in steps)


def uses_packing_version(proof):
    vocabulary = {'canonical', 'digits', 'forward', 'gap'}
    return any(isinstance(s, dict) and not vocabulary.isdisjoint(s)
               for steps in [proof['steps'], *(d[1] for d in proof.get('dependencies', []))]
               for s in steps)


def uses_pivot_version(proof):
    if any(isinstance(s, dict) and 'pivot' in s for s in proof['steps']):
        return True
    return any(isinstance(s, dict) and ('indicator' in s or 'pivot' in s)
               for _, steps in proof.get('dependencies', []) for s in steps)


def replay_coverage(binary, artifact, raw, report, circuits):
    seen = set()
    proved = set()
    indicators = 0
    for proof in report['coverage_proofs']:
        i = proof['statement']['circuit']
        c = circuits[i]
        wires = {t['witness_index']: t for t in c['targets']}
        out = sum(t['category'] == 'output' for t in wires.values())
        goal = expected(artifact, i, out, len(wires) - out)
        tower = tower_version(proof)
        goal['schema'] = (f'dovod-coverage-bn254-v{tower - 1}' if tower
                          else 'dovod-coverage-bn254-v4' if uses_partition_version(proof)
                          else 'dovod-coverage-bn254-v3' if uses_packing_version(proof)
                          else 'dovod-coverage-bn254-v2' if uses_pivot_version(proof)
                          else 'dovod-coverage-bn254-v1')
        covered = proof['covered']
        if (i in seen or not covered or covered != sorted(set(covered))
                or any(wires[w]['status'] != 'verified' for w in covered)):
            raise ValueError(f'invalid coverage in circuit {i} of {artifact}')
        seen.add(i)
        proved.update((0, i, w) for w in covered)
        remaining = sorted(set(wires) - set(covered))
        if i == 0:
            indicators = sum(isinstance(step, dict) and 'indicator' in step for step in proof['steps'])
        cmd = [binary, 'proof', 'coverage', artifact, '--verify', '-', '--from-scan',
               '--program', '0', '--circuit', str(i), '--witness', str(covered[-1])]
        receipt = json.loads(subprocess.check_output(cmd, input=raw, timeout=15))
        sites = functional_sites(proof, receipt)
        if uses_branch(proof):
            goal['schema'] = 'dovod-coverage-bn254-v9'
        elif sites:
            goal['schema'] = 'dovod-coverage-bn254-v8'
        if (proof['statement'] != goal or receipt['status'] != 'verified' or receipt['statement'] != goal
                or receipt['targets'] != len(wires) or receipt['covered'] != covered
                or receipt['remaining'] != remaining or receipt['complete'] != (not remaining)
                or (not remaining and c['classification'] != 'strong_determinism')):
            raise ValueError(f'incorrect coverage receipt in {artifact}')
    for i, c in circuits.items():
        for t in c['targets']:
            if t['decided_by'] == 'coverage_proof' and (0, i, t['witness_index']) not in proved:
                raise ValueError('missing proof for reported witness')
    return proved, indicators


def measure(binary, artifact, coverage=False):
    counts = Counter(programs=1)
    scopes = []
    verified = {}
    evidence = {}
    covered = {}
    modes = [(3, 'default', []), (10, 'local', ['--local-proofs']),
             (11, 'strong', ['--strong-proofs']),
             (11, 'combined', ['--strong-proofs', '--local-proofs'])]
    if coverage:
        modes.extend([(12, 'coverage', ['--coverage-proofs']),
                      (12, 'joint', ['--coverage-proofs', '--local-proofs'])])
    for schema, label, flag in modes:
        raw = subprocess.check_output(
            [binary, 'scan', artifact, '--format', 'json', '--no-solve',
             '--targets', 'all', '--fixed', 'all-params', *flag], timeout=15)
        report = json.loads(raw)
        if (report['schema_version'], report['target_mode'], report['fixed_mode']) != (
                schema, 'all', 'all-params'):
            raise ValueError('unexpected scan mode')
        program, = report['programs']
        circuits = {c['index']: c for c in program['circuits']}
        targets = {(i, t['witness_index']): t['category']
                   for i, c in circuits.items() for t in c['targets']}
        if len(targets) != report['summary']['targets']:
            raise ValueError('incomplete target list')
        scopes.append(targets)
        main = circuits[0]
        if schema == 3:
            counts['empty'] += int(not main['targets'])
            counts['main_targets'] += len(main['targets'])
        states = {(0, i, t['witness_index']): (t['status'], t['decided_by'])
                  for i, c in circuits.items() for t in c['targets']}
        verified[label] = {k for k, v in states.items() if v[0] == 'verified'}
        if '--local-proofs' in flag:
            evidence[label] = replay_local(binary, artifact, raw, report, states)
            counts[label + '_returns_replayed'] += len(evidence[label])
        counts[label] += int(bool(main['targets']) and main['classification'] == 'strong_determinism')
        counts[label + '_verified'] += sum(t['status'] == 'verified' for t in main['targets'])
        if schema == 12:
            covered[label], indicators = replay_coverage(binary, artifact, raw, report, circuits)
            counts[label + '_certificates'] += len(report['coverage_proofs'])
            counts[label + '_covered_main'] += sum(i == 0 for _, i, _ in covered[label])
            counts[label + '_indicators'] += indicators
            # This labels the residuals for the experiment only. No proof
            # or decision depends on a name attached by the compiler.
            unverified = [t for t in main['targets'] if t['status'] != 'verified']
            counts[label + '_unknown_invert'] += sum(
                t['status'] == 'unknown' and t['category'] == 'intermediate'
                and any(o['kind'] == 'brillig_simple_output' and
                        o.get('function_name') == 'directive_invert' for o in t['origins'])
                for t in unverified)
            counts[label + '_unverified'] += len(unverified)
        if schema != 11:
            continue
        proofs = set()
        for proof in report['strong_proofs']:
            i = proof['statement']['circuit']
            c = circuits[i]
            out = sum(t['category'] == 'output' for t in c['targets'])
            goal = expected(artifact, i, out, len(c['targets']) - out)
            if (i in proofs or c['classification'] != 'strong_determinism'
                    or any(t['status'] != 'verified' for t in c['targets'])):
                raise ValueError(f'invalid coverage for {artifact} circuit {i}')
            replay(binary, artifact, raw, goal, proof)
            proofs.add(i)
        counts[label + '_main_replayed'] += int(0 in proofs)
        counts[label + '_other_replayed'] += len(proofs - {0})
        for i, c in circuits.items():
            if i not in proofs and any(t['decided_by'] == 'strong_proof' for t in c['targets']):
                raise ValueError('target without proof')
    if evidence['local'] != evidence['combined']:
        raise ValueError('return evidence changed in combined mode')
    if not (verified['default'] | verified['local'] | verified['strong']) <= verified['combined']:
        raise ValueError(f'combined scan lost a target for {artifact}')
    if coverage:
        if covered['coverage'] != covered['joint'] or evidence['local'] != evidence['joint']:
            raise ValueError('combining proof modes changed evidence')
        if not (verified['combined'] | verified['coverage']) <= verified['joint']:
            raise ValueError(f'coverage scan lost a target for {artifact}')
    if any(s != scopes[0] for s in scopes):
        raise ValueError('different targets across scans')
    return counts


def bands(args, root):
    totals = Counter()
    for n in SIZES:
        for control in (False, True):
            for seed, artifact in variants(args, root, n, control):
                run = subprocess.run([args.dovod, 'proof', 'strong', artifact],
                                     timeout=15, capture_output=True)
                if control:
                    if (run.returncode != 1 or run.stdout or
                            b'no strong certificate' not in run.stderr):
                        raise ValueError(f'unexpected control result for {n} seed {seed}')
                    totals['controls'] += 1
                    continue
                run.check_returncode()
                goal = expected(artifact, 0, 1, 2*n - 8)
                replay(args.dovod, artifact, run.stdout, goal)
                proof = json.loads(run.stdout)
                if proof['steps'] != [{'sparse_rank': [[1, 2*n - 6]]}]:
                    raise ValueError(f'unexpected step for {n}')
                print(n, seed, len(run.stdout), goal['intermediates'] + 1, flush=True)
                totals['verified'] += 1
    print(dict(totals))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('nargo', 'dovod'):
        parser.add_argument('--' + name, type=lambda s: Path(s).resolve(strict=True), required=True)
    family = parser.add_mutually_exclusive_group(required=True)
    family.add_argument('--noir', type=lambda s: Path(s).resolve(strict=True))
    family.add_argument('--permute', type=lambda s: Path(s).resolve(strict=True))
    parser.add_argument('--coverage', action='store_true', help='also replay coverage on Noir cases')
    args = parser.parse_args()
    if args.coverage and args.permute:
        parser.error('--coverage requires --noir')
    with tempfile.TemporaryDirectory() as tmp:
        if args.permute:
            return bands(args, Path(tmp))
        totals = defaultdict(Counter)
        for group, name, source in chain(cases(), memory_cases()):
            artifact = compile_case(args, Path(tmp) / name, source)
            counts = measure(args.dovod, artifact, args.coverage)
            if args.coverage and group in ('cast', 'mixed', 'transfer'):
                hints = 2 if group == 'transfer' else 1
                if (counts['joint_covered_main'] != counts['main_targets'] - hints
                        or counts['joint_indicators'] != hints or counts['joint'] != 0
                        or counts['joint_unverified'] != hints or counts['joint_unknown_invert'] != hints):
                    raise ValueError(f'unexpected cast coverage for {name}')
            totals[group].update(counts)
            print(name, dict(counts), flush=True)
        for group, counts in totals.items():
            print(group, dict(counts))
        print('total', dict(sum(totals.values(), Counter())))


if __name__ == '__main__':
    main()
