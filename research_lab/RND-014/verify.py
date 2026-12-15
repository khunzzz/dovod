"""Offline receipt checker; --rust rebuilds the fixed proof producer."""
from pathlib import Path
import hashlib,json,re,sys,unittest,subprocess,tempfile
D=Path(__file__).resolve().parent
PIN='d61490d0711e260c224796fd9aa257d76d26d8bc24a94f1e3b3ec0013b3eb650'

def expect(b,why):
    if not b: raise ValueError(why)

def manifest(d):
    items={}
    for line in (d/'SHA256SUMS').read_text().splitlines():
        h,k=line.split('  ',1);expect(re.fullmatch('[0-9a-f]{64}',h) and k not in items,k);items[k]=h
    actual=set()
    for p in d.rglob('*'):
        expect(not p.is_symlink(),str(p))
        if p.is_file() and p!=d/'SHA256SUMS':actual.add(p.relative_to(d).as_posix())
    expect(actual and actual==set(items),sorted(actual.symmetric_difference(items)))
    for k,v in items.items():expect(hashlib.sha256((d/k).read_bytes()).hexdigest()==v,k)
    return len(items)

def rebuild():
    with tempfile.TemporaryDirectory() as td:
        tests=Path(td)/'tests';binpath=Path(td)/'proof'
        def run(args):return subprocess.run(args,cwd=D,check=True,timeout=60,capture_output=True).stdout
        opts=['rustc','--edition','2024','-D','warnings','-C','overflow-checks=on','src/main.rs']
        run(opts+['--test','-o',tests]);msg=run([tests]);expect(b'4 passed; 0 failed' in msg,'Rust tests')
        run(opts+['-O','-o',binpath]);expect(run([binpath])==run([binpath])==(D/'proof.csv').read_bytes(),'Rust replay')
        print('Rust: 4 tests; both generated receipts match every byte')

def main():
    count=manifest(D);sys.path.insert(0,str(D))
    dat=D/'data';h=hashlib.sha256()
    for p in sorted(dat.rglob('*')):
        if p.is_file():h.update(p.relative_to(dat).as_posix().encode()+b'\0'+hashlib.sha256(p.read_bytes()).digest())
    expect(h.hexdigest()==PIN,'primary inputs')
    from identity import validate
    result=validate((D/'proof.csv').read_text().splitlines());expect(json.loads((D/'summary.json').read_bytes())==result,'summary')
    for p in D.glob('*.md'):
        for ref in re.findall(r'\]\(([^)]+)\)',p.read_text()):
            if not ref.startswith('https://'):expect((D/ref).is_file(),ref)
    res=unittest.TextTestRunner().run(unittest.defaultTestLoader.discover(str(D)))
    expect(res.wasSuccessful() and res.testsRun==6 and not res.skipped,'tests')
    expect(sys.argv[1:] in ([],['--rust']),'usage: verify.py [--rust]')
    if sys.argv[1:]:rebuild()
    expect(count==manifest(D),'mutated files');print(count,'manifest entries;', {k:v for k,v in result.items() if k!='cases'})
if __name__=='__main__':main()
