"""Capture this predeclared family of total polynomial controls only."""
import base64
import gzip
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
import design as d

PIN='240a7512d7ce3538587404cde6af36f53c66635661c26d19414bd737a078519e'
WARNING='warning: Return variable contains a constant value'


def output(text):
    head='[positive] Circuit witness successfully solved\n[positive] Circuit output: ('
    match=re.fullmatch(re.escape(head)+', '.join([r'(0x[0-9a-fA-F]+|[0-9]+)']*3)+r'\)\n',text)
    if not match:
        raise ValueError('output format')
    v=tuple(int(s,16 if s.startswith('0x') else 10)for s in match.groups())
    d.need(all(n<d.P for n in v),'residue')
    return v


def warnings(text):
    lines=[line for line in text.splitlines() if line.startswith('warning:')]
    w=lines.count(WARNING)
    return w,len(lines)-w


def invoke(exe,args,wd):
    env=dict(HOME=str(wd),TMPDIR=str(wd),PATH=os.environ['PATH'],NO_COLOR='1',
             RAYON_NUM_THREADS='1',LC_ALL='C.UTF-8')
    try:
        run=sp.run([exe,*args],capture_output=True,cwd=wd,env=env,
                   stdin=sp.DEVNULL,timeout=30)
        return dict(args=args,rc=run.returncode,out=run.stdout.decode(),err=run.stderr.decode())
    except sp.TimeoutExpired as exc:
        return dict(args=args,rc=None,out=(exc.stdout or b'').decode(errors='replace'),
                    err=(exc.stderr or b'').decode(errors='replace'))


def run(noir,cli,dest):
    noir=noir.resolve(strict=True)
    cli=cli.resolve(strict=True)
    def pin():
        d.need(d.sha(d.dump(d.plan()))==d.sha((d.D/'design.json').read_bytes())==PIN,'plan')
        d.need({k:d.sha((noir/k).read_bytes())for k in d.TOOLS}==d.TOOLS,'tools')
        d.need(d.sha(cli.read_bytes())==d.CLI,'historical CLI')
    pin()
    dest.mkdir()
    for case in d.cases():
        name=d.name(case)
        src=d.source(case)
        row: dict=dict(id=name,source=src,vm=[])
        with tempfile.TemporaryDirectory()as td:
            wd=Path(td)
            (wd/'src').mkdir()
            (wd/'Nargo.toml').write_text(d.TOML)
            main=wd/'src/main.nr'
            main.write_text(src)
            result=invoke(noir/'nargo',d.BUILD,wd)
            row['compile']=result
            target=wd/'target/positive.json'
            if result['rc']==0 and target.is_file():
                raw=target.read_bytes()
                obj=json.loads(raw)
                d.need(obj['noir_version']==d.VER,'version')
                row['artifact']={k:obj[k]for k in ('noir_version','bytecode','abi')}
                row['wire']=d.sha(gzip.decompress(base64.b64decode(obj['bytecode'],validate=True)))
                for x in d.points(case):
                    text='' if x is None else f'x = "{x}"\n'
                    prover=wd/'Prover.toml'
                    prover.write_text(text)
                    row['vm'].append(dict(x=x,process=invoke(noir/'noir-execute',d.VM,wd)))
                    d.need(prover.read_text()==text and target.read_bytes()==raw,'VM inputs changed')
                payload=d.dump(dict(noir_version=d.VER,bytecode=obj['bytecode']))
                control=wd/'control.json'
                control.write_bytes(payload)
                row['scan_input']=d.sha(payload)
                row['scan']=invoke(cli,d.SCAN,wd)
                d.need(control.read_bytes()==payload,'CLI input changed')
            d.need(main.read_text()==src,'source changed')
        (dest/(name+'.json')).open('xb').write(d.dump(row))
    pin()


if __name__=='__main__':
    if len(sys.argv)!=4:
        raise SystemExit('usage: trial.py NOIR_DIR PINNED_CLI NEW_DIR')
    run(*(Path(a) for a in sys.argv[1:]))
