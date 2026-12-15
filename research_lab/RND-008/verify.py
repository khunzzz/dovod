"""Verify a clean RND-008 archive. No compiler, Git, solver, network or external inputs."""
from pathlib import Path
from hashlib import sha256
from decimal import Decimal,ROUND_HALF_UP
import csv,re,json,subprocess,sys
D=Path(__file__).resolve().parent

def need(ok,what):
    if not ok:raise ValueError(what)

def main():
    if not __debug__:raise ValueError('assertions disabled')
    rows=(D/'SHA256SUMS').read_text().splitlines();data={}
    for s in rows:
        h,k=s.split('  ',1);need(k not in data and Path(k).name==k and not (D/k).is_symlink(),k);data[k]=h
    need(set(data)=={p.name for p in D.iterdir() if p.name not in {'SHA256SUMS','__pycache__'}},'inventory')
    for k,h in data.items():
        p=D/k;need(sha256(p.read_bytes()).hexdigest()==h,k)
        if p.suffix=='.md':
            for ref in re.findall(r'\]\(([^)\n]+)\)',p.read_text()):need(ref in data,ref)
    print('inventory and links:',len(data))
    table=list(csv.DictReader((D/'stage2-table4.csv').read_text().splitlines()));need(len(table)==6,'groups')
    for t in table:need(Decimal(t['report_avg_ms']).quantize(Decimal(1),rounding=ROUND_HALF_UP)==int(t['pdf_avg_ms']),'rounding')
    n=sum(int(t['rows']) for t in table);need(n==40 and sum(Decimal(t['report_avg_ms'])*int(t['rows']) for t in table)==n*Decimal('183.6'),'means')
    for args in [('study.py',),('cross.py',),('pairs.py',),('-m','unittest','test_study','test_cross','test_pairs')]:
        p=subprocess.run([sys.executable,'-E','-s','-B',*args],cwd=D,text=True,capture_output=True,timeout=60)
        need(p.returncode==0,(args,p.stderr[-800:]))
        if args[0]=='-m':need('Ran 14 tests' in p.stderr and 'skipped' not in p.stderr,'tests')
        print(args[0], 'OK')
    print('PASS: offline recount, 14 tests; source matching needs extract.py with the original repository.')
if __name__=='__main__':main()
