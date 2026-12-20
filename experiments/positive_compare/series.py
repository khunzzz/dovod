"""Repeat the positive comparison and check DOVOD's local evidence separately."""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median

import bands
import compare
import coupled
import rings


def replay(report, binary, budget):
    folder = Path(report['root']) / 'dovod'
    digest = compare.sha(folder / 'target/positive.json')
    checked = 0
    for row in report['runs']:
        if row['tool'] != 'dovod' or row['status'] != 'verified':
            continue
        item, = json.loads(row['stdout'])['outputs']
        if item['method'] != 'local':
            continue
        if (item['program'], item['circuit'], item['witness']) != (0, 0, 1):
            raise ValueError('unexpected return layout')
        file = folder / 'output.proof.json'
        file.write_text(json.dumps(item['proof']))
        row['replay'] = compare.invoke(
            binary, ['proof', 'verify', 'target/positive.json', file.name,
                     '--local', '--fixed', 'all-params', '--witness', '1'], folder, budget)
        receipt = row['replay']
        expected = dict(status='verified', program=0, circuit=0, witness=1,
                        artifact_sha256=digest, fixed='all-params', schema=item['proof']['schema'])
        if receipt['status'] != 'completed' or not expected.items() <= json.loads(receipt['stdout']).items():
            raise ValueError('failed independent replay')
        checked += 1
    return checked


def summary(rows):
    counts = Counter(row['status'] for row in rows)
    # A timeout never makes the median look better.
    if rows and counts['verified'] == len(rows):
        return f"{len(rows)} verified, {median(r['ns'] for r in rows) / 1e6:.2f} ms"
    return dict(counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in compare.DEFAULT:
        parser.add_argument('--' + name, type=lambda s: Path(s).resolve(strict=True), required=True)
    family = parser.add_mutually_exclusive_group()
    family.add_argument('--bands', action='store_true', help='use width-nine systems in direct order')
    family.add_argument('--rings', action='store_true', help='use sparse cycles in direct order')
    parser.add_argument('--repeats', type=int, default=9)
    parser.add_argument('--budget', type=int, default=5)
    opts = parser.parse_args()
    if opts.repeats <= 0 or opts.repeats % 3 or opts.budget <= 0:
        parser.error('use a positive budget and a positive multiple of three rounds')
    tools = {k: getattr(opts, k) for k in compare.DEFAULT}
    sizes = bands.SIZES if opts.bands else rings.SIZES if opts.rings else (None, *coupled.SIZES)
    for size in sizes:
        report = compare.benchmark(tools, opts.budget, opts.repeats, size, rotate=True,
                                   cycle=opts.rings, band_system=bands.system if opts.bands else None)
        dest = Path(report['root']) / 'report.json'
        dest.write_text(json.dumps(report, indent=2))
        print(size or 'square', dest, flush=True)
        for name in ('dovod', 'picus', 'nave'):
            rows = [r for r in report['runs'] if r['tool'] == name]
            print(name, summary(rows))
        if report['compile']['status'] == 'completed':
            print('replayed', replay(report, tools['dovod'], opts.budget))
            dest.write_text(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
