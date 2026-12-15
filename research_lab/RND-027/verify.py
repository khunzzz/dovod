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
    p=argparse.ArgumentParser();p.add_argument('--noir',type=Path);p.add_argument('--live',type=Path);args=p.parse_args()
    n=manifest(D);import study as s,audit as a
    b=json.loads((D/'build.json').read_bytes());need(s.sha((D/'kernel.rs').read_bytes().rstrip()+b'\n')=='5f8ad02aec208cebc21f1bc56f78af1c761bd2cad477dc0a48fc03331a535a6c','initial kernel')
    for k in ('integration','from026'):need(s.sha((D/(k+'.patch')).read_bytes())==b[k],k)
    need(b['paths']['src/positive_replay/carry_catalog.json']==s.sha((D/'carry_catalog.json').read_bytes()),'catalog')
    original=json.loads((D/'previous.json').read_bytes());need(original['files']=={p.stem:s.sha(s.dump(json.loads(p.read_bytes())['plain']))for p in (D/'runs').glob('sum_*.json')},'baseline mismatch')
    for k,v in a.outputs().items():need((D/k).read_bytes()==v,k)
    for p in D.glob('*.md'):
        for link in re.findall(r'\]\(([^)]+)\)',p.read_text()):need(link.startswith('https://')or(D/link).is_file(),link)
    with tempfile.TemporaryDirectory()as td:
        d=Path(td);extra=[];modules=['test_study','test_audit'];nt=7
        if args.noir:
            s.run(args.noir,d/'data');need(files(d/'data')==files(D/'data'),'VM replay');print('Noir identical',len(files(d/'data')))
        if args.live:
            exe=args.live.resolve(strict=True);os.environ['CARRY_CLI']=str(exe);extra=['--live',str(exe)];h=a.run(exe,d/'runs');need(files(d/'runs')==files(D/'runs'),'CLI replay');print('CLI identical',len(files(d/'runs')),'binary match',h==b['binary']);modules.append('test_cli');nt+=1
        with zipfile.ZipFile(D/'RND-026.zip')as z:z.extractall(d)
        q=d/'RND-026';need(json.loads((q/'build.json').read_bytes())['binary']==original['binary'],'previous build')
        r=sp.run([sys.executable,'-IB','verify.py',*extra],cwd=q,capture_output=True,timeout=340,env=dict(PATH=os.environ['PATH'],HOME=td,TMPDIR=td,LC_ALL='C.UTF-8'));need(r.returncode==0,r.stderr[-400:]);print('RND-026 OK',r.stdout.decode().splitlines()[-1][:70]);tests=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromNames(modules));need(tests.wasSuccessful()and tests.testsRun==nt and not tests.skipped,'test count')
    need(manifest(D)==n,'changed');summary=json.loads((D/'summary.json').read_bytes());print(n,'manifest entries',len(summary.pop('records')),'programs',summary)
if __name__=='__main__':main()
