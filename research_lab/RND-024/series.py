"""Fixed set of twelve author-made total polynomial controls. No external text inputs."""
import base64,gzip,json,re,tempfile,hashlib,subprocess as sp,os,sys
from pathlib import Path
D=Path(__file__).resolve().parent
P=21888242871839275222246405745257275088548364400416034343698204186575808495617
X=[0,1,2,3,4,17,P-1]
NODES='f123a777bc2b9c3829d7ba34e93e943381daf463afe20c5a7ccb01241423e1d2'
V='1.0.0-rc.4+9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
PINS={'nargo':'4cf503b44c53438b64cd64f23e3e2ad77869388bb1047c818c4c916b61827c05','noir-execute':'45b6c0447acd4456bfe8e18b3cf4a2412e63a91084b6159c9a8c01a5e333f4b2'}
TOML='[package]\nname = "positive"\ntype = "bin"\nauthors = []\n[dependencies]\n'
BUILD=['compile','--force','--print-acir'];VM=['-a','target/positive.json','-p','Prover.toml']
def sha(b):return hashlib.sha256(b).hexdigest()
def dump(x):return (json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False)+'\n').encode()
def need(v,k='contract'):
    if not v:raise ValueError(k)
def cases():return [(g,a,c) for g in ('double','square','shift')for a,c in ((1,17),(3,31),(5,257),(7,1021))]
def name(g,a,c):return f'r24_{g}_{a}_{c}'
def source(g,a,c):
    need((g,a,c) in cases());expr={'double':'f(f(x)) + 9','square':'let y = f(x); y * y + y + 9','shift':'f(x) + f(x + 3) + 9'}[g]
    return '#[fold]\nfn f(x: Field) -> Field { x * x + '+str(a)+' * x + '+str(c)+' }\nfn main(x: pub Field) -> pub Field { '+expr+' }\n'
def poly(g,a,c):
    need((g,a,c) in cases())
    if g=='shift':return [2*c+3*a+18,2*a+6,2]
    m=a if g=='double' else 1
    return [c*c+m*c+9+(c if g=='double' else 0),2*a*c+m*a,2*c+a*a+m,2*a,1]
def value(p,x):return sum(v*x**i for i,v in enumerate(p))%P
def plan():return dict(version=V,tools=PINS,nodes=NODES,inputs=X,manifest=TOML,compile=BUILD,vm=VM,sources={name(*t):sha(source(*t).encode()) for t in cases()},pins={n:sha((D/n).read_bytes())for n in ['PLAN.md','test_series.py','series.py']})
def call(tool,args,wd):
    q=sp.run([tool,*args],cwd=wd,env=dict(PATH=os.environ['PATH'],RAYON_NUM_THREADS='1',NO_COLOR='1',HOME=str(wd),TMPDIR=str(wd),LC_ALL='C.UTF-8'),capture_output=True,timeout=25,stdin=sp.DEVNULL)
    return dict(rc=q.returncode,out=q.stdout.decode(),err=q.stderr.decode(),args=args)
def run(home,root):
    home=home.resolve(strict=True)
    def pin():need({k:sha((home/k).read_bytes())for k in PINS}==PINS,'tools')
    pin();root.mkdir();(root/'plan.json').open('xb').write(dump(plan()))
    for t in cases():
        k=name(*t);src=source(*t);q=dict(id=k,src=src,vm=[])
        with tempfile.TemporaryDirectory()as td:
            p=Path(td);(p/'src').mkdir();(p/'src/main.nr').write_text(src);(p/'Nargo.toml').write_text(TOML);q['compile']=call(home/'nargo',BUILD,p)
            if q['compile']['rc']==0:
                f=p/'target/positive.json';obj=json.loads(f.read_bytes());q['artifact']={n:obj[n]for n in ('bytecode','noir_version','abi')}
                for x in X:
                    (p/'Prover.toml').write_text(f'x = "{x}"\n');q['vm'].append(dict(x=x,**call(home/'noir-execute',VM,p)))
                need(obj==json.loads(f.read_bytes()));need((p/'src/main.nr').read_text()==src)
        (root/(k+'.json')).open('xb').write(dump(q))
    pin()
def catalog(root):
    need((root/'plan.json').read_bytes()==dump(plan()),'plan');refs=[];need({p.stem for p in root.iterdir()}=={name(*t) for t in cases()}|{'plan'})
    for t in cases():
        k=name(*t);q=json.loads((root/(k+'.json')).read_bytes());need(q['src']==source(*t)and q['id']==k and q['compile']['args']==BUILD and q['compile']['rc']==0,k);a=q['artifact'];need(a['noir_version']==V,k)
        raw=gzip.decompress(base64.b64decode(a['bytecode'],validate=True));need(raw,k)
        for x,z in zip(X,q['vm'],strict=True):
            m=re.fullmatch(r'\[positive\] Circuit witness successfully solved\s+\[positive\] Circuit output: (0x[0-9a-fA-F]+|[0-9]+)\s*',z['out']);need(z['rc']==0 and z['args']==VM and x==z['x']and m and int(m[1],0)==value(poly(*t),x),(k,x))
        refs.append(dict(id=k,bytecode=a['bytecode'],sha=sha(raw)))
    need(len(refs)==len({r['sha']for r in refs})==12);return refs
if __name__=='__main__':
    root=D/'data'
    if sys.argv[1:]:
        need(sha((D.parent.parent/'src/positive_replay/nodes.rs').read_bytes())==NODES);run(Path(sys.argv[1]),root);(D/'controls.json').open('xb').write(dump(catalog(root)))
    need((D/'controls.json').read_bytes()==dump(catalog(root)));print('programs',len(cases()),'VM',len(cases())*len(X))
