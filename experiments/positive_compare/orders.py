"""Reorder one compiled affine subsystem without changing the constraints."""
import argparse
import base64
from collections import Counter
import json
from pathlib import Path
from statistics import median
import subprocess
import tempfile

import bands
from compare import invoke, sha
from local import compile_case
from rings import check

SIZES = (4096, 8192, 16384)
SEEDS = (0, 2026, 1, 77)


def variants(args, root, n, control, seeds=SEEDS):
    if bands.unique(n, 9, 9 - int(control)) == control:
        raise ValueError('reference rank disagrees with the case')
    folder = root / f'{n}-{int(control)}'
    artifact = compile_case(args, folder, bands.source(n, 9, False, control))
    data = json.loads(artifact.read_text())
    code = base64.b64decode(data['bytecode'], validate=True)
    observed = set()
    for seed in seeds:
        raw = subprocess.check_output([args.permute, str(seed)], input=code, timeout=15)
        path = folder / f'rows-{seed}.json'
        path.write_text(json.dumps(dict(noir_version=data['noir_version'],
                                        bytecode=base64.b64encode(raw).decode())))
        digest = sha(path)
        if digest in observed:
            raise ValueError('duplicate permutation')
        observed.add(digest)
        yield seed, path


def strong(binary, artifact):
    raw = subprocess.check_output(
        [binary, 'scan', artifact, '--no-solve', '--targets', 'all',
         '--fixed', 'all-params', '--format', 'json'], timeout=60)
    report = json.loads(raw)
    program, = report['programs']
    circuit, = program['circuits']
    targets = circuit['targets']
    counts = Counter((t['category'], t['status']) for t in targets)
    if (report['fixed_mode'] != 'all-params' or circuit['classification'] != 'strong_determinism'
            or report['summary']['verified'] != report['summary']['targets']
            or len({t['witness_index'] for t in targets}) != 32761
            or counts != {('output', 'verified'): 1, ('intermediate', 'verified'): 32760}):
        raise ValueError('unexpected full target coverage')
    return len(targets)


def times(args, root):
    # Both builds can prove the same output with the same one-step certificate.
    (_, artifact), = variants(args, root, 8192, False, (2026,))
    claim = ['--local', '--witness', '1', '--fixed', 'all-params']
    cmd = ['proof', 'create', str(artifact), *claim]
    expected = dict(status='verified', program=0, circuit=0, witness=1, fixed='all-params',
                    artifact_sha256=sha(artifact), schema='dovod-local-bn254-v6')
    jobs = [('base', args.base), ('new', args.dovod)]
    measurements = {name: [] for name, _ in jobs}
    reference = None
    for i in range(args.timings):
        for name, binary in (jobs if i % 2 == 0 else jobs[::-1]):
            run = invoke(binary, cmd, root, 5)
            if run['status'] != 'completed':
                raise ValueError(run)
            output = run['stdout'].encode()
            if reference is None:
                reference = output
            if output != reference:
                raise ValueError('certificate differs between runs')
            receipt = json.loads(subprocess.check_output(
                [args.dovod, 'proof', 'verify', artifact, '-', *claim], input=output, timeout=10))
            if not expected.items() <= receipt.items():
                raise ValueError('invalid receipt')
            measurements[name].append(run['ns'] / 1e6)
    return {key: (min(v), median(v), max(v)) for key, v in measurements.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('nargo', 'permute', 'dovod', 'base'):
        parser.add_argument('--' + name, type=lambda s: Path(s).resolve(strict=True),
                            required=name != 'base')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--timings', type=int, metavar='REPEATS',
                      help='only measure creation for 8192 variables with seed 2026')
    mode.add_argument('--strong', action='store_true',
                      help='only check all targets for 16384 variables in each row order')
    args = parser.parse_args()
    counts = Counter()
    with tempfile.TemporaryDirectory() as tmp:
        builds = [('base', args.base), ('new', args.dovod)]
        if args.strong:
            for seed, artifact in variants(args, Path(tmp), 16384, False):
                for label, binary in builds:
                    if binary:
                        print(seed, label, strong(binary, artifact), sha(artifact), flush=True)
            return
        if args.timings is not None:
            if not args.base or args.timings <= 0:
                parser.error('timings require both builds and positive repeats')
            print('ms (min, median, max)', times(args, Path(tmp)))
            return
        for n in SIZES:
            for control in (False, True):
                for seed, artifact in variants(args, Path(tmp), n, control):
                    counts['controls' if control else 'positives'] += 1
                    for label, binary in builds:
                        if not binary:
                            continue
                        size = check(binary, args.dovod, artifact)
                        verified = bands.scan(binary, artifact)
                        if control and (size or verified):
                            raise ValueError('free shift accepted')
                        if not control and label == 'new' and not (size and verified):
                            raise ValueError(f'unproved return for {n} with seed {seed}')
                        counts[label + '_proof'] += int(bool(size))
                        counts[label + '_scan'] += int(verified)
                        print(n, control, seed, label, size, verified, sha(artifact), flush=True)
    print(dict(counts))


if __name__ == '__main__':
    main()
