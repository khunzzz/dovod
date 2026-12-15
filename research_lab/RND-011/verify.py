"""Recompute historical and diagnostic aggregates offline."""
import sys,hashlib,re,subprocess
from pathlib import Path
D=Path(__file__).resolve().parent

def need(ok,label):
    if not ok:raise ValueError(label)
def main():
    need(__debug__,'do not use -O');fs={}
    for l in (D/'SHA256SUMS').read_text().splitlines():
        h,k=l.split('  ',1);p=D/k
        need(p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(D) and k not in fs,k)
        need(hashlib.sha256(p.read_bytes()).hexdigest()==h,k);fs[k]=h
    need({p.relative_to(D).as_posix() for p in D.rglob('*') if p.is_file() and '__pycache__' not in p.parts}==set(fs)|{'SHA256SUMS'},'inventory')
    for k in fs:
        if k.endswith('.md'):
            for link in re.findall(r'\]\(([^)\n]+)\)',(D/k).read_text()):need(link in fs,link)
    for args in [('lineage.py','check'),('match.py','check'),('sensitivity.py',),('-m','unittest','test_match','test_lineage','test_sensitivity')]:
        p=subprocess.run([sys.executable,'-B','-s','-E','-S',*args],cwd=D,timeout=45,capture_output=True);need(p.returncode==0,(args,p.stderr[-800:]))
        if args[0]=='-m':need(b'Ran 12 tests' in p.stderr and b'skipped' not in p.stderr,'test count')
        print(args[0],'OK')
    print('PASS:',len(fs)+1,'files; 12 tests. No Git, network, compiler or analyzer calls.')
if __name__=='__main__':main()
