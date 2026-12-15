import hashlib,json,sys,tempfile,subprocess as sp,unittest,re,os
from pathlib import Path
D=Path(__file__).resolve().parent

def need(v,why):
    if not v:raise ValueError(why)

def sha(b):return hashlib.sha256(b).hexdigest()
def manifest(d):
    entries={}
    for s in (d/'SHA256SUMS').read_text().splitlines():
        h,k=s.split('  ',1);need(re.fullmatch('[0-9a-f]{64}',h)and k not in entries,k);entries[k]=h
    files=set()
    for p in d.rglob('*'):
        need(not p.is_symlink(),p)
        if p.is_file()and p!=d/'SHA256SUMS':files.add(p.relative_to(d).as_posix())
    need(set(entries)==files and files,sorted(set(entries)^files))
    for k,h in entries.items():need(sha((d/k).read_bytes())==h,k)
    return len(entries)

def main():
    n=manifest(D);sys.path.insert(0,str(D));import trial as t,records as r
    r.check(json.loads((D/'catalog.json').read_bytes()));s=t.summary(D/'runs');need(r.dump(s)==(D/'summary.json').read_bytes(),'summary.json')
    for p in D.glob('*.md'):
        for link in re.findall(r'\]\(([^)]+)\)',p.read_text()):need(link.startswith('https://')or (D/link).is_file(),link)
    tree=json.loads((D/'build.json').read_bytes());need(tree['binary']==s['binary'] and sha((D/'integration.patch').read_bytes())==tree['patch'],'build inputs')
    tests=unittest.defaultTestLoader.loadTestsFromNames(['test_pack','test_manifest','test_replay']);expected=6
    if sys.argv[1:]:
        need(len(sys.argv)==3 and sys.argv[1]=='--live','usage: --live PATH');exe=Path(sys.argv[2]).resolve(strict=True);os.environ['POSITIVE_CLI']=str(exe);tests.addTests(unittest.defaultTestLoader.loadTestsFromName('test_native'));expected+=2
        with tempfile.TemporaryDirectory()as tmp:
            root=Path(tmp)/'repeat';repeat=t.run(exe,root);digest=repeat.pop('binary');baseline=s.copy();baseline.pop('binary');need(repeat==baseline,'repeat counts')
            def files(d):return {f.relative_to(d):f.read_bytes()for f in d.rglob('*')if f.is_file()and f.name!='binary.sha256'}
            a=files(root);b=files(D/'runs');need(a==b,'repeat reports');print('live files matched',len(a),'same binary',digest==s['binary'])
    run=unittest.TextTestRunner().run(tests);need(run.wasSuccessful() and run.testsRun==expected and not run.skipped,'tests');need(n==manifest(D),'changed')
    print(n,'entries',s['programs'],'programs',s['totals'],'rejected',s['rejected'])
if __name__=='__main__':main()
