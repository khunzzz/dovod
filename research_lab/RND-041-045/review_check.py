"""Rebuild reviewer data in an empty directory, join against main calculations."""
from pathlib import Path
import sys,subprocess,tempfile,json,shutil,hashlib
root=Path(__file__).resolve().parent
if not __debug__:raise RuntimeError('checks need assertions')
assert hashlib.sha256((root/'PLAN.md').read_bytes()).hexdigest()=='4b6ae18c8d673befb1777aecae06e8ed393b35eaf4fe30ce7effc817df81203e'
with tempfile.TemporaryDirectory() as folder:
    fresh=Path(folder)
    shutil.copyfile(root/'reviews/independent.py',fresh/'independent.py')
    subprocess.run([sys.executable,'-IB','independent.py'],cwd=fresh,check=True)
    raw=(fresh/'independent.json').read_bytes()
    assert raw==(root/'reviews/independent.json').read_bytes()
    rows=json.loads(raw)['pairs']
main=json.loads((root/'RND-044/results.json').read_bytes())['rows']
keys=lambda rs:[(r['p'],r['k']) for r in rs]
assert keys(main)==keys(rows) and len(set(keys(main)))==len(main)==35
for a,b in zip(main,rows,strict=True):
    assert a['degrees']==b['degrees']==b['D']
    assert b['ranks']==[[i,d,d,d] for i,d in enumerate(a['dimensions'])]
    assert a['drops']==[j for j in range(b['p']) if b['k']*j>=b['p']]
print('Independent byte replay, all degrees, ranks and drop indices: OK')
