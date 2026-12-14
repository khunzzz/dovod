"""Run all director and formal-group synthetic checks from the delivered bundle. No network."""
from pathlib import Path
import hashlib,json,subprocess,sys,os
D=Path(__file__).resolve().parent
if sys.version_info<(3,10):raise SystemExit('Use Python >= 3.10')
env=os.environ.copy();env.pop('PYTHONOPTIMIZE',None);env.pop('PYTHONPATH',None)
for key in ('edges','synthesis','quotient','contrast','V_check','factor_check'):
    process=subprocess.run([sys.executable,'-B','experiments/'+key+'.py'],cwd=D,env=env,check=True,capture_output=True,text=True,timeout=300)
    txt=key=='V_check'; archived=(D/'evidence'/(key+('.txt' if txt else '.json'))).read_text(encoding='utf-8')
    normal=(lambda t:t.strip()) if txt else json.loads
    if normal(process.stdout)!=normal(archived):raise ValueError(key+' differs from the saved output')
    print(key, 'OK')
for manifest in ('evidence/base.sha256','sources/direct.sha256','evidence/bundle.sha256'):
    path=D/manifest
    if path.exists():
        i=skips=0
        for line in path.read_text(encoding='utf-8').splitlines():
            h,name=line.split('  ',1);p=D/name
            if not p.exists() and (name.startswith('../RND-001/') or name.endswith('.pdf')):
                skips+=1;continue
            if hashlib.sha256(p.read_bytes()).hexdigest()!=h:raise ValueError('hash mismatch: '+name)
            i+=1
        print(manifest, 'OK',i,'optional files absent:',skips)
