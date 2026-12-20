"""Positive-only, process-level comparison of field expressions."""
import argparse
import hashlib
import json
import os
import re
import resource
import signal
import struct
import subprocess
import tempfile
import time
from pathlib import Path

import coupled
import rings

P = 21888242871839275222246405745257275088548364400416034343698204186575808495617


def r1cs():
    def section(i, body):
        return struct.pack('<IQ', i, len(body)) + body

    def lc(*terms):
        return struct.pack('<I', len(terms)) + b''.join(
            struct.pack('<I', w) + k.to_bytes(32, 'little') for w, k in terms)

    header = struct.pack('<I32sIIIIQI', 32, P.to_bytes(32, 'little'), 3, 1, 1, 0, 3, 1)
    x = lc((2, 1))
    return (struct.pack('<4sII', b'r1cs', 1, 3) + section(1, header)
            + section(2, x + x + lc((0, P-10), (1, 1)))
            + section(3, struct.pack('<QQQ', 0, 1, 2)))


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def accept(name, stdout, stderr, digest, size=None):
    if name == 'nave':
        text = re.sub(rb'\x1b\[[0-9;]*m', b'', stderr)
        return (text.count(b'Checked ') == 1 and re.search(rb'Checked main\s*\n', text) is not None
                and text.count(b'All assertions verified') == 1
                and not any(s in text for s in (b'No assertions', b'Falsified', b'Unknown')))
    try:
        j = json.loads(stdout)
        if name == 'picus':
            meta = j['circuit']
            shape = [size + 2, size, 1, 1, 0] if size else [3, 1, 1, 1, 0]
            return (j['result'] == 'safe' and 'counter_example' not in j and
                    [meta[k] for k in ('wires','constraints','pub_out','pub_in','prv_in')] == shape)
        return (j['schema'] == 'dovod-prove-v1' and j['fixed'] == 'all-params'
                and j['scope'] == 'returns' and j['artifact_sha256'] == digest
                and j['verified'] == j['total'] == len(j['outputs']) == 1
                and j['status'] == j['outputs'][0]['status'] == 'verified')
    except (ValueError, KeyError, TypeError, IndexError):
        return False


MEMORY = 3 * 1024**3


def limits():
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})


