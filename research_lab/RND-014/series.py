"""Only the frozen positive composition family; no arbitrary program input."""
from pathlib import Path
from hashlib import sha256
import base64, gzip, json, os, re, subprocess, sys, tempfile
D=Path(__file__).resolve().parent
P=21888242871839275222246405745257275088548364400416034343698204186575808495617
XS=(0,1,17,P-1)
PINS={'nargo':'4cf503b44c53438b64cd64f23e3e2ad77869388bb1047c818c4c916b61827c05', 'noir-execute':'45b6c0447acd4456bfe8e18b3cf4a2412e63a91084b6159c9a8c01a5e333f4b2'}
VERSION='1.0.0-rc.4+9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
TOML='[package]\nname="positive"\ntype="bin"\nauthors=[]\n[dependencies]\n'
def need(b,why='invalid fixture'):
    if not b: raise ValueError(why)
def keys():return [(c,d) for c in (3,11) for d in (1,2,3,4,6,8)]
def name(c,d):return f'c{c}d{d}'
def source(c,d):
    need((c,d) in keys())
    s=''
    for i in range(d+1):
        head=f'#[fold]\nfn f{i}(x: Field)' if i<d else 'fn main(x: pub Field)'
        body='x*x' if not i else f'f{i-1}(f{i-1}(x))'
        s+=f'{head} -> '+('pub ' if i==d else '')+f'Field {{ {body} + {c+i} }}\n'
    return s
def value(c,d,x):
    if not d:return (x*x+c)%P
    return (value(c,d-1,value(c,d-1,x))+c+d)%P
def digest(p):return sha256(p.read_bytes()).hexdigest()
def save(p,obj):
    with p.open('x') as f:json.dump(obj,f,indent=1);f.write('\n')
def execute(home,out):
    def check():
        for k,h in PINS.items():need(digest(home/k)==h,k)
    check();out.mkdir();(out/'wire').mkdir();(out/'log').mkdir()
    save(out/'plan.json',dict(tools=PINS,version=VERSION,toml=TOML,points=XS,programs=keys(),pins={f:digest(D/f) for f in ['PLAN.md','series.py','test_series.py']}))
    for c,d in keys():
        key=name(c,d);log=out/'log'/key;log.mkdir();src=source(c,d);(log/'main.nr').write_text(src)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'src').mkdir();(root/'src/main.nr').write_text(src);(root/'Nargo.toml').write_text(TOML)
            env=dict(PATH=os.environ['PATH'],NO_COLOR='1',RAYON_NUM_THREADS='1',HOME=tmp,TMPDIR=tmp)
            def run(tool,args,tag):
                try:
                    q=subprocess.run([home/tool,*args],cwd=root,stdin=subprocess.DEVNULL,capture_output=True,env=env,timeout=30)
                    row=dict(tool=tool,args=args,rc=q.returncode,out=q.stdout.decode(),err=q.stderr.decode())
                except subprocess.TimeoutExpired as e:
                    row=dict(tool=tool,args=args,rc=None,timeout=True,out=(e.stdout or b'').decode(errors='replace'),err=(e.stderr or b'').decode(errors='replace'))
                save(log/(tag+'.json'),row);need(row['rc']==0,(key,tag,str(row['err'])[:200]));return str(row['out'])
            run('nargo',['compile','--force','--print-acir'],'build')
            art=root/'target/positive.json';a=json.loads(art.read_bytes());need(a['noir_version']==VERSION);save(log/'object.json',{k:a[k] for k in ('bytecode','noir_version','abi')})
            raw=gzip.decompress(base64.b64decode(a['bytecode'],validate=True));(out/'wire'/(key+'.bin')).write_bytes(raw)
            for j,x in enumerate(XS):
                (root/'Prover.toml').write_text(f'x = "{x}"\n')
                text=run('noir-execute',['-a','target/positive.json','-p','Prover.toml'],f'point{j}')
                matches=re.findall(r'^\[positive\] Circuit output: (\S+)$',text,re.M)
                need(len(matches)==1 and int(matches[0],0)==value(c,d,x),(key,j))
            need(a==json.loads(art.read_bytes()));print(key,len(raw),len(XS),flush=True)
    check()
if __name__=='__main__':execute(Path(sys.argv[1]).resolve(strict=True),D/'data')
