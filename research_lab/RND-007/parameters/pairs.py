"""Noir argument corpus -> fixed identity templates S and C; no external inputs."""
from pathlib import Path
import base64, gzip, hashlib, json, os, re, subprocess, sys, tempfile

HERE=Path(__file__).resolve().parent
NARGO='4cf503b44c53438b64cd64f23e3e2ad77869388bb1047c818c4c916b61827c05'
VM='45b6c0447acd4456bfe8e18b3cf4a2412e63a91084b6159c9a8c01a5e333f4b2'
VERSION='1.0.0-rc.4+9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
XS=(0,1,2,17)
TEST='''#[test]
fn shift(a: u8, b: u8) {
    let x = a as Field;
    let t = b as Field;
    let y = (x+t)*(x+t) - 2*x*t - t*t;
    assert_eq(y,x*x);
}
'''
PARAMS=['test','--only-fuzz','--test-threads','1','--corpus-dir','corpus','--fuzz-max-executions','1024','--fuzz-timeout','5']
TOML='[package]\nname = "identity"\ntype = "{}"\nauthors = []\n[dependencies]\n'

def require(ok):
    if not ok:raise ValueError('incomplete or inconsistent identity corpus')
def digest(b):return hashlib.sha256(b).hexdigest()
def store(p,x):p.write_text(json.dumps(x,indent=2,ensure_ascii=False)+'\n')
def pair(b):
    d=json.loads(b);require(set(d)=={'a','b'} and all(type(x) is str and re.fullmatch('0x[0-9a-fA-F]{2}',x) for x in d.values()))
    return int(d['a'],16),int(d['b'],16)
def source(a,b,name):
    require(name in ('S','C') and 0<=a<=255 and 0<=b<=255)
    s='fn main(x: pub Field) -> pub Field {\n    let v: Field = '+str(a+1)+' * x;\n'
    if name=='S':s+='    let t: Field = '+str(b+1)+';\n    (v + t) * (v + t) - 2 * v * t - t * t\n'
    else:s+='    v * v\n'
    return s+'}\n'
def answer(txt):
    m=re.findall(r'Circuit output:\s*(0x[0-9a-fA-F]+|[0-9]+)\s*$',txt)
    require('Circuit witness successfully solved' in txt and len(m)==1);return int(m[0],0)

def call(exe,args,wd):
    env=dict(HOME=str(wd),TMPDIR=str(wd),NO_COLOR='1',RAYON_NUM_THREADS='1',PATH=os.environ['PATH'])
    try:
        r=subprocess.run([exe,*args],cwd=wd,env=env,timeout=40,capture_output=True,stdin=subprocess.DEVNULL)
        return dict(args=args,rc=r.returncode,out=r.stdout.decode(),err=r.stderr.decode())
    except subprocess.TimeoutExpired as e:
        return dict(args=args,rc=None,out=(e.stdout or b'').decode(),err=(e.stderr or b'').decode(),error='timeout')

def run(d):
    n=Path(os.environ['NARGO']).resolve(strict=True);vm=n.with_name('noir-execute')
    require(digest(n.read_bytes())==NARGO and digest(vm.read_bytes())==VM)
    d.mkdir();(d/'programs').mkdir();(d/'retained').mkdir();(d/'lib.nr').write_text(TEST)
    store(d/'plan.json',dict(nargo=NARGO,vm=VM,params=PARAMS,inputs=list(XS),hashes={p:digest((HERE/p).read_bytes()) for p in ['DESIGN.md','test_pairs.py','pairs.py']}))
    with tempfile.TemporaryDirectory() as wd:
        wd=Path(wd);(wd/'src').mkdir();(wd/'src/lib.nr').write_text(TEST);(wd/'Nargo.toml').write_text(TOML.format('lib'))
        res=call(n,PARAMS,wd);store(d/'test.json',res)
        for p in sorted((wd/'corpus/identity/shift').glob('*.json')):(d/'retained'/p.name).write_bytes(p.read_bytes())
        require(res['rc']==0 and '1 test passed' in res['out'])
    retained=sorted(set(pair(p.read_bytes()) for p in (d/'retained').glob('*.json')));require(retained)
    for a,b in retained:
        for m in 'SC':
            unit=d/'programs'/f'{a}_{b}_{m}';unit.mkdir();src=source(a,b,m);(unit/'main.nr').write_text(src)
            log={};record=unit/'run.json'
            with tempfile.TemporaryDirectory() as wd:
                wd=Path(wd);(wd/'src').mkdir();(wd/'src/main.nr').write_text(src);(wd/'Nargo.toml').write_text(TOML.format('bin'))
                log['compile']=call(n,['compile','--force','--print-acir','--deny-warnings'],wd);store(record,log)
                if log['compile']['rc']!=0:continue
                art=json.loads((wd/'target/identity.json').read_bytes());log['bytecode']=art['bytecode'];log['version']=art['noir_version'];log['abi']=art['abi']
                log['info']=call(n,['info'],wd);log['executions']={};store(record,log)
                for x in XS:
                    (wd/'Prover.toml').write_text(f'x = "{x}"\n')
                    log['executions'][str(x)]=call(vm,['-a','target/identity.json','-p','Prover.toml'],wd);store(record,log)
    require(digest(n.read_bytes())==NARGO and digest(vm.read_bytes())==VM)

