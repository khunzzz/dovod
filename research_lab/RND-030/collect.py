"""Build the pinned triples and retain compilation and VM outcomes separately."""
import base64
import gzip
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
import series as s

PIN = 'b2fe12b61a1ac74eb6a231c521ad4c758393073fff43369c953f1ba2c931a2b6'
BUILD = ['compile','--force','--print-acir']
VM = ['-a','target/positive.json','-p','Prover.toml']


def decode(text):
    scalar = r'(0x[0-9a-fA-F]+|[0-9]+)'
    prefix = '[positive] Circuit witness successfully solved\n[positive] Circuit output: ('
    match = re.fullmatch(re.escape(prefix)+', '.join([scalar]*3)+r'\)\n',text)
    if not match:
        raise ValueError('output format')
    values = tuple(int(v,16 if v.startswith('0x') else 10) for v in match.groups())
    s.need(all(k<s.P for k in values),'field range')
    return values


def invoke(exe,args,wd):
    env = dict(PATH=os.environ['PATH'],TMPDIR=str(wd),HOME=str(wd),LC_ALL='C.UTF-8',
               RAYON_NUM_THREADS='1',NO_COLOR='1')
    r = subprocess.run([exe,*args],cwd=wd,capture_output=True,timeout=30,
                       stdin=subprocess.DEVNULL,env=env)
    return dict(args=args,rc=r.returncode,out=r.stdout.decode(),err=r.stderr.decode())


def check(row,c):
    s.need(row['src']==s.source(*c),'wrong source')
    s.need(row['id']==s.name(*c),'id')
    build = row['build']
    s.need(build['args']==BUILD and build['rc']==0 and not build['err'],'compile')
    obj = row['artifact']
    s.need(obj['noir_version']==s.NOIR,'version')
    raw = gzip.decompress(base64.b64decode(obj['bytecode'],validate=True))
    for run,pt in zip(row['vm'],s.POINTS,strict=True):
        proc = run['process']
        s.need(tuple(run['point'])==pt and proc['args']==VM and proc['rc']==0 and not proc['err'],'execution')
        result = decode(proc['out'])
        s.need(result==s.chain(*c,pt)==s.closed(*c,pt) and s.back(*c,result)==pt,'triple')
    return s.sha(raw)


def collect(home,dest):
    home=home.resolve(strict=True)
    def pin():
        s.need(s.sha(s.dump(s.plan()))==PIN==s.sha((s.D/'design.json').read_bytes()),'design')
        s.need({k:s.sha((home/k).read_bytes()) for k in s.TOOLS}==s.TOOLS,'toolchain')
    pin()
    dest.mkdir()
    for case in s.cases():
        row: dict = dict(id=s.name(*case),src=s.source(*case),vm=[])
        with tempfile.TemporaryDirectory() as td:
            wd = Path(td)
            (wd/'src').mkdir()
            (wd/'Nargo.toml').write_text(s.TOML)
            file = wd/'src/main.nr'
            file.write_text(row['src'])
            row['build'] = invoke(home/'nargo',BUILD,wd)
            if row['build']['rc']==0:
                target=wd/'target/positive.json'
                raw=target.read_bytes()
                obj=json.loads(raw)
                row['artifact']={k:obj[k] for k in ('noir_version','abi','bytecode')}
                for point in s.POINTS:
                    text=''.join(f'{k} = "{x}"\n' for k,x in zip('xyz',point,strict=True))
                    prover=wd/'Prover.toml'
                    prover.write_text(text)
                    row['vm'].append(dict(point=point,process=invoke(home/'noir-execute',VM,wd)))
                    s.need(prover.read_text()==text and target.read_bytes()==raw,'inputs')
            s.need(file.read_text()==row['src'],'source')
        (dest/(row['id']+'.json')).open('xb').write(s.dump(row))
    pin()


def audit(dest):
    files = sorted(dest.iterdir())
    s.need([p.name for p in files]==sorted(s.name(*c)+'.json'for c in s.cases()),'inventory')
    digests=[]
    for c in s.cases():
        row=json.loads((dest/(s.name(*c)+'.json')).read_bytes())
        digests.append(check(row,c))
    print('programs, distinct ACIR, VM, values:',len(files),len(set(digests)),len(files)*len(s.POINTS),3*len(files)*len(s.POINTS))


if __name__=='__main__':
    if len(sys.argv)==3:
        collect(Path(sys.argv[1]),Path(sys.argv[2]))
        audit(Path(sys.argv[2]))
    else:
        audit(s.D/'data')
