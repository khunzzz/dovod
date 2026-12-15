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
    n=manifest(D);import study as s,transfer
    for k,v in transfer.files().items():need((D/k).read_bytes()==v,k)
    b=json.loads((D/'build.json').read_bytes());need(s.sha((D/'PLAN.md').read_bytes())=='ca52553d9c3188532dd7e6cd39f418bd2d5ccc295b518f2823a087c81bce31c1','plan')
    for k in ('integration','from028'):need(s.sha((D/(k+'.patch')).read_bytes())==b[k],k)
    for k,v in s.results().items():need((D/k).read_bytes()==v,k)
    for path in D.glob('*.md'):
        for link in re.findall(r'\]\(([^)]+)\)',path.read_text()):need(link.startswith('https://')or(D/link).is_file(),link)
    with tempfile.TemporaryDirectory()as td:
        d=Path(td);modules=['test_study','test_census','test_transfer','test_product'];nt=12;extra=['--rust']if args.rust else []
        if args.live:
            exe=args.live.resolve(strict=True);os.environ['SCHEMA_CLI']=str(exe);h=s.run(exe,d/'runs');need(files(d/'runs')==files(D/'runs'),'CLI replay');print('CLI identical; binary match',h==b['binary']);modules.append('test_cli');nt+=1;extra+=['--live',str(exe)]
        with zipfile.ZipFile(D/'RND-028.zip')as z:z.extractall(d)
        folder=d/'RND-028';need(s.enc(s.restore(json.loads((D/'runs/templates.json').read_bytes())))==(folder/'runs/graph.json').read_bytes(),'round-trip')
        env=dict(PATH=os.environ['PATH'],HOME=td,TMPDIR=td,LC_ALL='C.UTF-8');r=sp.run([sys.executable,'-IB','verify.py',*extra],cwd=folder,capture_output=True,timeout=290,env=env);need(r.returncode==0,r.stderr[-530:]);print('RND-028 OK',r.stdout.decode().splitlines()[-1]);tests=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromNames(modules));need(tests.wasSuccessful()and tests.testsRun==nt and not tests.skipped,'test count')
    need(manifest(D)==n,'changed');summary=json.loads((D/'summary.json').read_bytes());print(n,'entries',summary['rest'],summary['cover']['min'],summary['cover']['count'],summary['bytes'])
if __name__=='__main__':main()
