"""Reproducible ASCII/UTF-8 display inventory; no compilation or execution of texts."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

D = Path(__file__).resolve().parent
REV = '9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
MODES = ('normal','comptime')


def need(condition, why):
    if not condition:
        raise ValueError(why)


def encode(value):
    return (json.dumps(value,sort_keys=True,separators=(',',':'))+'\n').encode()


def digest(b):
    return hashlib.sha256(b).hexdigest()


def material(number):
    need(type(number) is int and 0<=number<32,'number')
    buf=b'Noir-RND031-v1\0'+number.to_bytes(4,'big')
    return hashlib.shake_256(buf).digest(1<<20)


def sequence(order):
    need(type(order) is int and order in (0,1),'order')
    tasks=[(k,m) for k in range(32) for m in MODES]
    return tasks if order==0 else tasks[::-1]


def status(rc,b):
    if rc is None:
        return 'timeout'
    if rc!=0:
        return 'error'
    try:
        text=b.decode('utf-8')
    except UnicodeDecodeError:
        return 'encoding'
    return 'text' if text.strip() else 'empty'


def design():
    return dict(revision=REV,source={k:digest((D/k).read_bytes())for k in
            ('PLAN.md','corpus.py','test_inputs.py','test_driver.py','print_ast.rs','Noir-index-030.csv')},
            inputs=[digest(material(i)) for i in range(32)],orders=[sequence(i) for i in range(2)])


def run(exe,dest,order):
    exe=exe.resolve(strict=True)
    plan=design()
    need(encode(plan)==(D/'design.json').read_bytes(),'design drift')
    pin=digest(exe.read_bytes())
    dest.mkdir()
    with (dest/'attempts.jsonl').open('xb') as log:
        for seq,(number,mode) in enumerate(sequence(order)):
            data=material(number)
            need(digest(data)==plan['inputs'][number],'input drift')
            name=f'{number:02}_{mode}'
            with tempfile.TemporaryDirectory() as td:
                env=dict(PATH=os.environ['PATH'],HOME=td,TMPDIR=td,LC_ALL='C.UTF-8',
                         RAYON_NUM_THREADS='1',NO_COLOR='1')
                try:
                    q=subprocess.run([exe,mode],input=data,cwd=td,env=env,capture_output=True,timeout=20)
                    rc,out,err=q.returncode,q.stdout,q.stderr
                except subprocess.TimeoutExpired as bad:
                    rc,out,err=None,bad.stdout or b'',bad.stderr or b''
            (dest/(name+'.txt')).open('xb').write(out)
            (dest/(name+'.err')).open('xb').write(err)
            log.write(encode(dict(number=number,mode=mode,position=seq,rc=rc,order=order,
                                  status=status(rc,out),input=digest(data),stdout=digest(out),
                                  stderr=digest(err),length=len(out),error_bytes=len(err),binary=pin)))
            log.flush()
    need(pin==digest(exe.read_bytes()),'binary drift')


if __name__=='__main__':
    if len(sys.argv)!=4:
        raise SystemExit('usage: corpus.py PRINT_AST NEW_DIRECTORY ORDER')
    run(Path(sys.argv[1]),Path(sys.argv[2]),int(sys.argv[3]))
