import sys,tempfile,hashlib,unittest,json,re,subprocess as sp
from pathlib import Path
D=Path(__file__).resolve().parent

def require(ok,label):
    if not ok:raise ValueError(label)

def manifest(d):
    expected={}
    for row in (d/'SHA256SUMS').read_text().splitlines():
        h,name=row.split('  ',1);require(name not in expected and re.fullmatch('[0-9a-f]{64}',h),name);expected[name]=h
    actual=set()
    for p in d.rglob('*'):
        require(not p.is_symlink(),p)
        if p.is_file() and p!=d/'SHA256SUMS':actual.add(p.relative_to(d).as_posix())
    require(actual and actual==set(expected),actual ^ set(expected))
    for name,h in expected.items():require(hashlib.sha256((d/name).read_bytes()).hexdigest()==h,name)
    return len(actual)

def rust():
    def call(args):return sp.run(args,cwd=D,timeout=60,capture_output=True,check=True).stdout
    with tempfile.TemporaryDirectory()as td:
        binpath=Path(td)/'matrices';test=Path(td)/'tests'
        cmd=['rustc','-D','warnings','--edition','2024','-C','overflow-checks=on','src/main.rs']
        call(cmd+['--test','-o',test]);require(b'3 passed; 0 failed' in call([test]),'Rust tests')
        call(cmd+['-O','-o',binpath]);require(call([binpath])==call([binpath])==(D/'proof.csv').read_bytes(),'Rust receipt')
        q=sp.run([binpath,'out-of-scope'],capture_output=True,timeout=10);require(q.returncode and not q.stdout,'unexpected external inputs')
        print('Rust: 3 tests and two identical receipts')

def main():
    n=manifest(D);sys.path.insert(0,str(D));import audit,pathdet,count
    require(sys.argv[1:] in ([],['--rust']),'verify.py [--rust]')
    for p in D.glob('*.md'):
        for ref in re.findall(r'\]\(([^)]+)\)',p.read_text()):
            if not ref.startswith('https://'):require((D/ref).is_file(),ref)
    tests=unittest.defaultTestLoader.discover(str(D));report=unittest.TextTestRunner().run(tests)
    require(report.wasSuccessful() and not report.skipped and report.testsRun==8,'tests')
    if sys.argv[1:]:rust()
    info=audit.summary();extra=count.all_counts()
    for name,data in [('summary',info),('path',pathdet.analyse()),('count',extra)]:
        require((D/(name+'.json')).read_bytes()==(json.dumps(data,sort_keys=True,indent=2)+'\n').encode(),name)
    require(manifest(D)==n,'manifest changed');print(n,'entries',info,'path census:',sum(e['zeros']for e in extra),sum(e['seen']for e in extra))
if __name__=='__main__':main()