def analyse(d):
    plan=json.loads((d/'plan.json').read_bytes());res=json.loads((d/'test.json').read_bytes())
    require(plan['nargo']==NARGO and plan['vm']==VM and plan['inputs']==list(XS) and plan['params']==res['args']==PARAMS)
    require(all(digest((HERE/k).read_bytes())==v for k,v in plan['hashes'].items()) and (d/'lib.nr').read_text()==TEST)
    require(res['rc']==0 and '1 test passed' in res['out'])
    seeds={p.name:dict(pair=list(pair(p.read_bytes())),sha256=digest(p.read_bytes())) for p in sorted((d/'retained').iterdir())}
    keys=sorted({tuple(x['pair']) for x in seeds.values()});require(keys and {p.name for p in (d/'programs').iterdir()}=={f'{a}_{b}_{m}' for a,b in keys for m in 'SC'})
    records=[];issues=[];same=0
    for a,b in keys:
        hashes=[]
        for m in 'SC':
            unit=d/'programs'/f'{a}_{b}_{m}';src=(unit/'main.nr').read_text();require(src==source(a,b,m))
            log=json.loads((unit/'run.json').read_bytes());row=dict(id=unit.name,source=digest(src.encode()),checked=0);records.append(row)
            if any(log.get(k,{}).get('rc')!=0 for k in ('compile','info')):issues.append([unit.name,'command']);continue
            if any(log[k]['err'] or re.search(r'(?im)^\s*warning',log[k]['out']) for k in ('compile','info')):issues.append([unit.name,'diagnostic'])
            require(log['version']==VERSION and log['abi']['return_type']=={'abi_type':{'kind':'field'},'visibility':'public'})
            byte=gzip.decompress(base64.b64decode(log['bytecode'],validate=True));h=digest(byte);hashes.append(h);row['acir']=h
            ops=re.findall(r'\|\s*identity\s*\|\s*main\s*\|\s*(\d+)\s*\|\s*0\s*\|',log['info']['out']);require(len(ops)==1);row['ops']=int(ops[0]);row['values']=[]
            require(set(log['executions'])==set(map(str,XS)))
            for x in XS:
                r=log['executions'][str(x)]
                if r['rc']!=0:issues.append([unit.name,x,'execution']);continue
                y=answer(r['out']);row['values'].append(y);row['checked']+=1
                if y!=((a+1)*x)**2:issues.append([unit.name,x,'value'])
        same+=int(len(hashes)==2 and hashes[0]==hashes[1])
    return dict(seeds=seeds,pairs=len(keys),programs=len(records),unique_sources=len({r['source'] for r in records}),unique_acir=len({r['acir'] for r in records if 'acir' in r}),same_acir=same,executions=sum(r['checked'] for r in records),issues=issues,rows=records)
if __name__=='__main__':
    d=Path(sys.argv[2]);f=d/'summary.json'
    if sys.argv[1]=='run':run(d)
    v=analyse(d)
    if sys.argv[1]=='run':store(f,v)
    else:require(v==json.loads(f.read_bytes()))
    print({k:x for k,x in v.items() if k not in ('seeds','rows')});require(not v['issues'])
