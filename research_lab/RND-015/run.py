"""Produce only our named, positive two-coordinate maps. No external inputs."""
import base64,gzip,hashlib,json,os,re,sys,subprocess,tempfile
from pathlib import Path
D=Path(__file__).resolve().parent
P=21888242871839275222246405745257275088548364400416034343698204186575808495617
PTS=[(0,0),(1,0),(0,1),(2,3),(P-1,17)]
VERSION='1.0.0-rc.4+9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
TOOLS={'nargo':'4cf503b44c53438b64cd64f23e3e2ad77869388bb1047c818c4c916b61827c05','noir-execute':'45b6c0447acd4456bfe8e18b3cf4a2412e63a91084b6159c9a8c01a5e333f4b2'}
TOML='[package]\nname="positive"\ntype="bin"\nauthors=[]\n[dependencies]\n'
def need(b,label='shape'):
    if not b:raise ValueError(label)
def sha(b):return hashlib.sha256(b).hexdigest()
def cases():return [(w,a,d)for w in ('HH','HK','KH','KK') for a in (3,11) for d in (1,3,6,8)]
def key(w,a,d):return f'{w}_{a}_{d}'
def source(w,a,d):
    need((w,a,d) in cases());s=''
    for op,k,n in zip(w,(a,14-a),'ab',strict=True):
        v=f'(y,y*y+{k}-x)' if op=='H' else f'(x*x+{k}-y,x)'
        s+=f'#[fold]\nfn {n}(x: Field, y: Field) -> (Field, Field) {{ {v} }}\n'
    for i in range(1,d+1):
        head=f'#[fold]\nfn f{i}(x: Field, y: Field) -> (Field, Field)' if i<d else 'fn main(x: pub Field, y: pub Field) -> pub (Field, Field)'
        first,second=('a','b') if i==1 else (f'f{i-1}',)*2
        s+=head+f' {{ let (u,v)={first}(x,y); {second}(u,v) }}\n'
    return s
def value(w,a,d,x,y):
    for _ in range(1<<(d-1)):
        for op,k in zip(w,(a,14-a),strict=True):
            x,y=(y,(y*y+k-x)%P) if op=='H' else ((x*x+k-y)%P,x)
    return x,y
def output(txt):
    m=re.fullmatch(r'\[positive\] Circuit witness successfully solved\n\[positive\] Circuit output: \((0x[0-9a-fA-F]+|[0-9]+), (0x[0-9a-fA-F]+|[0-9]+)\)\n',txt)
    if not m:raise ValueError('tuple')
    return tuple(int(s,0)for s in m.groups())
def encode(v):return (json.dumps(v,sort_keys=True,indent=1)+'\n').encode()
def plan():return dict(points=PTS,version=VERSION,binaries=TOOLS,manifest=TOML,keys=cases(),sources={p:sha((D/p).read_bytes())for p in ('PLAN.md','run.py','test_run.py')})
def execute(home):
    def pins():
        for tool,h in TOOLS.items():need(sha((home/tool).read_bytes())==h,tool)
    pins();out=D/'data';out.mkdir();(out/'plan.json').write_bytes(encode(plan()))
    for w,a,d in cases():
        tag=key(w,a,d);src=source(w,a,d);log=out/tag;log.mkdir();(log/'main.nr').write_text(src)
        with tempfile.TemporaryDirectory() as td:
            wd=Path(td);(wd/'src').mkdir();(wd/'Nargo.toml').write_text(TOML);(wd/'src/main.nr').write_text(src)
            env=dict(PATH=os.environ['PATH'],TMPDIR=td,HOME=td,RAYON_NUM_THREADS='1',NO_COLOR='1')
            def call(tool,args):
                try:
                    q=subprocess.run([home/tool,*args],cwd=wd,env=env,capture_output=True,stdin=subprocess.DEVNULL,timeout=30)
                    return dict(name=tool,args=args,rc=q.returncode,out=q.stdout.decode(),err=q.stderr.decode())
                except subprocess.TimeoutExpired as e:
                    return dict(name=tool,args=args,rc=None,timeout=True,out=(e.stdout or b'').decode(errors='replace'),err=(e.stderr or b'').decode(errors='replace'))
            build=call('nargo',['compile','--force','--print-acir']);(log/'build.json').write_bytes(encode(build));need(build['rc']==0,(tag,build['err']))
            art=wd/'target/positive.json';obj=json.loads(art.read_bytes());need(obj['noir_version']==VERSION)
            (log/'object.json').write_bytes(encode({k:obj[k] for k in ('noir_version','abi','bytecode')}))
            buf=gzip.decompress(base64.b64decode(obj['bytecode'],validate=True));(log/'wire.bin').write_bytes(buf)
            with (log/'runs.jsonl').open('x') as fp:
                for x,y in PTS:
                    prover=wd/'Prover.toml';prover.write_text(f'x = "{x}"\ny = "{y}"\n');inp=prover.read_text()
                    result=call('noir-execute',['-a','target/positive.json','-p','Prover.toml'])
                    fp.write(json.dumps(dict(prover=inp,process=result),sort_keys=True)+'\n');fp.flush();os.fsync(fp.fileno())
                    need(result['rc']==0 and output(str(result['out']))==value(w,a,d,x,y),(tag,x,y))
                    need(prover.read_text()==inp and obj==json.loads(art.read_bytes()))
        print(tag,len(buf),flush=True)
    pins()
if __name__=='__main__':execute(Path(sys.argv[1]).resolve(strict=True))
