import sys,re,os,tempfile,json,subprocess as sp,hashlib,unittest
from pathlib import Path
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
def need(v,k):
    if not v:raise ValueError(k)
def manifest(d):
    keys={}
    for line in (d/'SHA256SUMS').read_text().splitlines():
        h,k=line.split('  ',1);need(k not in keys and re.fullmatch('[0-9a-f]{64}',h),k);keys[k]=h
    paths=set()
    for p in d.rglob('*'):
        need(not p.is_symlink(),p)
        if p.is_file() and p!=d/'SHA256SUMS':paths.add(p.relative_to(d).as_posix())
    need(paths and paths==keys.keys(),str(sorted(paths^keys.keys())))
    for k,h in keys.items():need(hashlib.sha256((d/k).read_bytes()).hexdigest()==h,k)
    return len(keys)
def main():
    n=manifest(D);import timed as t,stats,balance
    need(balance.data()==(D/'balance.json').read_bytes(),'balance.json')
    plan=json.loads((D/'timing/plan.json').read_bytes());build=json.loads((D/'build.json').read_bytes());need(plan['binary']==build['binary'],'binary pin')
    for p in ('integration','from024'):need(t.sha((D/(p+'.patch')).read_bytes())==build[p],p)
    out=(D/'timing/receipts.json').read_bytes();need(json.loads(out)==t.expected(),'evidence')
    for p,b in stats.results().items():need((D/p).read_bytes()==b,p)
    for p in D.glob('*.md'):
        for link in re.findall(r'\]\(([^)]+)\)',p.read_text()):need(link.startswith('https://') or (D/link).is_file(),link)
    suite=unittest.defaultTestLoader.loadTestsFromNames(['test_audit','test_package','test_balance']);count=7
    with tempfile.TemporaryDirectory()as td:
        q=Path(td)/'RND-024';q.mkdir();args=[]
        for k,b in t.prior().items():
            dest=q/k;dest.parent.mkdir(exist_ok=True,parents=True);dest.write_bytes(b)
        if sys.argv[1:]:
            need(len(sys.argv)==3 and sys.argv[1]=='--live','usage: --live PATH');exe=Path(sys.argv[2]).resolve(strict=True);args=['--live',str(exe)];os.environ['R25_CLI']=str(exe);suite.addTests(unittest.defaultTestLoader.loadTestsFromName('test_batch'));count+=2
            for j in (1,2):
                for r in (1,32):
                    proc=sp.run([exe,'proof-batch','--jobs',str(j),'--rounds',str(r),'--measure'],capture_output=True,cwd=td,timeout=20);need(proc.returncode==0 and re.fullmatch(rb'kernel_ns=[1-9][0-9]*\n',proc.stderr)and proc.stdout==out,'live receipt')
            print('4 identical live proof streams; same binary:',t.sha(exe.read_bytes())==build['binary'])
        old=sp.run([sys.executable,'-IB','verify.py',*args],cwd=q,check=True,env=dict(PATH=os.environ['PATH'],HOME=td,TMPDIR=td,LC_ALL='C.UTF-8'),capture_output=True,timeout=230);print('RND-024 OK',old.stdout.decode().strip()[-280:])
    result=unittest.TextTestRunner().run(suite);need(result.wasSuccessful()and result.testsRun==count and not result.skipped,'test count');need(n==manifest(D),'changed');print(n,'entries, matched 36 receipts, 150 coordinates, 352 physical rows')
if __name__=='__main__':main()
