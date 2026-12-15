"""Rebuild archived inputs in a temporary directory, then run frozen offline checks."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
LAB = HERE.parent


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def items(raw):
    files = {}
    for line in raw.decode().splitlines():
        sha, path = line.split('  ', 1)
        require(re.fullmatch('[0-9a-f]{64}', sha) and path not in files, path)
        require(path == Path(path).as_posix() and not Path(path).is_absolute()
                and '..' not in Path(path).parts and '\\' not in path, path)
        files[path] = sha
    return files


def materialize(root):
    policy = json.loads((HERE / 'replay.json').read_bytes())
    require(list(policy) == [f'RND-{i:03}' for i in range(7, 39)], 'study list')
    files = items((HERE / 'files.sha256').read_bytes())
    for name, cfg in policy.items():
        src, dest = LAB / name, root / name
        require(not src.is_symlink(), name)
        manifest = (src / 'SHA256SUMS').read_bytes()
        require(digest(manifest) == cfg['manifest'], name)
        expected = items(manifest)
        expected['SHA256SUMS'] = cfg['manifest']
        pending = set(cfg['archives'])
        require(pending <= expected.keys(), name)
        local = set()
        for p in src.rglob('*'):
            require(not p.is_symlink(), str(p))
            if p.is_file() and '__pycache__' not in p.parts:
                local.add(p.relative_to(src).as_posix())
        require(local == expected.keys() - pending, name + ': public inventory')
        for path, sha in expected.items():
            target = dest / path
            target.parent.mkdir(parents=True, exist_ok=True)
            if path in pending:
                dep = Path(path).stem
                require(dep in policy and dep < name, path)
                base = root / dep
                names = [*items((base / 'SHA256SUMS').read_bytes()), 'SHA256SUMS']
                with zipfile.ZipFile(target, 'x') as out:
                    for key in names:
                        info = zipfile.ZipInfo(dep + '/' + key, tuple(cfg['archives'][path]))
                        info.create_system = 3
                        info.external_attr = 0o600 << 16
                        info.compress_type = zipfile.ZIP_DEFLATED
                        out.writestr(info, (base / key).read_bytes())
            else:
                content = (src / path).read_bytes()
                require(digest(content) == files.pop(name + '/' + path), str(src / path))
                for before, after in reversed(cfg['restore'].get(path, [])):
                    require(after.encode() in content, path)
                    content = content.replace(after.encode(), before.encode())
                target.write_bytes(content)
            require(digest(target.read_bytes()) == sha, name + '/' + path)
    require(not files, 'extra manifest entries')
    return policy


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('studies', nargs='*', type=int, choices=range(7, 39))
    parser.add_argument('--only-files', action='store_true', help='check bytes without running studies')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        studies = materialize(root)
        print(f'{len(studies)} study inventories verified', flush=True)
        if args.only_files:
            return
        selected = [f'RND-{n:03}' for n in args.studies] or list(studies)
        for name in selected:
            env = dict(PATH=os.environ['PATH'], HOME=folder, TMPDIR=folder, LC_ALL='C.UTF-8')
            subprocess.run([sys.executable, '-IB', 'verify.py'], cwd=root / name,
                           check=True, timeout=600, env=env)
            print(name, 'OK', flush=True)


if __name__ == '__main__':
    main()
