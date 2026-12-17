"""Check two-build CSV logs. No compilation, network access or ACIR analysis."""
import argparse
import csv
import json
import re
import sys

FIELDS = 'repo revision package_sha256 selected first second rc1 rc2 acir1 acir2 abi1 abi2 exact_repeat'.split()


def digest(text, size=64):
    return len(text) == size and re.fullmatch('[0-9a-f]+', text) is not None


def summarize(stream, repos):
    reader = csv.DictReader(stream, strict=True)
    if reader.fieldnames != FIELDS:
        raise ValueError('unexpected pairs.csv header')
    seen, found, artifacts = set(), set(), set()
    stats = dict(selected=0, repeated=0, failed=0, different=0)
    for row in reader:
        if None in row or None in row.values():
            raise ValueError(f'line {reader.line_num}: malformed row')
        repo = row['repo']
        if repo not in repos:
            continue
        key = (repo, row['revision'], row['package_sha256'])
        if not digest(key[1], 40) or not digest(key[2]):
            raise ValueError(f'line {reader.line_num}: malformed key')
        if key in seen:
            raise ValueError(f'line {reader.line_num}: duplicate package')
        seen.add(key)
        if row['selected'] == '0':
            continue
        if row['selected'] != '1':
            raise ValueError(f'line {reader.line_num}: expected selected=0 or 1')
        stats['selected'] += 1
        found.add(repo)
        for i, label in enumerate(('first', 'second'), 1):
            status, rc = row[label], int(row[f'rc{i}'])
            if status not in ('built', 'nonzero') or (status == 'built') != (rc == 0):
                raise ValueError(f'line {reader.line_num}: inconsistent build status')
            if rc == 0 and not all(digest(row[f'{k}{i}']) for k in ('acir', 'abi')):
                raise ValueError(f'line {reader.line_num}: missing artifact digest')
        if row['first'] != 'built' or row['second'] != 'built':
            if row['exact_repeat'] not in ('', '0'):
                raise ValueError(f'line {reader.line_num}: repeat on failed build')
            stats['failed'] += 1
            continue
        same = all(row[k+'1'] == row[k+'2'] for k in ('acir', 'abi'))
        if row['exact_repeat'] != str(int(same)):
            raise ValueError(f'line {reader.line_num}: repeat contradicts digests')
        if same:
            stats['repeated'] += 1
            artifacts.add(row['acir1'])
        else:
            stats['different'] += 1
    if not repos or found != repos:
        raise ValueError('no selected packages for one or more requested repositories')
    return dict(stats, unique_acir=len(artifacts))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repos', nargs='+', help='exact repo column values')
    try:
        print(json.dumps(summarize(sys.stdin, set(parser.parse_args().repos)), sort_keys=True))
    except (ValueError, csv.Error) as error:
        parser.error(str(error))
