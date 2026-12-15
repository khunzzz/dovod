"""Offline replay of the original and strict-order series, no new timings."""
import re,sys,subprocess,json,hashlib,tempfile,shutil
from pathlib import Path
D=Path(__file__).resolve().parent

def need(ok,msg):
    if not ok:raise ValueError(msg)

def manifest(name):
    out={}
    for line in (D/name).read_text().splitlines():
        h,k=line.split('  ',1);f=D/k
        need(f.is_file() and f.resolve().is_relative_to(D) and not f.is_symlink() and k not in out and hashlib.sha256(f.read_bytes()).hexdigest()==h,k);out[k]=h
    return out

def main():
    need(__debug__,'do not use -O');files=manifest('SHA256SUMS')
    actual={p.relative_to(D).as_posix() for p in D.rglob('*') if p.is_file() and not {'__pycache__','target'}.intersection(p.relative_to(D).parts)}
    need(set(files)|{'SHA256SUMS'}==actual,'inventory')
    need(files['SNAPSHOT']=='9384af81500d52325629ce7be37bb85a2d48bdbca8813038a8447cdd21a98be0','snapshot')
    reviewed=manifest('SNAPSHOT');need(len(reviewed)==33 and reviewed.items()<=files.items(),'snapshot differs')
    for path in files:
        if path.endswith('.md'):
            for link in re.findall(r'\]\(([^)\n]+)\)',(D/path).read_text()):
                if not link.startswith('https://'):need(((D/path).parent/link).resolve().relative_to(D).as_posix() in files,link)
    for args in [('run.py','check'),('order.py','check'),('adaptive.py',),('branch.py',),('tree.py',),('audit.py',),('boundary.py',),('-m','unittest','test_run','test_order','test_adaptive','test_branch','test_tree','test_boundary')]:
        if args[0]=='audit.py':
            a=subprocess.run([sys.executable,'-I','-S','-B','audit.py'],cwd=D,capture_output=True,timeout=60,check=True)
            need(a.stdout==(D/'audit.txt').read_bytes() and not a.stderr,'independent replay')
        if args[0]=='-m':
            with tempfile.TemporaryDirectory() as tmp:
                base=Path(tmp);local=base/'RND-010';old=base/'RND-009';old.mkdir();local.mkdir()
                shutil.copyfile(D/'inputs/proofs.json',old/'proofs.json')
                for f in [*D.glob('*.py'),D/'records.csv']:shutil.copyfile(f,local/f.name)
                p=subprocess.run([sys.executable,'-E','-s','-S','-B',*args],cwd=local,capture_output=True,timeout=120)
                if p.returncode==0:subprocess.run([sys.executable,'-IB','run.py','extract'],cwd=local,check=True,timeout=40,capture_output=True)
        else:
            p=subprocess.run([sys.executable,'-E','-s','-S','-B',*args],cwd=D,capture_output=True,timeout=120)
        need(p.returncode==0,(args,p.stderr[-640:]))
        if args[0]=='audit.py':need(p.stdout==a.stdout,'audit repeat')
        if args[0]=='-m':need(b'Ran 13 tests' in p.stderr and b'skipped' not in p.stderr,'tests')
        print(args[0], 'OK')
    print('Offline recount OK:',len(actual),'files; 13 Python tests. Rust compilation and wall-clock timing not repeated.')
if __name__=='__main__':main()
