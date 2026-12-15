import sys,hashlib,re,subprocess as sp,unittest,tempfile,json
from pathlib import Path
D=Path(__file__).resolve().parent

def need(b,label):
    if not b:raise ValueError(label)

def manifest(d):
    files={}
    for line in (d/'SHA256SUMS').read_text().splitlines():
        h,k=line.split('  ',1);need(k not in files and re.fullmatch('[0-9a-f]{64}',h),k);files[k]=h
    seen=set()
    for p in d.rglob('*'):
        need(not p.is_symlink(),p)
        if p.is_file() and p!=d/'SHA256SUMS':seen.add(p.relative_to(d).as_posix())
    need(seen and seen==set(files),sorted(seen^set(files)))
    for k,h in files.items():need(hashlib.sha256((d/k).read_bytes()).hexdigest()==h,k)
    return len(files)

def rust():
    def run(args):return sp.run(args,cwd=D,timeout=90,check=True,stdout=sp.PIPE).stdout
    with tempfile.TemporaryDirectory()as tmp:
        out=Path(tmp)/'proof';test=Path(tmp)/'tests';args=['rustc','--edition','2024','-D','warnings','-C','overflow-checks=on','src/main.rs']
        run(args+['--test','-o',test]);need(b'5 passed; 0 failed' in run([test]),'rust tests');run(args+['-O','-o',out]);need(run([out])==run([out])==(D/'proof.csv').read_bytes(),'Rust receipt');print('Rust 5 tests; both outputs identical')

def main():
    need(sys.argv[1:] in ([],['--rust']),'usage');n=manifest(D);sys.path.insert(0,str(D));import audit
    for path,b in audit.outputs().items():need((D/path).read_bytes()==b,path)
    for doc in D.glob('*.md'):
        for link in re.findall(r'\]\(([^)]+)\)',doc.read_text()):
            if not link.startswith('https://'):need((D/link).is_file(),link)
    tests=unittest.TextTestRunner().run(unittest.defaultTestLoader.discover(str(D)));need(tests.wasSuccessful() and tests.testsRun==14 and not tests.skipped,'tests')
    if sys.argv[1:]:rust()
    s=json.loads((D/'summary.json').read_bytes());d=s['design'];need(n==manifest(D),'changed');print(n,'entries;',s['equations'],'equations;',s['raw'],'artifacts;',d['classes'],'functions;',d['minimum'],'points;',d['minimum_count'],'minimum sets')
if __name__=='__main__':main()
