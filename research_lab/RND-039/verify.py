"""Verify the fixed series in-place, optionally repeat the run outside the archive."""
import argparse
import gzip
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capture import run
from compare import files
import masks
from series import D, check, sha


def inventory(root):
    manifest = root/'SHA256SUMS'
    expected = {}
    for line in manifest.read_text().splitlines():
        digest, name = line.split('  ', 1)
        check(name not in expected, 'duplicate file')
        expected[name] = digest
    actual = set()
    for p in root.rglob('*'):
        check(not p.is_symlink(), 'symlink')
        if p.is_file() and p != manifest:
            actual.add(p.relative_to(root).as_posix())
    check(actual == expected.keys(), 'inventory')
    for name, digest in expected.items():
        check(sha((root/name).read_bytes()) == digest, 'digest '+name)


def logs(folder):
    return {p.name: gzip.decompress(p.read_bytes()) if p.suffix == '.gz' else p.read_bytes()
            for p in folder.iterdir()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', type=Path)
    args = parser.parse_args()
    inventory(D)
    tables = files()
    tables['masks.json'] = masks.result()
    for name, raw in tables.items():
        check((D/name).read_bytes() == raw, 'table '+name)
    suite = unittest.defaultTestLoader.discover(str(D), pattern='test_*.py')
    result = unittest.TextTestRunner().run(suite)
    check(result.testsRun == 19 and result.wasSuccessful() and not result.skipped, 'tests')
    if args.live:
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)/'live'
            run(args.live, folder)
            check(logs(folder) == logs(D/'logs'), 'live replay')
            print('Matched all four uncompressed journals')
    inventory(D)
    print(json.loads(tables['summary.json'])['full']['all'])


if __name__ == '__main__':
    main()
