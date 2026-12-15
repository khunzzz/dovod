import hashlib,json,re,sys,unittest
from pathlib import Path
D=Path(__file__).resolve().parent

def need(v,why):
    if not v:raise ValueError(why)

def sha(b):return hashlib.sha256(b).hexdigest()
def manifest(d):
    entries={}
    for x in (d/'SHA256SUMS').read_text().splitlines():
        h,k=x.split('  ',1);need(re.fullmatch('[0-9a-f]{64}',h) and k not in entries,k);entries[k]=h
    seen=set()
    for f in d.rglob('*'):
        need(not f.is_symlink(),f)
        if f.is_file()and f!=d/'SHA256SUMS':seen.add(f.relative_to(d).as_posix())
    need(seen and seen==set(entries),sorted(seen^set(entries)))
    for k,h in entries.items():need(sha((d/k).read_bytes())==h,k)
    return len(entries)

def main():
    n=manifest(D);sys.path.insert(0,str(D));import frozen,live,check
    frozen.validate(json.loads((D/'catalog.json').read_bytes()));s=check.summary();need(frozen.dump(s)==(D/'summary.json').read_bytes(),'summary.json')
    obj=live.offline();build=json.loads((D/'build.json').read_bytes());need(build['binary']==obj['binary'] and build['patch']==sha((D/'integration.patch').read_bytes())and build['delta']==sha((D/'from020.patch').read_bytes()),'build mismatch')
    for p in D.glob('*.md'):
        for link in re.findall(r'\]\(([^)]+)\)',p.read_text()):need(link.startswith('https://') or (D/link).is_file(),link)
    t=unittest.TextTestRunner().run(unittest.defaultTestLoader.discover(str(D)));need(t.wasSuccessful()and t.testsRun==8 and not t.skipped,'tests')
    if sys.argv[1:]:
        need(len(sys.argv)==3 and sys.argv[1]=='--live','usage: --live PATH');run=live.repeat(Path(sys.argv[2]));need(run['files']==obj['files'],'live reports');print('matched files',len(run['files']),'same binary',run['binary']==build['binary'])
    need(n==manifest(D),'changed');print(n,'entries;',s['programs'],'programs;',s['slots'],'coordinates;',s['attempts'],'tests of packing;',s['accepted'],'accepted;',s['minimum_all'],'minimum base')
if __name__=='__main__':main()
