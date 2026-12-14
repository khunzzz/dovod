"""Offline release verifier. Run inside RND-003 with python3 -B verify.py."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from hashlib import sha256
import os, json, subprocess, sys, shutil, zipfile, re
if not __debug__ or sys.version_info < (3,10):raise SystemExit('Python >=3.10 without -O required')
D=Path(__file__).resolve().parent
env={k:v for k,v in os.environ.items() if k not in ('PYTHONOPTIMIZE','PYTHONPATH')}
for manifest in ['evidence/inputs.sha256','evidence/release.sha256']:
    mp=D/manifest
    if not mp.exists() and manifest.endswith('release.sha256'):continue
    checked=0;absent=0
    for line in mp.read_text().splitlines():
        h,s=line.split('  ',1);p=D/s
        if not p.exists() and s.startswith('../RND-00'):absent+=1;continue
        assert sha256(p.read_bytes()).hexdigest()==h,s
        checked+=1
    print(manifest,checked,'OK; optional base absent',absent,flush=True)
for n in (1,2,3):
    with zipfile.ZipFile(D/f'reviews/R{n}-input.zip') as z:
        assert z.testzip() is None and len(z.namelist())==len(set(z.namelist()))
        assert all(not Path(k).is_absolute() and '..' not in Path(k).parts for k in z.namelist())
        print('R'+str(n),'snapshot',len(z.namelist()),'OK',flush=True)
files=sorted((D/'experiments').glob('*.py'))
with TemporaryDirectory(dir=D) as tmp:
    T=Path(tmp);(T/'evidence').mkdir();shutil.copytree(D/'experiments',T/'experiments')
    for key in json.loads((D/'evidence/control.json').read_bytes())['texts']:shutil.copyfile(D/key,T/key)
    def test(p):
        k=p.stem;name=k+('.txt' if k=='B_check' else '.json')
        saved=(D/'evidence'/name).read_bytes()
        out=subprocess.check_output([sys.executable,'-B','experiments/'+p.name],cwd=T,env=env,timeout=300)
        if k=='control':out=(T/'evidence'/name).read_bytes()
        if name.endswith('json'):assert json.loads(out)==json.loads(saved),p.name
        else:assert out.strip()==saved.strip(),p.name
        return k+' OK'
    with ThreadPoolExecutor(2) as pool:
        for line in pool.map(test,files):print(line,flush=True)
old=json.loads((D/'reviews/R2_check.json').read_bytes());new=json.loads(subprocess.check_output([sys.executable,'-B','reviews/R2_check.py'],cwd=D,env=env,timeout=400));old.pop('python');new.pop('python');assert old==new
print('R2 independent checks OK')
assert json.loads(subprocess.check_output([sys.executable,'-B','reviews/R3_check.py'],cwd=D,env=env,timeout=180))==json.loads((D/'reviews/R3_check.json').read_bytes())
print('R3 independent checks OK')
report=(D/'FINAL_REPORT.md').read_text(encoding='utf-8');refs=json.loads((D/'sources/ledger.json').read_text())['sources']
_,bibliography=report.split('## Источники\n')
entries=re.findall(r'^- \*\*\[(\d+)\]\*\* .+ · \[Источник\]\((https?://\S+)\)$',bibliography,re.M)
links={int(i):url for i,url in entries}
assert len(links)==len(entries)==len(bibliography.strip().splitlines())
assert links=={r['id']:r['url'] for r in refs}
for path in [D/'FINAL_REPORT.md',D/'STATE.md',*D.glob('0*.md'),*D.glob('reviews/ROUND*.md')]:
    for s in re.findall(r'\]\((?!https?:)([^)#]+)',path.read_text(encoding='utf-8')):assert (path.parent/s).is_file(), (path,s)
print('Local links and reference URLs OK:',len(links))
index=D/'sources/pdf_library.json'
if index.exists():
    rows=json.loads(index.read_bytes());have=[r for r in rows if (D/r['path']).is_file()]
    if have:
        assert len(have)==len(rows)
        assert all(sha256((D/r['path']).read_bytes()).hexdigest()==r['sha256'] for r in rows)
    print('PDFs present and verified:',len(have),'of',len(rows),'(optional)')
print('PASS:',len(files),'experiments; R2 and R3 replay; no network')
