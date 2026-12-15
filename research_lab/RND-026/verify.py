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
    parser=argparse.ArgumentParser();parser.add_argument('--live',type=Path);parser.add_argument('--noir',type=Path);args=parser.parse_args()
    count=manifest(D);import words as w,audit as a,metrics
    need(w.dump(metrics.analyze())==(D/'metrics.json').read_bytes(),'metrics.json')
    prior=json.loads((D/'previous.json').read_bytes());need(prior['files']=={p.stem:w.sha(w.dump(json.loads(p.read_bytes())['plain']))for p in (D/'runs').glob('word_*.json')},'prior outputs')
    build=json.loads((D/'build.json').read_bytes());need(build['paths']['src/positive_replay/word_catalog.json']==w.sha((D/'word_catalog.json').read_bytes()),'catalog binding')
    for k in ('integration','from025'):need(build[k]==w.sha((D/(k+'.patch')).read_bytes()),k)
    for k,v in a.outputs().items():need((D/k).read_bytes()==v,k)
    for p in D.glob('*.md'):
        for link in re.findall(r'\]\(([^)]+)\)',p.read_text()):need(link.startswith('https://') or (D/link).is_file(),link)
    suite=unittest.defaultTestLoader.loadTestsFromNames(['test_math','test_words','test_evidence','test_metrics.Entropy.test_pair','test_metrics.Entropy.test_equal_information']);n=8
    with tempfile.TemporaryDirectory()as td:
        d=Path(td);old=(D/'RND-025.zip').read_bytes();need(w.sha(old)=='11d4c0d0cede2093834b35280e8015f3f8926438a5ae3e4924b86712db0d8e78','previous archive')
        with zipfile.ZipFile(io.BytesIO(old))as z:
            names=z.namelist();need(len(names)==len(set(names))==26 and not z.testzip()and all(k.startswith('RND-025/')and '..'not in Path(k).parts for k in names),'zip');z.extractall(td)
        need(json.loads((d/'RND-025/build.json').read_bytes())['binary']==prior['binary'],'prior binary')
        extra=[]
        if args.noir:
            w.run(args.noir,d/'data');need(files(d/'data')==files(D/'data'),'Noir replay');print('identical Noir records',len(files(d/'data')))
        if args.live:
            exe=args.live.resolve(strict=True);extra=['--live',str(exe)];os.environ['WORD_CLI']=str(exe);n+=1;suite.addTests(unittest.defaultTestLoader.loadTestsFromName('test_cli'));h=a.run(exe,d/'runs');need(files(d/'runs')==files(D/'runs'),'paired CLI replay');print('identical CLI records',len(files(d/'runs')),'binary match',h==build['binary'])
            need(w.dump(metrics.refusal(exe))==(D/'outside.json').read_bytes(),'outside catalog');suite.addTests(unittest.defaultTestLoader.loadTestsFromName('test_metrics.Entropy.test_outside'));n+=1
        q=sp.run([sys.executable,'-IB','verify.py',*extra],cwd=d/'RND-025',capture_output=True,timeout=280,env=dict(PATH=os.environ['PATH'],HOME=td,TMPDIR=td,LC_ALL='C.UTF-8'));need(q.returncode==0,q.stderr[-400:]);print('previous verification OK',q.stdout.decode().splitlines()[-1])
    tests=unittest.TextTestRunner().run(suite);need(tests.wasSuccessful()and tests.testsRun==n and not tests.skipped,'test count');need(manifest(D)==count,'changed');s=json.loads((D/'summary.json').read_bytes());del s['records'];print(count,'manifest entries',s)
if __name__=='__main__':main()
