"""Portable consistency check. Does not require a Git checkout or Nargo."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest

BASE = Path(__file__).resolve().parent

def require(ok, name):
    if not ok:
        raise ValueError(name)

def files(root):
    expected = {}
    for line in (root/'SHA256SUMS').read_text(encoding='utf-8').splitlines():
        digest, name = line.split('  ', 1)
        require(name not in expected and re.fullmatch('[0-9a-f]{64}', digest), name)
        expected[name] = digest
    actual = set()
    for p in root.rglob('*'):
        name = p.relative_to(root).as_posix()
        require(not p.is_symlink(), name)
        if p.is_file() and name != 'SHA256SUMS':
            actual.add(name)
    require(actual and actual == set(expected), sorted(actual ^ set(expected)))
    for name in sorted(actual):
        require(hashlib.sha256((root/name).read_bytes()).hexdigest() == expected[name], name)
    return len(actual)

def link(rows):
    import follow
    log = BASE/'control/repeat.jsonl'
    ver, compile_record, obj, *runs = [json.loads(line) for line in log.read_bytes().splitlines()]
    row, = [r for r in rows if r['id'] == follow.ID]
    src = follow.fetch()
    require(row['source'] == src['source'] and ver['version']['rc'] == 0, 'identity')
    require(ver['toml'] == follow.sha(follow.ref('plan')['toml'].encode()), 'manifest')
    for mode in ('H', 'T'):
        require(row['logs'][mode] == follow.PINS[mode], mode)
    require(row['logs']['separate'] == follow.sha(log.read_bytes()), 'control/repeat.jsonl')
    for obs, record, arg in zip(row['items'], runs, src['points'], strict=True):
        require(record['x'] == obs['x'] == arg['input']['x'], 'input')
        require(follow.output(record['run']['out']) == obs['separate'] == arg['y'], 'output')
        require(pow(obs['separate'],9,follow.P) == obs['x'], 'inverse')

def main():
    count = files(BASE)
    sys.path.insert(0, str(BASE))
    import domains, confirm, follow
    for path in BASE.glob('*.md'):
        for ref in re.findall(r'\]\(([^)]+)\)', path.read_text(encoding='utf-8')):
            if not ref.startswith('https://'):
                require((BASE/ref).is_file(), ref)
    for script in ('pairs','bridge','domains','confirm','follow','distinct'):
        subprocess.run([sys.executable, '-E', '-s', '-B', str(BASE/(script+'.py')), 'check'], cwd=BASE, stdout=subprocess.DEVNULL, check=True)
    r = domains.load()
    link(r)
    c = confirm.rebuild()
    a = domains.derive(r)
    require(a['points'] == c['distinct_full'] and a['public'] == c['distinct_public'], 'counts')
    require(a['repeat'] == follow.check()['control'] == c['checked']['separate'], 'repeat')
    require(a['R_original'] == c['checked']['R'] and a['H'] == c['checked']['H'] and a['T'] == c['checked']['T'], 'history')
    suite = unittest.defaultTestLoader.discover(str(BASE))
    res = unittest.TextTestRunner().run(suite)
    require(res.wasSuccessful() and not res.skipped and res.testsRun >= 21, 'test failure')
    require(files(BASE) == count, 'modified during verification')
    print('OK', count, 'manifest entries;', res.testsRun, 'tests;', c)

if __name__ == '__main__':
    main()
