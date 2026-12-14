"""Reproduce R1 on its original, hash-pinned inputs; use only the research directory."""
import subprocess,sys,json,tempfile,zipfile,os
from pathlib import Path
D=Path(__file__).resolve().parent
if not __debug__:raise RuntimeError('No -O')
env=os.environ.copy();env.pop('PYTHONOPTIMIZE',None);env.pop('PYTHONPATH',None)
with tempfile.TemporaryDirectory(dir=D) as tmp:
    root=Path(tmp); (root/'reviews').mkdir()
    with zipfile.ZipFile(D/'reviews/R1-input.zip') as z:
        for name in z.namelist():
            if Path(name).is_absolute() or '..' in Path(name).parts:raise ValueError(name)
            z.extract(name,root)
    (root/'reviews/R1_check.py').write_bytes((D/'reviews/R1_check.py').read_bytes())
    # R1 recorded the exact pre-typesetting manifest, not the reading edition.
    (root/'evidence/base.sha256').write_bytes((D/'reviews/R1-base.sha256').read_bytes())
    data=subprocess.check_output([sys.executable,'-B','reviews/R1_check.py'],cwd=root,env=env,timeout=180)
    if json.loads(data)!=json.loads((D/'reviews/R1_check.json').read_bytes()):raise ValueError('Review data changed')
    print('R1 checks match reviewed snapshot')
