"""Fixed positive word maps only. Source, VM and ABI independent of the Rust proof."""
import base64,gzip,hashlib,os,json,re,sys,subprocess as sp,tempfile
from pathlib import Path
D=Path(__file__).resolve().parent
VERSION='1.0.0-rc.4+9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
PINS={'nargo':'4cf503b44c53438b64cd64f23e3e2ad77869388bb1047c818c4c916b61827c05','noir-execute':'45b6c0447acd4456bfe8e18b3cf4a2412e63a91084b6159c9a8c01a5e333f4b2'}
TOML='[package]\nname="sumword"\ntype="bin"\nauthors=[]\n[dependencies]\n'
BUILD=['compile','--force','--print-acir'];VM=['-a','target/sumword.json','-p','Prover.toml']
def sha(b):return hashlib.sha256(b).hexdigest()
def dump(x):return (json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False)+'\n').encode()
def need(v,k='contract'):
    if not v:raise ValueError(k)
def cases():return [(g,n) for n in (8,16,32,64,128) for g in ('edge','near','even')]
def name(g,n):return f'sum_{g}_{n}'
def mask(g,n):
    need((g,n)in cases());r=n//4
    return sum(1<<i for i in ((1,2,3)if g=='edge'else (r-int(g=='near'),2*r,3*r)))
def source(g,n):
    return f'fn main(x: u{n}, y: u{n}) -> pub (Field, u{n}) {{ ((x as Field) + (y as Field), (x ^ y) & {mask(g,n)}) }}\n'
def points(n):
    a=(1<<n)-1;b=1<<(n-1);c=a//3
    return [(0,0),(a,0),(a,1),(a,a),(b,b),(b-1,1),(c,a-c),(c,c),(1,2),(17,131)]
def plan():return dict(tools=PINS,version=VERSION,manifest=TOML,build=BUILD,vm=VM,sources={name(*t):sha(source(*t).encode())for t in cases()},pins={s:sha((D/s).read_bytes())for s in ['PLAN.md','study.py','test_study.py','independent.py']})
def call(exe,args,p):
    q=sp.run([exe,*args],cwd=p,env=dict(PATH=os.environ['PATH'],HOME=str(p),TMPDIR=str(p),RAYON_NUM_THREADS='1',NO_COLOR='1',LC_ALL='C.UTF-8'),stdin=sp.DEVNULL,capture_output=True,timeout=30);return dict(args=args,rc=q.returncode,out=q.stdout.decode(),err=q.stderr.decode())
def run(home,d):
    home=home.resolve(strict=True)
    def check():need({k:sha((home/k).read_bytes())for k in PINS}==PINS,'tools')
    check();d.mkdir();(d/'plan.json').open('xb').write(dump(plan()))
    for t in cases():
        g,n=t;k=name(*t);src=source(*t);z=dict(id=k,source=src,vm=[])
        with tempfile.TemporaryDirectory()as td:
            p=Path(td);(p/'src').mkdir();(p/'src/main.nr').write_text(src);(p/'Nargo.toml').write_text(TOML);z['compile']=call(home/'nargo',BUILD,p)
            if z['compile']['rc']==0:
                target=p/'target/sumword.json';obj=json.loads(target.read_bytes());z['artifact']={key:obj[key]for key in ('abi','noir_version','bytecode')}
                for x,y in points(n):
                    (p/'Prover.toml').write_text(f'x="{x}"\ny="{y}"\n');z['vm'].append(dict(x=x,y=y,**call(home/'noir-execute',VM,p)))
                need(json.loads(target.read_bytes())==obj and (p/'src/main.nr').read_text()==src)
        (d/(k+'.json')).open('xb').write(dump(z));need(z['compile']['rc']==0 and all(r['rc']==0 for r in z['vm']),k)
    check()
def catalog(d):
    from independent import evaluate
    need((d/'plan.json').read_bytes()==dump(plan()));out=[]
    need({p.name for p in d.iterdir()}=={'plan.json'}|{name(*t)+'.json' for t in cases()})
    for g,n in cases():
        k=name(g,n);v=mask(g,n);z=json.loads((d/(k+'.json')).read_bytes());r=z['compile'];a=z['artifact'];abi=a['abi'];integer=dict(kind='integer',sign='unsigned',width=n)
        need(z['source']==source(g,n)and z['id']==k and not r['rc']and not r['err']and r['args']==BUILD and a['noir_version']==VERSION,k)
        need(abi==dict(abi_version=1,error_types={},parameters=[dict(name=key,type=integer,visibility='private')for key in ('x','y')],return_type=dict(abi_type=dict(kind='tuple',fields=[dict(kind='field'),integer]),visibility='public')),k)
        for (x,y),j in zip(points(n),z['vm'],strict=True):
            m=re.fullmatch(r'\[sumword\] Circuit witness successfully solved\s+\[sumword\] Circuit output: \((0x[0-9a-f]+|\d+), (\d+)\)\s*',j['out']);need(not j['rc']and not j['err'] and j['args']==VM and (j['x'],j['y'])==(x,y)and m and (int(m[1],0),int(m[2]))==evaluate(n,v,x,y)==(x+y,(x^y)&v),(k,x,y,j['out'][:150]))
        raw=gzip.decompress(base64.b64decode(a['bytecode'],validate=True));need(raw);out.append(dict(id=k,sha=sha(raw),bytecode=a['bytecode']))
    need(len({r['sha']for r in out})==len(cases()));return out
if __name__=='__main__':
    if len(sys.argv)>1:run(Path(sys.argv[1]),D/'data')
    b=dump(catalog(D/'data'));p=D/'carry_catalog.json'
    if not p.exists():p.open('xb').write(b)
    need(p.read_bytes()==b);print(len(cases()),sum(len(points(n))for g,n in cases()),sha(b))
