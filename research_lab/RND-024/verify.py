import argparse,hashlib,json,re,sys,tempfile,unittest,subprocess as sp,os
from pathlib import Path
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
def need(v,k):
    if not v:raise ValueError(k)
def manifest(d):
    fs={}
    for line in (d/'SHA256SUMS').read_text().splitlines():
        h,k=line.split('  ',1);need(re.fullmatch('[0-9a-f]{64}',h)and k not in fs,k);fs[k]=h
    paths=set()
    for p in d.rglob('*'):
        need(not p.is_symlink(),p)
        if p.is_file() and p!=d/'SHA256SUMS':paths.add(p.relative_to(d).as_posix())
    need(paths and paths==fs.keys(),sorted(paths^fs.keys()))
    for k,h in fs.items():need(hashlib.sha256((d/k).read_bytes()).hexdigest()==h,k)
    return len(fs)
def files(d):return {p.relative_to(d):p.read_bytes()for p in d.rglob('*')if p.is_file()}
def main():
    a=argparse.ArgumentParser();a.add_argument('--live',type=Path);a.add_argument('--noir',type=Path);opts=a.parse_args();n=manifest(D)
    import audit as u,series as s
    b=json.loads((D/'build.json').read_bytes());summary=u.check(D/'runs');need(s.dump(summary)==(D/'summary.json').read_bytes(),'summary.json')
    for k in ('integration','from021'):need(s.sha((D/(k+'.patch')).read_bytes())==b[k],k)
    need(b['paths']['src/positive_replay/nodes.rs']==s.NODES and b['paths']['src/positive_replay/controls.json']==s.sha((D/'controls.json').read_bytes()),'builder')
    need(b['verifier']==json.loads(u.old()['build.json'])['verifier'],'checker')
    for p in D.glob('*.md'):
        for link in re.findall(r'\]\(([^)]+)\)',p.read_text()):need(link.startswith('https://')or(D/link).is_file(),link)
    test=unittest.TextTestRunner().run(unittest.defaultTestLoader.discover(str(D)));need(test.wasSuccessful()and test.testsRun==6 and not test.skipped,'tests')
    with tempfile.TemporaryDirectory()as td:
        home=Path(td);q=home/'prior';q.mkdir()
        for k,v in u.old().items():
            p=q/k;p.parent.mkdir(exist_ok=True,parents=True);p.write_bytes(v)
        sp.run([sys.executable,'-IB','verify.py'],cwd=q,check=True,env=dict(PATH=os.environ['PATH'],HOME=td,TMPDIR=td),capture_output=True,timeout=70);print('RND-021 offline OK')
        if opts.noir:
            root=home/'data';s.run(opts.noir,root);need(files(root)==files(D/'data'),'Noir logs');print('compilation and VM:',len(files(root)),'identical files')
        if opts.live:
            root=home/'runs';h=u.trial(opts.live,root);need(files(root)==files(D/'runs')and u.check(root)==summary,'live reports');print(len(files(root)),'identical paired logs, binary match',h==b['binary']);print(u.regression(opts.live).strip())
    need(manifest(D)==n,'changed');print(n,'entries;',summary['programs'],'new controls;',summary['vm'],'VM runs;',summary['coords'],'new checks;',summary['nodes_total'],'samples')
if __name__=='__main__':main()
