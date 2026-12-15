"""Reproduce only the five fixed, positive mathematical series, not arbitrary inputs."""
import argparse
import gzip
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from series import BINARY, binary, check, pack, passes, payload, roster, sha

ARGS = ['scan', 'control.json', '--fixed', 'all-params', '--targets', 'all',
        '--format', 'json', '--no-solve', '--no-refine']


def attempt(exe, args, data=None):
    with tempfile.TemporaryDirectory() as td:
        if data is not None:
            (Path(td)/'control.json').write_bytes(data)
        env = dict(HOME=td, TMPDIR=td, PATH=os.environ['PATH'], LC_ALL='C.UTF-8')
        try:
            p = subprocess.run([exe, *args], env=env, cwd=td, capture_output=True,
                               stdin=subprocess.DEVNULL, timeout=30)
            rc, out, err = p.returncode, p.stdout, p.stderr
        except subprocess.TimeoutExpired as e:
            rc, out, err = None, e.stdout or b'', e.stderr or b''
        return dict(binary=BINARY, args=args, rc=rc, out=out.decode(), err=err.decode())


def run(executable, dest):
    exe = binary(executable)
    rows, _ = roster()
    prepared = {r['id']: pack(payload(r)) for r in rows}
    dest.mkdir()
    for mode, group in passes(rows).items():
        with (dest/(mode+'.jsonl.gz')).open('xb') as raw, gzip.GzipFile(
                fileobj=raw, filename='', mode='wb', mtime=0) as log:
            for r in group:
                data = prepared[r['id']]
                rec = attempt(exe, ARGS, data)
                rec.update(id=r['id'], wire=r['wire'], input_sha=sha(data))
                log.write(pack(rec))
    for jobs in (1, 2):
        rec = attempt(exe, ['proof-dag', '--jobs', str(jobs)])
        with (dest/f'graph{jobs}.json').open('xb') as f:
            f.write(pack(rec))
    check(binary(exe) == exe, 'changed build')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('executable', type=Path)
    parser.add_argument('dest', type=Path)
    args = parser.parse_args()
    run(args.executable, args.dest)
