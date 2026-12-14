"""Offline replay, no native library, network, Git or benchmark required."""
import csv,hashlib,json,os,re,subprocess,sys,tempfile,zipfile
from pathlib import Path
from statistics import median
if not __debug__:raise RuntimeError('Assertions required; do not use -O')
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
import summary6,balance6,check_math

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def check(manifest):
    keys=set();root=manifest.parent.resolve()
    for line in manifest.read_text().splitlines():
        digest,k=line.split('  ',1);p=root/k
        if k in keys or not p.resolve().is_relative_to(root) or p.is_symlink() or Path(k).is_absolute() or '..' in Path(k).parts or not p.is_file() or sha(p)!=digest:raise ValueError(k)
        keys.add(k)
    if not keys:raise ValueError('empty manifest')
    return keys

def tables():
    counts=[]
    with tempfile.TemporaryDirectory(dir=D) as wd:
        for name,module in [('results',summary6),('balance',balance6)]:
            out=Path(wd)/name;status=module.export(out)
            if name=='results' and status!='invalid':raise ValueError('changed global gate')
            a={p.name:p.read_bytes() for p in out.iterdir()};b={p.name:p.read_bytes() for p in (D/name).iterdir()}
            if a!=b:raise ValueError((name,sorted(set(a)^set(b)),[k for k in a if a[k]!=b.get(k)]))
            counts.append(len(a))
    return tuple(counts)

def csvrows(k):
    with (D/k).open() as f:return list(csv.DictReader(f))

def docs(files):
    def fmt(x,d=1,n=3):return f'{float(x)/d:.{n}f}'.replace('.',',')
    def row(xs):return '| '+' | '.join(map(str,xs))+' |'
    t=(D/'08_TIMING.md').read_text();u=(D/'09_STRUCTURE.md').read_text()
    for r in csvrows('results/cells.csv'):
        assert row([r['phase'],r['cpus'],r['mode'],fmt(r['wall_ns'],1e6),fmt(r['p95_ns'],1e6),fmt(r['throughput'],1,2),fmt(r['check_p50_ns'],1e6),fmt(r['check_p95_ns'],1e6)]) in t
    for r in csvrows('balance/effects.csv'):
        assert row([r['phase'],r['cpus']]+[fmt(r[k],1e6) for k in ('overlap','inflation','extra','delta')]+[fmt(r['check_ratio'],1,4)]) in t
    for law in ('line','square','sum'):
        m=[r for r in csvrows('results/matches.csv') if r['law']==law];a,b=([float(r[k]) for r in m] for k in ['check_ratio','total_ratio'])
        assert row([law,len(a),fmt(median(a)),fmt(min(a))+'–'+fmt(max(a)),sum(x>1 for x in a),fmt(median(b)),sum(x>1 for x in b)]) in u
    for law in ('line','square','sum','Все'):
        g=[r['split'] for r in csvrows('results/algorithm_pairs.csv') if law=='Все' or law==r['law']]
        assert row([law,len(g)]+[g.count(x) for x in ('ok','error','timeout','wrong')]) in u
    report=(D/'FINAL_REPORT.md').read_text();cells=csvrows('results/cells.csv')
    for v in json.loads((D/'results/conditions.json').read_bytes()):
        ph=v['phase'];n=v['cpus'];times={r['mode']:r['wall_ns'] for r in cells if r['phase']==ph and int(r['cpus'])==n}
        assert row(['Холодная' if ph=='cold' else 'Прогретая',n]+[fmt(times[m],1e6) for m in ('direct','one','two')]+[fmt(v['median']),str(v['wins'])+'/18']) in report
    for k in files:
        if not k.endswith('.md'):continue
        f=D/k
        for rel in re.findall(r'\]\(([^)]+)\)',f.read_text()):
            if rel.startswith(('https:','http:','#')):continue
            target=(f.parent/rel.split('#')[0]).resolve()
            if not target.is_relative_to(D) or not target.exists():raise ValueError((k,rel))

def verify():
    files=check(D/'SHA256SUMS');plan=check(D/'PLAN.sha256');assert len(plan)==66 and plan<=files
    assert sha(D/'PLAN.sha256')=='a433b13565a921332425abd961997b958f0af723a3e23d1368a79c96b3924b0c'
    for n,count in [('R1-input',29),('R2-input',52),('measurement-v2',40),('R3-input',94)]:
        p=D/'reviews'/(n+'.zip')
        with zipfile.ZipFile(p) as z:
            assert z.testzip() is None and len(set(z.namelist()))==len(z.namelist())==count
            assert all(not Path(k).is_absolute() and '..' not in Path(k).parts for k in z.namelist())
            if n=='R3-input':
                assert sha(p)=='4b7de25a34d52b9ebb47320680ecf8e79dab6246480a141d0cee4afa47c8953a'
                assert set(z.namelist())==plan|{'PLAN.sha256'}|{str(x.relative_to(D)) for x in (D/'evidence/main').rglob('*') if x.is_file()}
                assert all(z.read(k)==(D/k).read_bytes() for k in z.namelist())
    inv=json.loads((D/'sources/inventory.json').read_bytes());assert len(inv)==15 and len({v['work'] for v in inv.values()})==13 and sum(v['pages'] for v in inv.values())==409
    before=json.loads((D/'evidence/pdf_inventory.json').read_bytes())
    extra=json.loads((D/'sources/extension/manifest.json').read_bytes())
    extra.update(group='extension',work='BLRS')
    assert inv=={**before,'sources/extension/icalp25.pdf':extra}
    pdfs={str(p.relative_to(D)) for p in (D/'sources').rglob('*.pdf')}
    if pdfs:
        assert pdfs==set(inv),'Incomplete or unexpected PDF library'
        for k,v in inv.items():
            assert sha(D/k)==v['sha256'] and (D/k).stat().st_size==v['bytes'],k
    print('Plan, reviews, raw files and bibliography: OK; local PDFs:',len(pdfs))
    print('Math and pilot:',check_math.run())
    for n in ['R2','R3']:
        p=D/'reviews'/(n+'_check.py');b=subprocess.check_output([sys.executable,'-IB',str(p)],cwd=D)
        assert b==p.with_suffix('.json').read_bytes(),n
    import cross6
    assert tables()==(15,4);docs(files)
    assert cross6.compare()==(72,12,24,3)
    print('PASS: offline replay; R2 and R3; 19 CSV/JSON products identical; tables and local links OK.')
    print('Scientific gate INVALID: three split disagreements. Replay success does not override the decision.')
if __name__=='__main__':verify()
