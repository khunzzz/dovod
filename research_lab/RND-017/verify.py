from pathlib import Path
import hashlib,sys,tempfile,subprocess as sp,unittest,json,re
D=Path(__file__).resolve().parent

def need(b,why):
    if not b:raise ValueError(why)

def manifest(d):
    files={}
    for line in (d/'SHA256SUMS').read_text().splitlines():
        h,k=line.split('  ',1);need(re.fullmatch('[0-9a-f]{64}',h) and k not in files,k);files[k]=h
    seen=set()
    for f in d.rglob('*'):
        need(not f.is_symlink(),f)
        if f.is_file() and f!=d/'SHA256SUMS':seen.add(f.relative_to(d).as_posix())
    need(seen and seen==set(files),sorted(seen^set(files)))
    for name,h in files.items():need(hashlib.sha256((d/name).read_bytes()).hexdigest()==h,name)
    return len(files)

def rust():
    def call(args):return sp.run(args,cwd=D,timeout=60,check=True,capture_output=True).stdout
    with tempfile.TemporaryDirectory()as tmp:
        bin=Path(tmp)/'receipt';test=Path(tmp)/'tests';flags=['rustc','--edition','2024','-D','warnings','-C','overflow-checks=on','src/main.rs']
        call(flags+['--test','-o',test]);need(b'3 passed; 0 failed' in call([test]),'rust tests');call(flags+['-O','-o',bin]);need(call([bin])==call([bin])==(D/'proof.csv').read_bytes(),'Rust certificate')
        print('Rust: 3 tests; both receipts identical')

def main():
    need(sys.argv[1:] in ([],['--rust']),'usage');n=manifest(D);sys.path.insert(0,str(D));import report
    for f in D.glob('*.md'):
        for ref in re.findall(r'\]\(([^)]+)\)',f.read_text()):
            if not ref.startswith('https://'):need((D/ref).is_file(),ref)
    for path,data in report.make().items():need(data==(D/path).read_bytes(),path)
    import index17
    need(index17.render()==(D/'index.csv').read_bytes(),'index.csv')
    tests=unittest.TextTestRunner().run(unittest.defaultTestLoader.discover(str(D)));need(tests.wasSuccessful() and tests.testsRun==12 and not tests.skipped,'tests')
    if sys.argv[1:]:rust()
    z=report.summary();need(n==manifest(D),'changed');print(n,'manifest entries',z['standard'],z['control'],z['full_index'])
if __name__=='__main__':main()
