"""Re-run only the published positive collection and its original mode checks."""
import os,tempfile,sys,json,subprocess as sp
from pathlib import Path
from frozen import D,archive,need,sha,project,dump

def refs():
    a=archive();return {r['id']:json.loads(a['runs/'+r['id']+'/proof.json']) for r in project()}
def validate(k,record):
    reference=refs();need(k in reference and dump(record)==dump(reference[k]),'report mismatch: '+k)

def repeat(exe):
    exe=exe.resolve(strict=True);digest=sha(exe.read_bytes());a=archive()
    # All nested Python files used here reside in the SHA-256 pinned RND-020 package.
    with tempfile.TemporaryDirectory()as tmp:
        root=Path(tmp)
        for name in ['records.py','trial.py','reference.csv','RND-009.zip']:(root/name).open('xb').write(a[name])
        run=sp.run([sys.executable,'-B','-E','-s','-S','trial.py','run',exe],cwd=root,capture_output=True,timeout=125,env={'PATH':os.environ['PATH'],'TMPDIR':tmp,'HOME':tmp,'LC_ALL':'C.UTF-8'});need(run.returncode==0,run.stderr[-550:]);files={f.relative_to(root).as_posix():f.read_bytes()for f in (root/'runs').rglob('*') if f.is_file()};need(files.pop('runs/binary.sha256').decode().strip()==digest==sha(exe.read_bytes()));old={k:b for k,b in a.items()if k.startswith('runs/') and k!='runs/binary.sha256'};need(files==old,'changed reports')
        return dict(binary=digest,files={k:sha(b)for k,b in sorted(files.items())})

def offline():
    obj=json.loads((D/'live.json').read_bytes());data=archive();need(obj['files']=={k:sha(b)for k,b in data.items()if k.startswith('runs/') and k!='runs/binary.sha256'});return obj
if __name__=='__main__':
    z=repeat(Path(sys.argv[2]));p=D/'live.json'
    if sys.argv[1]=='freeze':p.open('xb').write(dump(z))
    need(offline()['files']==z['files']);print(len(z['files']),'result files; binary:',z['binary'])
