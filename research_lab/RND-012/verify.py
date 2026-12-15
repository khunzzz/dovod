"""Recalculate RND-012 without compilers, network or an external source tree."""
import sys,subprocess,re,hashlib,json
from pathlib import Path
D=Path(__file__).resolve().parent

def need(b,label):
    if not b:raise ValueError(label)
def main():
    need(__debug__,'do not run under -O');entries={}
    for line in (D/'SHA256SUMS').read_text().splitlines():
        h,k=line.split('  ',1);f=D/k
        need(f.resolve().is_relative_to(D) and f.is_file() and not f.is_symlink() and k not in entries,k);need(hashlib.sha256(f.read_bytes()).hexdigest()==h,k);entries[k]=h
    actual={f.relative_to(D).as_posix() for f in D.rglob('*') if f.is_file() and '__pycache__' not in f.parts}
    need(actual==set(entries)|{'SHA256SUMS'},'inventory')
    for k in entries:
        if k.endswith('.md'):
            for t in re.findall(r'\]\(([^)\n]+)\)',(D/k).read_text()):need(t in entries or t.startswith('https://'),t)
    for args in [('resume.py','check'),('accounting.py',),('wire.py',),('-m','unittest','test_study.Study.test_value','test_study.Study.test_unmatched','test_portable','test_resume','test_wire','test_accounting')]:
        p=subprocess.run([sys.executable,'-E','-s','-S','-B',*args],cwd=D,timeout=60,capture_output=True)
        need(p.returncode==0,(args,p.stderr[-650:]))
        if args[0]=='-m':need(b'Ran 13 tests' in p.stderr and b'skipped' not in p.stderr,'tests')
        print(args[0],'OK')
    print('Files:',len(actual),'tests: 13. Replay of recorded data, no rebuild or VM executions.')
if __name__=='__main__':main()
