"""Only the finite set of positive arithmetic controls in PLAN.md."""
from itertools import product
from hashlib import sha256
from pathlib import Path
import gzip
import json
import subprocess
import sys
import tempfile

NARGO = '4cf503b44c53438b64cd64f23e3e2ad77869388bb1047c818c4c916b61827c05'
TOOL = '6fea20f52d86d92d06bf989bdd3307054f443ba5ba4624ea814a53b8d6fec3d1'
POINTS = [(0, 0), (255, 0), (91, 172)]


def grid():
    return product((7, 38, 89, 213), (9, 54, 197), (False, True), (False, True))


def source(m, k, lit, fold):
    second = str(k) if lit else f'z ^ {k}'
    return ('#[fold]\n' if fold else '') + f'''fn mix(x: u8, y: u8) -> u16 {{
    ((x as u16) ^ (y as u16)) & {m}
}}
fn main(x: u8, y: u8) -> pub (u16, u16) {{
    let z = mix(x, y);
    (z, {second})
}}
'''


def expected(m, k, lit, x, y):
    z = (x ^ y) & m
    return z, k if lit else z ^ k


def digest(data):
    return sha256(data).hexdigest()


def checked(path, pin):
    path = Path(path).resolve(strict=True)
    if digest(path.read_bytes()) != pin:
        raise ValueError('build mismatch')
    return path


def run_one(nargo, tool, key):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)

        def command(exe, *args):
            proc = subprocess.run([exe, *args], capture_output=True, cwd=root, timeout=30,
                                  stdin=subprocess.DEVNULL, env=dict(HOME=folder, TMPDIR=folder,
                                                                    LC_ALL='C.UTF-8', NO_COLOR='1'))
            if proc.returncode or folder.encode() in proc.stdout + proc.stderr:
                raise RuntimeError((key, proc.returncode, proc.stdout[:800], proc.stderr[:800]))
            return dict(args=args, out=proc.stdout.decode(), err=proc.stderr.decode(), rc=proc.returncode)

        (root/'Nargo.toml').write_text('[package]\nname = "pair"\ntype = "bin"\nauthors = []\n')
        (root/'src').mkdir()
        (root/'src/main.nr').write_text(source(*key))
        build = command(nargo, 'compile', '--force', '--print-acir')
        path = root/'target/pair.json'
        obj = json.loads(path.read_bytes())
        artifact = {k: obj[k] for k in ('bytecode', 'noir_version', 'abi')}
        vm = []
        for x, y in POINTS:
            (root/'Prover.toml').write_text(f'x = {x}\ny = {y}\n')
            vm.append(command(nargo, 'execute'))
            if json.loads(path.read_bytes())['bytecode'] != artifact['bytecode']:
                raise ValueError('different execution input')
        (root/'control.json').write_text(json.dumps({k: artifact[k] for k in ('noir_version', 'bytecode')}))
        static = command(tool, 'scan', 'control.json', '--fixed', 'all-params', '--targets', 'all',
                         '--format', 'json', '--no-solve', '--no-refine')
        return dict(key=key, source=source(*key), build=build, artifact=artifact, vm=vm, static=static)


def capture(nargo, tool, dest):
    nargo = checked(nargo, NARGO)
    tool = checked(tool, TOOL)
    dest = Path(dest)
    dest.mkdir()
    for name, keys in [('forward', list(grid())), ('reverse', list(grid())[::-1])]:
        with (dest/(name+'.jsonl.gz')).open('xb') as f, gzip.GzipFile(filename='', fileobj=f, mode='wb', mtime=0) as g:
            for key in keys:
                row = run_one(nargo, tool, key)
                g.write((json.dumps(row, sort_keys=True, separators=(',', ':'))+'\n').encode())
    checked(nargo, NARGO)
    checked(tool, TOOL)


if __name__ == '__main__':
    capture(*sys.argv[1:])
