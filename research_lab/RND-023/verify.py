from pathlib import Path
import sys,hashlib,re,unittest,json,tempfile,subprocess as sp,os
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
def need(v,msg):
    if not v:raise ValueError(msg)
def manifest(d):
    items={}
    for l in (d/'SHA256SUMS').read_text().splitlines():
        h,k=l.split('  ',1);need(k not in items and re.fullmatch('[0-9a-f]{64}',h),k);items[k]=h
    files=set()
    for p in d.rglob('*'):
        need(not p.is_symlink(),str(p))
        if p.is_file()and p!=d/'SHA256SUMS':files.add(p.relative_to(d).as_posix())
    need(files and files==items.keys(),str(sorted(files^items.keys())))
    for k,h in items.items():need(hashlib.sha256((d/k).read_bytes()).hexdigest()==h,k)
    return len(items)
def main():
    count=manifest(D);import pair,tally
    for k,b in tally.score(tally.read()).items():need(b==(D/k).read_bytes(),k)
    for p in D.glob('*.md'):
        for u in re.findall(r'\]\(([^)]+)\)',p.read_text()):need((D/u).is_file(),u)
    with tempfile.TemporaryDirectory()as td:
        home=Path(td);b=(D/'RND-022.zip').read_bytes()
        for label,h,n in [('RND-022',pair.ZIP,159),('RND-017',pair.OLD,51)]:
            files=pair.unpack(b,h,n,label+'/');q=home/label;q.mkdir()
            for name,payload in files.items():
                p=q/name;p.parent.mkdir(exist_ok=True,parents=True);p.write_bytes(payload)
            sp.run([sys.executable,'-IB','verify.py'],cwd=q,check=True,env=dict(PATH=os.environ['PATH'],HOME=td,TMPDIR=td),capture_output=True,timeout=90);print(label,'OK')
            if label=='RND-022':b=files['RND-017.zip']
        if len(sys.argv)>1:
            need(len(sys.argv)==3 and sys.argv[1]=='--live','usage: --live PATH');out=home/'again';pair.run(Path(sys.argv[2]),out);read=lambda x:{p.name:p.read_bytes()for p in x.iterdir()};need(read(out)==read(D/'runs'),'repeat');print('live:',len(read(out)),'byte-identical logs')
    t=unittest.TextTestRunner().run(unittest.defaultTestLoader.discover(str(D)));need(t.wasSuccessful()and t.testsRun==7 and not t.skipped,'tests')
    need(manifest(D)==count,'changed files');s=json.loads((D/'summary.json').read_bytes());print(count,'entries',s['source'],s['status'])
if __name__=='__main__':main()
