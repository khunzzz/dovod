"""Serial compiler replay. No analyzer or witness execution."""
import base64
import gzip
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from selection import HERE, IDS, NARGO, TOML, extract, validate, require, dump, sha

SCRIPTS = ('PROTOCOL.md','selection.py','replay.py','verify.py','test_replay.py')
COMMANDS = {'compile':['compile','--force','--print-acir','--deny-warnings'],'info':['info']}


def warnings(*streams):
    plain = re.sub(rb'\x1b\[[0-9;]*m',b'',b'\n'.join(streams))
    return len(re.findall(rb'(?im)^[ \t]*warning(?:\[[^\]\n]*\])?\s*:',plain))


def count(s):
    rows = re.findall(rb'\|\s*algebra\s*\|\s*main\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|',s)
    require(len(rows)==1 and int(rows[0][1])==0 and int(rows[0][0])>0,'info table')
    return int(rows[0][0])


def success(record):
    return record['rc']==0 and record['error'] is None


def pack(b):
    return base64.b64encode(gzip.compress(b,mtime=0)).decode()


def call(folder, nargo, args):
    env = {'HOME':str(folder),'TMPDIR':str(folder),'RAYON_NUM_THREADS':'1',
           'NO_COLOR':'1','PATH':os.environ['PATH']}
    rc, error, stdout, stderr = None,None,b'',b''
    try:
        cp = subprocess.run([str(nargo),*args],cwd=folder,env=env,capture_output=True,
                            stdin=subprocess.DEVNULL,timeout=40)
        rc,stdout,stderr = cp.returncode,cp.stdout,cp.stderr
    except subprocess.TimeoutExpired as exc:
        stdout,stderr,error = exc.stdout or b'',exc.stderr or b'','timeout'
    except OSError as exc:
        error = repr(exc)
    target = folder/'target/algebra.json'
    return dict(args=args,rc=rc,error=error,stdout=pack(stdout),stderr=pack(stderr),
                artifact=pack(target.read_bytes()) if target.is_file() else None)


def run(name):
    require(re.fullmatch(r'series(?:-[a-z0-9]+)?',name),'fresh series name')
    nargo = Path(os.environ['NARGO']).resolve(strict=True)
    require(sha(nargo.read_bytes())==NARGO,'compiler sha256')
    scratch = Path(os.environ['TMPDIR']).resolve(strict=True)
    meta,raw = extract()
    validate(meta,raw)
    dest = HERE/name
    dest.mkdir()
    (dest/'attempts').mkdir()
    (dest/'before').mkdir()
    for filename in SCRIPTS:
        (dest/'before'/(filename+'.txt')).write_bytes((HERE/filename).read_bytes())
    (dest/'selection.json').write_bytes(dump(meta))
    (dest/'static.jsonl').write_bytes(raw)
    (dest/'Nargo.toml.txt').write_bytes(TOML)
    (dest/'run.json').write_bytes(dump(dict(nargo=str(nargo),sha256=NARGO,commands=COMMANDS,
                                         python=sys.version,ids=list(IDS),threads=1,timeout=40)))
    before = {str(p.relative_to(dest)):sha(p.read_bytes()) for p in dest.rglob('*') if p.is_file()}
    (dest/'before.json').write_bytes(dump(before))
    print('Pre-run SHA256:',sha(dump(before)),flush=True)
    for key in IDS:
        with tempfile.TemporaryDirectory(dir=scratch,prefix='rnd007-') as td:
            folder = Path(td)
            (folder/'src').mkdir()
            (folder/'Nargo.toml').write_bytes(TOML)
            src = folder/'src/main.nr'
            src.write_bytes(meta['cases'][key]['A']['source'].encode())
            record = dict(id=key,source_sha256=sha(src.read_bytes()))
            require(record['source_sha256']==meta['cases'][key]['A']['nr_sha256'],key)
            for label,args in COMMANDS.items():
                record[label] = call(folder,nargo,args)
                (dest/'attempts'/(key+'.json')).write_bytes(dump(record))
                if not success(record[label]):
                    print('Failed',key,label,flush=True)
                    break
    require(sha(nargo.read_bytes())==NARGO,'compiler changed')
    from verify import finish
    finish(dest)


if __name__=='__main__':
    run(sys.argv[1] if len(sys.argv)>1 else 'series')
