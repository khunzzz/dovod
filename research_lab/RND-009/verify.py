"""Offline replay of RND-009. No CLI, compiler, solver, Git or network."""
import hashlib,subprocess,sys,re
from pathlib import Path
D=Path(__file__).resolve().parent

def need(ok,what):
    if not ok:raise ValueError(what)
def sha(b):return hashlib.sha256(b).hexdigest()
def verify_list(name):
    records={}
    for l in (D/name).read_text().splitlines():
        h,k=l.split('  ',1);p=D/k
        need(k not in records and p.resolve().is_relative_to(D) and p.is_file() and not p.is_symlink(),k)
        need(sha(p.read_bytes())==h,k);records[k]=h
    return records

def main():
    need(__debug__,'optimizations disabled')
    files=verify_list('SHA256SUMS');real={p.relative_to(D).as_posix() for p in D.rglob('*') if p.is_file() and '__pycache__' not in p.parts}
    need(set(files)|{'SHA256SUMS'}==real,'unexpected inventory')
    need(sha((D/'INPUT.sha256').read_bytes())=='76409d353adf56fd43c97309f4ed2bad94159b74692bbabe4d4109953666d727','review snapshot')
    old=verify_list('INPUT.sha256');need(len(old)==57 and old.items()<=files.items(),'snapshot differs')
    for name in files:
        if not name.endswith('.md'):continue
        p=D/name
        for t in re.findall(r'\]\(([^)\n]+)\)',p.read_text()):need((p.parent/t).resolve().relative_to(D).as_posix() in files,t)
    print('Files including inventory:',len(real),'review snapshot:',len(old))
    for args in [('trial.py','check','series'),('proof.py',),('synthesis.py',),('cross.py',),('table.py',),('recount/recount.py',),('-m','unittest','test_trial','test_proof','test_synthesis','test_cross','test_table')]:
        flags=['-E','-s','-S','-B'] if args[0] in ['-m','synthesis.py'] else ['-I','-S','-B']
        p=subprocess.run([sys.executable,*flags,*args],cwd=D,capture_output=True,timeout=60)
        need(p.returncode==0,(args,p.stderr[-900:]))
        if args[0]=='recount/recount.py':need(p.stdout==(D/'recount/output.txt').read_bytes(),'recount mismatch')
        if args[0]=='-m':need(b'Ran 22 tests' in p.stderr and b'skipped' not in p.stderr,'test count')
        print(args[0],'OK')
    print('PASS: 22 tests, archived data, certificates, reconstruction, 17-node check, independent numerical recount. No new executions of Noir or scan.')
if __name__=='__main__':main()
