"""Verify the outer inventory, exact closed datasets and all overlays, offline."""
import hashlib,sys,os,re,tempfile,subprocess as sp,unittest,json
from pathlib import Path
D=Path(__file__).resolve().parent

def need(b,label):
    if not b:raise ValueError(label)

def inventory(d):
    entries={}
    for line in (d/'SHA256SUMS').read_text().splitlines():
        h,k=line.split('  ',1);need(k not in entries and re.fullmatch('[0-9a-f]{64}',h),k);entries[k]=h
    seen=set()
    for p in d.rglob('*'):
        need(not p.is_symlink(),str(p))
        if p.is_file()and p!=d/'SHA256SUMS':seen.add(p.relative_to(d).as_posix())
    need(seen and seen==set(entries),sorted(seen^set(entries)))
    for k,h in entries.items():need(hashlib.sha256((d/k).read_bytes()).hexdigest()==h,k)
    return len(entries)

def linked(rust):
    import joint as j
    for n in (9,11,18):
        data=j.bundle(n)
        with tempfile.TemporaryDirectory()as td:
            d=Path(td)
            for name,b in data.items():
                p=d/name;p.parent.mkdir(parents=True,exist_ok=True);p.open('xb').write(b)
            opt=['--rust']if rust and n==18 else []
            r=sp.run([sys.executable,'-IB','verify.py',*opt],cwd=d,capture_output=True,timeout=105,env={'PATH':os.environ['PATH'],'HOME':td,'TMPDIR':td,'LC_ALL':'C.UTF-8'})
            need(r.returncode==0,(n,r.stderr[-500:]));print('nested',n,'OK',opt)

def check_rust():
    def run(a):return sp.run(a,cwd=D,stdout=sp.PIPE,timeout=75,check=True).stdout
    with tempfile.TemporaryDirectory()as td:
        test=Path(td)/'test';exe=Path(td)/'recount';args=['rustc','--edition','2024','-D','warnings','-C','overflow-checks=on','src/main.rs']
        run(args+['--test','-o',test]);need(b'3 passed; 0 failed' in run([test]),'Rust tests');run(args+['-O','-o',exe]);need(run([exe])==run([exe])==(D/'choice.csv').read_bytes(),'Rust counts');print('Rust: 3 tests; both distributions byte-identical')

def verify():
    need(sys.argv[1:]in ([],['--rust']),'usage');n=inventory(D);sys.path.insert(0,str(D));import summary
    for p in D.glob('*.md'):
        for link in re.findall(r'\]\(([^)]+)\)',p.read_text()):need((D/link).is_file(),link)
    rust=bool(sys.argv[1:]);linked(rust)
    import profiles
    for k,b in (summary.generate()|profiles.outputs()).items():need((D/k).read_bytes()==b,k)
    import pilot
    need(pilot.dump(pilot.count(pilot.read()))==(D/'pilot_counts.json').read_bytes(),'pilot_counts.json')
    t=unittest.TextTestRunner().run(unittest.defaultTestLoader.discover(str(D)));need(t.wasSuccessful()and t.testsRun==21 and not t.skipped,'tests')
    if rust:check_rust()
    s=json.loads((D/'summary.json').read_bytes());a=s['units']['acir'];need(n==inventory(D),'changed');print('entries',n,'ACIR',a['n'],'coordinates',a['targets'],'static open',a['open_static'],'classes',s['classes'],'mixed',s['mixed'],'basis',len(s['basis']))
if __name__=='__main__':verify()
