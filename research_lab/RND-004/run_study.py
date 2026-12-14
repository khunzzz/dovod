"""Compile the registered 60 tasks. Always write to a fresh output directory."""
import sys,os,re,subprocess,hashlib,json,base64,gzip,tempfile,shutil,platform
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from study import design,prepare,points,direct,evaluate
VERSION='1.0.0-rc.4+9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
NARGO='4cf503b44c53438b64cd64f23e3e2ad77869388bb1047c818c4c916b61827c05'
VM='45b6c0447acd4456bfe8e18b3cf4a2412e63a91084b6159c9a8c01a5e333f4b2'
TOML='[package]\nname = "algebra"\ntype = "bin"\nauthors = []\n\n[dependencies]\n'
def digest(v):return hashlib.sha256(v).hexdigest()
def tool():
    n=Path(os.environ['NARGO']).resolve(strict=True);vm=n.with_name('noir-execute')
    if digest(n.read_bytes())!=NARGO or digest(vm.read_bytes())!=VM:raise ValueError('Toolchain digest mismatch; use pinned GNU/Linux x86-64 release')
    return n,vm

def call(root,*args):
    cp=subprocess.run(args,cwd=root,capture_output=True,text=True,timeout=40,env={'PATH':os.environ['PATH'],'HOME':str(root.resolve()),'RAYON_NUM_THREADS':'1','NO_COLOR':'1'})
    if cp.returncode:raise RuntimeError((cp.stdout+cp.stderr).replace(str(root),'.')[:1200])
    if cp.stderr.strip():raise RuntimeError(cp.stderr[:500])
    return cp.stdout

def output_value(s):
    m=re.findall(r'Circuit output:\s*(0x[0-9a-fA-F]+|[0-9]+)\s*$',s)
    if len(m)!=1 or 'Circuit witness successfully solved' not in s:raise ValueError(s[:300])
    return int(m[0],16 if m[0].startswith('0x') else 10)

def count(s):
    m=re.findall(r'\|\s*algebra\s*\|\s*main\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|',s)
    if len(m)!=1 or int(m[0][1])!=0:raise ValueError(s[:300])
    return int(m[0][0])

def pair(case,parent,tools):
    row={'id':'_'.join(map(str,case)),'status':'error','variants':{},'observations':[]}
    try:
        n,vm=tools;meta=prepare(*case);src=meta.pop('sources');row.update(meta);abi=None
        pts=list(points(case[0],case[1]));row['observations']=[{'x':x,'z':z,'ref':direct(case[2],case[3],z)} for x,z in pts]
        for label,code in src.items():
            folder=parent/meta['id']/label;(folder/'src').mkdir(parents=True)
            (folder/'Nargo.toml').write_text(TOML);(folder/'src/main.nr').write_text(code)
            acir=call(folder,n,'compile','--force','--print-acir','--deny-warnings')
            path=folder/'target/algebra.json';data=json.loads(path.read_bytes());raw=gzip.decompress(base64.b64decode(data['bytecode'],validate=True))
            if abi is None:abi=data['abi']
            assert abi==data['abi'] and data['noir_version']==VERSION
            assert [v['name'] for v in abi['parameters']]==(['x'] if case[0]=='I' else ['x','z'])
            assert all(v['type']=={'kind':'field'} for v in abi['parameters'])
            assert abi['return_type']=={'abi_type':{'kind':'field'},'visibility':'public'}
            info=call(folder,n,'info');ops=count(info);assert ops>0 and raw
            assert json.loads(path.read_bytes())['bytecode']==data['bytecode']
            row['variants'][label]=dict(ops=ops,size=len(raw),acir_sha256=digest(raw),nr_sha256=digest(code.encode()),info=info,acir=acir,source=code,bytecode=data['bytecode'],abi=abi)
            for rec in row['observations']:
                x,z=rec['x'],rec['z'];inputs=f'x = "{x}"\n'
                if case[0]=='II':inputs+=f'z = "{z}"\n'
                (folder/'Prover.toml').write_text(inputs)
                y=output_value(call(folder,vm,'-a','target/algebra.json','-p','Prover.toml'));rec[label]=y
                assert y==rec['ref']==evaluate(meta['h'],x)
        row['status']='ok'
    except Exception as e:row['error']=type(e).__name__+': '+str(e)
    return row

def main(dst):
    tools=tool();dst.mkdir(exist_ok=False);cases=list(design());ok=0
    (dst/'environment.json').write_text(json.dumps(dict(version=VERSION,compiler=NARGO,vm=VM,python=platform.python_version(),platform=platform.machine(),mission=digest(Path(__file__).with_name('MISSION.md').read_bytes())),indent=2)+'\n')
    with tempfile.TemporaryDirectory() as td,ThreadPoolExecutor(2) as pool:
        for row in pool.map(lambda c:pair(c,Path(td),tools),cases):
            (dst/(row['id']+'.json')).write_text(json.dumps(row,indent=1,sort_keys=True)+'\n');ok+=row['status']=='ok'
            print(row['id'],row['status'],[e['ops'] for e in row['variants'].values()],row.get('error','')[:120],flush=True)
    if ok!=len(cases):raise SystemExit('Incomplete: '+str(ok)+' of '+str(len(cases)))
if __name__=='__main__':main(Path(sys.argv[1]).resolve())
