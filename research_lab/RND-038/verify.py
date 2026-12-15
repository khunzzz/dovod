"""Offline replay; optional byte-for-byte comparison with a trusted pinned compiler."""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from corpus import D, require, sha
from report import outputs
from runs import PLAN, capture, unpack


def check(root):
    files = {}
    for line in (root / 'SHA256SUMS').read_text().splitlines():
        digest, name = line.split('  ', 1)
        require(name not in files, 'duplicate')
        files[name] = digest
    actual = set()
    for p in root.rglob('*'):
        require(not p.is_symlink(), 'symlink')
        if p.is_file() and p != root / 'SHA256SUMS':
            actual.add(p.relative_to(root).as_posix())
    require(actual == files.keys(), 'inventory')
    for name, digest in files.items():
        require(sha((root / name).read_bytes()) == digest, 'digest '+name)


def compare(root, expected):
    for name, data in expected.items():
        require((root / name).read_bytes() == data, 'mismatch: '+name)


def shared_bytes():
    old = (D.parent / 'RND-022/runs/standard/58_sample_comptime.json').read_bytes()
    require(sha(old) == '71d2a72435e13782a1a67ea90f5c099fa7dc1955c8c963a125bdebab4ecc6e5b', 'RND-022')
    base = unpack(json.loads(old)['artifact'])
    seen = set()
    for rec in map(json.loads, (D / 'logs/forward.jsonl').read_bytes().splitlines()):
        if rec['artifact'] and unpack(rec['artifact']) == base:
            seen.add((rec['id'], rec['mode']))
    require(len(base) == 101 and seen == {('r31_01_comptime', 'standard'),
            ('r31_01_comptime', 'enums'), ('r31_27_comptime', 'enums')}, 'shared bytes')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--nargo', type=Path)
    args = parser.parse_args()
    check(D)
    require(sha((D/'PLAN.md').read_bytes()) == PLAN, 'plan')
    files = outputs()
    compare(D, files)
    shared_bytes()
    suite = unittest.defaultTestLoader.discover(str(D), pattern='test_*.py')
    result = unittest.TextTestRunner().run(suite)
    require(result.testsRun == 13 and result.wasSuccessful() and not result.skipped, 'tests')
    if args.nargo:
        with tempfile.TemporaryDirectory() as parent:
            out = Path(parent) / 'logs'
            capture(args.nargo, out)
            compare(out, {p.name:p.read_bytes() for p in (D / 'logs').iterdir()})
            print('Two live journals matched')
    check(D)
    print(json.loads(files['summary.json'])['registry'])


if __name__ == '__main__':
    main()
