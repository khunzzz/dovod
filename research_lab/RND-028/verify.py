from pathlib import Path
import hashlib,json,sys,argparse,unittest,zipfile,io,tempfile,os,subprocess as sp,re
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
def need(v,msg):
    if not v:raise ValueError(msg)
def manifest(d):
    seen={}
    for l in (d/'SHA256SUMS').read_text().splitlines():
        h,k=l.split('  ',1);need(re.fullmatch('[0-9a-f]{64}',h)and k not in seen,k);seen[k]=h
    actual=set()
    for p in d.rglob('*'):
        need(not p.is_symlink(),str(p))
        if p.is_file()and p!=d/'SHA256SUMS':actual.add(p.relative_to(d).as_posix())
    need(actual and actual==seen.keys(),str(sorted(actual^seen.keys())))
    for k,v in seen.items():need(hashlib.sha256((d/k).read_bytes()).hexdigest()==v,k)
    return len(seen)
def files(d):return {p.relative_to(d):p.read_bytes()for p in d.rglob('*')if p.is_file()}
def main():
    p=argparse.ArgumentParser();p.add_argument('--live',type=Path);p.add_argument('--rust',action='store_true');args=p.parse_args()
    n=manifest(D);import inputs as s,audit as a,partition
    need(s.enc(partition.compute())==(D/'partition.json').read_bytes(),'partition')
    b=json.loads((D/'build.json').read_bytes());rs=s.records()
    for k in ('integration','from027'):need(s.sha((D/(k+'.patch')).read_bytes())==b[k],k)
    need(b['paths']['src/positive_replay/deep.json']==s.sha((D/'deep.json').read_bytes()),'catalog')
    for k,v in a.outputs().items():need((D/k).read_bytes()==v,k)
    for path in D.glob('*.md'):
        for link in re.findall(r'\]\(([^)]+)\)',path.read_text()):need(link.startswith('https://')or(D/link).is_file(),link)
    with tempfile.TemporaryDirectory()as td:
        d=Path(td);modules=['test_graph','test_inputs','test_partition'];nt=7
        if args.live:
            exe=args.live.resolve(strict=True);os.environ['DAG_CLI']=str(exe);h=a.run(exe,d/'runs');need(files(d/'runs')==files(D/'runs'),'CLI replay');print('CLI identical',len(files(d/'runs')),'binary match',h==b['binary']);modules.append('test_native');nt+=1
        for k in [9,14,15,24]:
            name=f'RND-{k:03}';folder=d/name
            with zipfile.ZipFile(D/(name+'.zip'))as z:z.extractall(d)
            extra=['--rust']if args.rust and k in (14,15) else []
            if k==24 and args.live:extra=['--live',str(args.live.resolve())]
            env=dict(PATH=os.environ['PATH'],HOME=td,TMPDIR=td,LC_ALL='C.UTF-8')
            r=sp.run([sys.executable,'-IB','verify.py',*extra],cwd=folder,capture_output=True,timeout=240,env=env);need(r.returncode==0,(name,r.stderr[-450:]));print(name,'OK',extra[:1])
        tests=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromNames(modules));need(tests.wasSuccessful()and tests.testsRun==nt and not tests.skipped,'test count')
    need(manifest(D)==n,'changed');summary=json.loads((D/'summary.json').read_bytes());print(n,'entries',summary['static'],summary['shared'],summary['vm'])
if __name__=='__main__':main()
