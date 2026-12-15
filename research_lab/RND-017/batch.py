"""One fixed, read-before-build series. No arbitrary sources, tests or paths as programs."""
from pathlib import Path
import base64,csv,gzip,hashlib,io,itertools,json,os,re,subprocess as sp,sys,tempfile,zipfile
D=Path(__file__).resolve().parent
P=21888242871839275222246405745257275088548364400416034343698204186575808495617
TOOL={'nargo':'4cf503b44c53438b64cd64f23e3e2ad77869388bb1047c818c4c916b61827c05','noir-execute':'45b6c0447acd4456bfe8e18b3cf4a2412e63a91084b6159c9a8c01a5e333f4b2'}
V='1.0.0-rc.4+9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
ZIP='1365000c792140fe18c7aecca06a8d4f316139af62ac0900f92103947835f9f0'
PIN={13:'8e67798d9e72a6ece1a04f755db030f48cb3e98d36f936c6bd08154a5344222e',17:'e13624c9d01c405bce69b2a5e9833be2f34994bcc8b4e7d8ae54dc97f25755c3',32:'d37b73ebb3c88b3c286530a6a66ed5c526eb7391530fead4b0d970d59bb1e001',49:'0c1b82744a42e5a6c892e891c8700e5a8a823c8b8f3080360e2d475118ca410f'}
TOML='[package]\nname="native"\ntype="bin"\nauthors=[]\n[dependencies]\n'
CMD=['compile','--force','--print-acir'];VM=['-a','target/native.json','-p','Prover.toml']
def need(x,k='check'):
    if not x:raise ValueError(k)
def sha(b):return hashlib.sha256(b).hexdigest()
def dump(x):return (json.dumps(x,sort_keys=True,indent=1,ensure_ascii=False)+'\n').encode()
def store(p,b):
    with p.open('xb')as f:f.write(b)
def original():
    b=(D/'RND-016.zip').read_bytes();need(sha(b)==ZIP,'RND-016')
    with zipfile.ZipFile(io.BytesIO(b))as z:
        need(len(set(z.namelist()))==len(z.namelist())==156 and z.testzip() is None)
        return {k[8:]:z.read(k)for k in z.namelist() if k.startswith('RND-016/')}
def inventory():
    fs=original();rows=[]
    for r in csv.DictReader(fs['index.csv'].decode().splitlines()):
        if r['origin'] not in ('sample','sample_comptime'):continue
        b=fs[r['path']];need(sha(b)==r['source_sha']);i=int(r['id'][:2]);scope='selected'
        if r['origin']=='sample_comptime':scope='comptime'
        elif re.search(rb'(?m)^unconstrained fn main\(',b):scope='unconstrained_main'
        elif len(re.findall(rb'\bfn\b',b))!=1:scope='multiple_definitions'
        if scope=='selected':need(PIN[i]==sha(b),r['id'])
        rows.append(dict(id=r['id'],sha=sha(b),scope=scope))
    need(len(rows)==len({r['id']for r in rows})==64);need([r['id']for r in rows if r['scope']=='selected']==[f'{k}_sample'for k in PIN]);return rows
def points(i):
    need(i in PIN)
    if i==13:return list(itertools.product((False,True),(1,2,3,17,2**128-1)))
    if i==17:return [()]
    if i==32:return list(itertools.product((False,True),repeat=5))
    return [(n,)for n in (0,1,17,P-1)]
def prover(i,t):
    need(t in points(i));b=lambda v:str(v).lower()
    if i==13:return f'a = ["0", "1", {b(t[0])}, "7", "{t[1]}"]\n'
    if i==17:return ''
    if i==32:return 'a = ["0", "1", "2"]\nb = '+b(t[0])+'\nc = ['+', '.join(map(b,t[1:]))+']\n'
    return f'a = "{t[0]}"\n'
def protocol():return dict(upstream=ZIP,version=V,tools=TOOL,manifest=TOML,compile=CMD,vm=VM,pins={k:sha((D/k).read_bytes()) for k in ('PLAN.md','batch.py','test_batch.py')},selection=inventory(),points={str(i):[prover(i,t)for t in points(i)]for i in PIN})
def run(home,d):
    def check():
        for name,h in TOOL.items():need(sha((home/name).read_bytes())==h,name)
    check();plan=protocol();fs=original();d.mkdir();store(d/'protocol.json',dump(plan))
    for i,h in PIN.items():
        s=fs[f'official/raw/{i}_sample.txt'];need(sha(s)==h);out=d/str(i);out.mkdir();store(out/'main.nr',s)
        with tempfile.TemporaryDirectory()as tmp:
            root=Path(tmp);(root/'src').mkdir();(root/'src/main.nr').write_bytes(s);(root/'Nargo.toml').write_text(TOML)
            env=dict(HOME=tmp,PATH=os.environ['PATH'],TMPDIR=tmp,RAYON_NUM_THREADS='1',NO_COLOR='1')
            def call(exe,cmd):
                try:
                    q=sp.run([home/exe,*cmd],cwd=tmp,env=env,stdin=sp.DEVNULL,capture_output=True,timeout=30)
                    return dict(tool=exe,args=cmd,rc=q.returncode,out=q.stdout.decode(),err=q.stderr.decode())
                except sp.TimeoutExpired as e:return dict(tool=exe,args=cmd,rc=None,out=(e.stdout or b'').decode(errors='replace'),err=(e.stderr or b'').decode(errors='replace'))
            rec=call('nargo',CMD);store(out/'compile.json',dump(rec));print(i,rec['rc'],len(str(rec['err'])),flush=True)
            if rec['rc']!=0:continue
            obj=root/'target/native.json';a=json.loads(obj.read_bytes());need(a['noir_version']==V);store(out/'artifact.json',dump({k:a[k] for k in ('abi','bytecode','noir_version')}));store(out/'raw.bin',gzip.decompress(base64.b64decode(a['bytecode'],validate=True)))
            with (out/'outputs.jsonl').open('x')as fp:
                for j,txt in enumerate(plan['points'][str(i)]):
                    f=root/'Prover.toml';f.write_text(txt);need(f.read_text()==txt);result=call('noir-execute',VM);need(f.read_text()==txt and a==json.loads(obj.read_bytes()))
                    fp.write(json.dumps(dict(index=j,prover=txt,vm=result),sort_keys=True)+'\n');fp.flush();os.fsync(fp.fileno())
    check()
if __name__=='__main__':run(Path(sys.argv[1]).resolve(strict=True),D/'data')
