"""Capture two ordered build passes for a closed corpus, never execute outputs."""
import argparse
import base64
import gzip
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from corpus import D, inputs, require, sha

PIN = '4cf503b44c53438b64cd64f23e3e2ad77869388bb1047c818c4c916b61827c05'
VERSION = '1.0.0-rc.4+9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
PLAN = 'a9279a9ab7d18b9dacb85b9eb131f06ed39255192118feab2de014f84a733058'
TOML = '[package]\nname="native"\ntype="bin"\nauthors=[]\n[dependencies]\n'
ARGS = {'standard': ['compile', '--force'], 'enums': ['compile', '--force', '-Zenums']}
FIELDS = ('noir_version', 'abi', 'bytecode')


def encode(obj):
    return (json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':')) + '\n').encode()


def binary(exe):
    exe = exe.resolve(strict=True)
    require(sha(exe.read_bytes()) == PIN, 'nargo hash')
    return exe


def schedule(reverse):
    _, texts = inputs()
    rows = [(k, mode, t) for k, t in texts.items() for mode in ARGS]
    return rows[::-1] if reverse else rows


def unpack(a):
    require(set(a) == set(FIELDS) and a['noir_version'] == VERSION
            and isinstance(a['abi'], dict) and isinstance(a['abi'].get('parameters'), list), 'artifact')
    buf = gzip.decompress(base64.b64decode(a['bytecode'], validate=True))
    require(buf, 'empty ACIR')
    return buf


def status(rc, a, err):
    require(type(rc) is int and rc in (0, 1), 'incomplete')
    if rc == 1:
        require(a is None and re.search(r'Aborting due to [1-9]\d* previous errors?\s*$', err), 'rejection')
        return 'rejected'
    require(isinstance(a, dict), 'missing artifact')
    unpack(a)
    return 'built'


def attempt(exe, key, mode, text):
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / 'src').mkdir()
        src = root / 'src/main.nr'
        src.write_bytes(text)
        (root / 'Nargo.toml').write_text(TOML)
        env = dict(PATH=os.environ['PATH'], HOME=td, TMPDIR=td, NO_COLOR='1', RAYON_NUM_THREADS='1')
        try:
            p = subprocess.run([exe, *ARGS[mode]], cwd=td, env=env, timeout=30,
                               capture_output=True, stdin=subprocess.DEVNULL)
            rc, out, err = p.returncode, p.stdout, p.stderr
        except subprocess.TimeoutExpired as e:
            rc, out, err = None, e.stdout or b'', e.stderr or b''
        require(src.read_bytes() == text, key)
        obj = root / 'target/native.json'
        a = None
        if obj.is_file():
            parsed = json.loads(obj.read_bytes())
            a = {f: parsed[f] for f in FIELDS}
        return dict(id=key, mode=mode, source=sha(text), args=ARGS[mode], rc=rc,
                    out=out.decode(), err=err.decode(), artifact=a)


def capture(exe, dest):
    exe = binary(exe)
    require(sha((D / 'PLAN.md').read_bytes()) == PLAN, 'plan')
    dest.mkdir()
    for name, rev in [('forward', False), ('reverse', True)]:
        with (dest / (name + '.jsonl')).open('xb') as log:
            for row in schedule(rev):
                log.write(encode(attempt(exe, *row)))
                log.flush()
    binary(exe)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('nargo', type=Path)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    capture(args.nargo, args.out)