def invoke(exe, args, cwd, budget, path=''):
    if not exe or not exe.is_file() or not os.access(exe, os.X_OK):
        return {'status':'unavailable'}
    cmd = [str(exe), *args]
    env = dict(PATH=path, HOME=str(cwd), TMPDIR=str(cwd), LANG='C', RAYON_NUM_THREADS='1')
    start = time.perf_counter_ns()
    try:
        p = subprocess.Popen(cmd, cwd=cwd, env=env, start_new_session=True, preexec_fn=limits,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except (OSError, subprocess.SubprocessError) as e:
        return dict(status='error', reason=str(e), cmd=cmd)
    try:
        stdout, stderr = p.communicate(timeout=budget)
        status = 'completed' if not p.returncode else 'error'
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        stdout, stderr = p.communicate()
        status = 'timeout'
    return dict(status=status, cmd=cmd, ns=time.perf_counter_ns()-start, exit=p.returncode,
                stdout=stdout.decode(errors='replace'), stderr=stderr.decode(errors='replace'))


DEFAULT = dict.fromkeys(('dovod', 'nargo', 'picus', 'nave', 'cvc5'))
NOIR = 'fn main(x: pub Field) -> pub Field { x * x + 10 }\n'
PAIR = '''fn main(x: pub Field, y: pub Field) {
    assert(x == y);
    let a = x * x + 10;
    let b = y * y + 10;
    // Safety: the call only records a verification condition.
    unsafe { verify_assert(a == b); }
}
unconstrained fn verify_assert(b: bool) { assert(b); }
'''


def benchmark(tools, budget, repeats, size=None, rotate=False, cycle=False, band_system=None):
    hashes = {k:sha(p) for k,p in tools.items() if p and p.is_file()}
    root = Path(tempfile.mkdtemp(prefix='positive-compare-')).resolve()
    if band_system:
        direct, pair, encoded = band_system(size, P)
    elif cycle:
        direct, pair, encoded = rings.system(size, P)
    else:
        direct, pair = coupled.sources(size) if size else (NOIR, PAIR)
        encoded = coupled.r1cs(size, P) if size else r1cs()
    for name, src in [('dovod', direct), ('nave', pair)]:
        folder = root/name
        (folder/'src').mkdir(parents=True)
        (folder/'src/main.nr').write_text(src)
        (folder/'Nargo.toml').write_text('[package]\nname="positive"\ntype="bin"\nauthors=[]\n[dependencies]\n')
    (root/'picus').mkdir()
    (root/'picus/positive.r1cs').write_bytes(encoded)
    bin_dir = root/'bin'
    bin_dir.mkdir()
    if tools['cvc5']:
        (bin_dir/'cvc5').symlink_to(tools['cvc5'])
    setup = invoke(tools['nargo'], ['compile'], root/'dovod', budget)
    artifact = root/'dovod/target/positive.json'
    digest = sha(artifact) if artifact.is_file() else None
    commands = dict(dovod=['prove','target/positive.json','--format','json'],
                    picus=['check','--r1cs','positive.r1cs','--format','json'],
                    nave=['formal-verify','--backend=ff-gb','--verbose=quiet'])
    runs = []
    report = dict(root=str(root), binary_sha256=hashes, budget_s=budget, repeats=repeats, address_space_bytes=MEMORY, cpu=min(os.sched_getaffinity(0)),
                  compile=setup, inputs={str(f.relative_to(root)):sha(f) for f in root.rglob('*')
                                         if f.is_file() and not f.is_symlink()}, runs=runs)
    if size:
        report['band9' if band_system else 'ring' if cycle else 'coupled'] = size
    order = list(commands)
    for i in range(repeats):
        start = i % len(order) if rotate else 0
        for name in order[start:] + order[:start]:
            args = commands[name]
            needs = [name] + {'dovod':['nargo'], 'nave':['cvc5']}.get(name, [])
            missing = [k for k in needs if k not in hashes or not os.access(tools[k],os.X_OK)]
            if missing:
                row = dict(status='unavailable', missing=missing)
            elif name == 'dovod' and (setup['status'] != 'completed' or not digest):
                row = dict(status='compile_failed')
            else:
                row = invoke(tools[name],args,root/name,budget,str(bin_dir))
                if row['status'] == 'completed':
                    ok = accept(name,row['stdout'].encode(),row['stderr'].encode(),digest,size)
                    row['status'] = 'verified' if ok else 'unconfirmed'
            row.update(tool=name, round=i+1, property='self-composition' if name=='nave' else 'returns')
            runs.append(row)
    return report


if __name__ == '__main__':
    cli = argparse.ArgumentParser()
    for k,p in DEFAULT.items():
        cli.add_argument('--'+k, type=lambda s:Path(s).resolve(), default=p)
    cli.add_argument('--coupled',type=int,choices=coupled.SIZES)
    cli.add_argument('--budget',type=int,default=5)
    cli.add_argument('--repeats',type=int,default=3)
    opts = cli.parse_args()
    if min(opts.budget,opts.repeats)<1:
        cli.error('Нужны положительные значения')
    if not any(getattr(opts,k) for k in ('dovod','picus','nave')):
        cli.error('Укажите путь хотя бы к одному анализатору')
    result = benchmark({k:getattr(opts,k) for k in DEFAULT},opts.budget,opts.repeats,opts.coupled)
    target = Path(result['root'])/'report.json'
    target.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(target)
    for row in result['runs']:
        print(row['round'],row['tool'],row['status'],row.get('ns','—'))
