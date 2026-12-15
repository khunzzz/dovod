from pathlib import Path
import os,hashlib,sys,json,re,unittest,argparse,tempfile,subprocess as sp,csv
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
def need(v,msg='invalid'):
    if not v:raise ValueError(msg)
def manifest(d):
    keys={}
    for line in (d/'SHA256SUMS').read_text().splitlines():
        h,k=line.split('  ',1);need(k not in keys and re.fullmatch('[a-f0-9]{64}',h),k);keys[k]=h
    fs=set()
    for p in d.rglob('*'):
        need(not p.is_symlink(),p)
        if p.is_file() and p!=d/'SHA256SUMS':fs.add(p.relative_to(d).as_posix())
    need(fs and fs==keys.keys(),sorted(fs^keys.keys()))
    for k,h in keys.items():need(hashlib.sha256((d/k).read_bytes()).hexdigest()==h,k)
    return len(keys)
def values(text):
    rows=[]
    for line in text.splitlines():
        i,j,x=line.split(',');i=int(i);j=int(j)
        if i==len(rows):rows.append([])
        need(i==len(rows)-1 and i>=0 and j==len(rows[i]) and re.fullmatch('0x[0-9a-f]{64}|[0-9]+',x),'order');rows[i].append(int(x,16 if x.startswith('0x') else 10))
    return rows
def rust(lib):
    lib=lib.resolve(strict=True);args=['rustc','--edition','2024','--extern','acir='+str(lib),'-L','dependency='+str(lib.parent),str(D/'src/main.rs')]
    with tempfile.TemporaryDirectory()as tmp:
        t=Path(tmp)/'test';e=Path(tmp)/'native'
        sp.run(args+['--test','-o',t],check=True);logs=sp.check_output([t]);need(b'3 passed; 0 failed' in logs,'Rust tests')
        sp.run(args+['-o',e],check=True);need(sp.check_output([e])==(D/'rust.csv').read_bytes(),'Rust values');print('Rust: 3 tests; exact output')
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--nargo',type=Path);ap.add_argument('--acir',type=Path);opts=ap.parse_args();n=manifest(D)
    import batch22 as b,results,constants
    for k,v in (results.make(results.read())|constants.outputs()).items():need((D/k).read_bytes()==v,k)
    flat=[];ids=[]
    for r in csv.DictReader((D/'constants.csv').read_text().splitlines()):
        if r['id']not in ids:ids.append(r['id']);flat.append([])
        need(ids[-1]==r['id'] and len(flat[-1])==int(r['position']));flat[-1].append(int(r['value']))
    need(flat==values((D/'rust.csv').read_text()),'Python vs Rust')
    for r in json.loads((D/'sources.json').read_bytes())+[json.loads((D/'circuit.json').read_bytes())]:need(b.sha((D/r['file']).read_bytes())==r['sha256'],r['file'])
    for p in D.glob('*.md'):
        for link in re.findall(r'\]\(([^)]+)\)',p.read_text()):need(link.startswith('https://')or(D/link).is_file(),link)
    t=unittest.TextTestRunner().run(unittest.defaultTestLoader.discover(str(D)));need(t.wasSuccessful()and t.testsRun==12 and not t.skipped,'tests')
    if opts.acir:rust(opts.acir)
    if opts.nargo:
        with tempfile.TemporaryDirectory()as td:
            f=Path(td)/'runs';b.run(opts.nargo,f);files=lambda p:{s.relative_to(p):s.read_bytes()for s in p.rglob('*')if s.is_file()};x=files(f);y=files(D/'runs');need(x==y,'live repeat');print('repeat exact',len(x))
    need(n==manifest(D));print('manifest',n,'index',json.load(open(D/'summary.json'))['index'],'constants',len(flat),sum(map(len,flat)))
if __name__=='__main__':main()
