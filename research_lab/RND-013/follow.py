"""Separate, single reproducibility control, never changing the original missing record."""
from pathlib import Path
import hashlib,json,os,sys,base64,gzip,re,subprocess as sp,tempfile
D=Path(__file__).resolve().parent
P=21888242871839275222246405745257275088548364400416034343698204186575808495617
ID='a_I_7_mono_16'
NARGO='4cf503b44c53438b64cd64f23e3e2ad77869388bb1047c818c4c916b61827c05'
PINS={'H':'72a055bab9f4123c54ed179ffd164aaeca6d31a715c4df65d8033735e7b80b7c','T':'4fed04b60940b3e6892ea5df90db2961eaedaee7b3a6cbbef7f8aa117c5312e9','interrupted':'c216e262def687b2ced58a08617b347aacfcde7a266237d03c82d67f08837381','plan':'1f674065b3d2c822325796d32f69219ee4d1fdd57c4b5f2a6e464fc0ee444027'}
def need(v):
    if not v:raise ValueError('locked control')
def sha(b):return hashlib.sha256(b).hexdigest()
def pinned(p,h):
    b=p.read_bytes();need(sha(b)==h);return b
def oracle(x):
    need(0<=x<P and pow(x,14,P)==x);y=pow(x,3,P);need(y==pow(x,224,P));return y
def output(s):
    hits=re.findall(r'^\[controls\] Circuit output: (0x[0-9a-fA-F]+|[0-9]+)$',s,re.M);need(len(hits)==1);return int(hits[0],0)
def import_data():
    base=D.parent/'RND-012';d=D/'control';d.mkdir();rows=json.loads(pinned(base/'inputs.json','4aac5843d33b414fb7681de16b3c5e4bb8d1d0e272e415933880391eef1e4eb1'));r,=[x for x in rows if x['id']==ID];(d/'input.json').open('x').write(json.dumps(r,sort_keys=True,indent=1)+'\n')
    for name,h in PINS.items():
        p=base/('series/'+name+'/'+ID+'.json' if name in ('H','T') else 'series/plan.json' if name=='plan' else 'interrupted.json');(d/(name+'.json')).open('xb').write(pinned(p,h))
def fetch():
    r=json.loads((D/'control/input.json').read_bytes());need(sha(json.dumps(r,sort_keys=True,separators=(',',':')).encode())=='a0750a37e423f01bbd1136e79565c4d39d3519e01c989e1794e421df6356003f' and r['id']==ID and sha(r['source'].encode())==r['src_sha']);return r
def ref(name):return json.loads(pinned(D/'control'/(name+'.json'),PINS[name]))
def prover(x):return f'x = "{x}"\n'

def run(exe):
    r=fetch();plan=ref('plan');need(sha(exe.read_bytes())==NARGO);out=D/'control/repeat.jsonl'
    with out.open('x') as fp,tempfile.TemporaryDirectory() as temp:
        def emit(item):fp.write(json.dumps(item,sort_keys=True)+'\n');fp.flush();os.fsync(fp.fileno())
        wd=Path(temp);env=dict(PATH=os.environ['PATH'],HOME=temp,TMPDIR=temp,NO_COLOR='1',RAYON_NUM_THREADS='1');(wd/'src').mkdir();(wd/'src/main.nr').write_text(r['source']);(wd/'Nargo.toml').write_text(plan['toml']);art=wd/'target/controls.json'
        def call(args):
            try:
                p=sp.run([exe,*args],cwd=wd,env=env,stdin=sp.DEVNULL,capture_output=True,timeout=20)
                return dict(rc=p.returncode,out=p.stdout.decode(),err=p.stderr.decode())
            except sp.TimeoutExpired as e:return dict(rc=None,timeout=True,out=(e.stdout or b'').decode(errors='replace'),err=(e.stderr or b'').decode(errors='replace'))
        def artifact():
            a=json.loads(art.read_bytes());return {k:a[k] for k in ('abi','bytecode','noir_version')}
        v=call(['--version']);emit(dict(binary=NARGO,version=v,src=sha((wd/'src/main.nr').read_bytes()),toml=sha((wd/'Nargo.toml').read_bytes())))
        c=call(plan['flags']);emit(dict(compile=c));need(c['rc']==0);a=artifact();emit(dict(artifact=a))
        for p in r['points']:
            x=p['input']['x'];f=wd/'Prover.toml';f.write_text(prover(x));wit=wd/'target/controls.gz';wit.unlink(missing_ok=True);q=call(plan['execute']);emit(dict(x=x,prover=sha(f.read_bytes()),run=q,unchanged=(art.is_file() and artifact()==a)))
        need(sha(exe.read_bytes())==NARGO)
def check():
    r=fetch();gap=ref('interrupted');d=D/'control';ver,cp,obj,*runs=[json.loads(x) for x in (d/'repeat.jsonl').read_text().splitlines()];a=obj['artifact'];need(ver['src']==r['src_sha']==gap['source_sha'] and ver['toml']==gap['toml_sha'] and ver['binary']==NARGO and a['noir_version'] in ver['version']['out']);need(cp['compile']['rc']==0 and a==gap['artifact'] and not gap['complete'] and not gap['stdout_available']);need(sha(gzip.decompress(base64.b64decode(a['bytecode'],validate=True)))==r['reference']);xs=[p['input']['x'] for p in r['points']];need(len(runs)==len(set(xs))==len(xs)==14)
    for mode in ['H','T']:
        prev=ref(mode);need(prev['id']==ID and prev['src_sha']==ver['src'] and len(prev['points'])==len(xs))
        for j,(n,p,x) in enumerate(zip(runs,prev['points'],xs,strict=True)):
            need(x==n['x'] and j==p['index'] and n['prover']==p['prover']==sha(prover(x).encode()));need(p['rc']==n['run']['rc']==0 and n['unchanged'] and p['unchanged']);need(oracle(x)==output(n['run']['out'])==output(p['out'])==r['points'][j]['y'])
    return dict(control=len(runs),historical_missing=len(xs),distinct_outputs=len({oracle(x) for x in xs}),same_artifact=True,identical_print=all(cp['compile']['out']==ref(m)['compile']['out'] for m in ['H','T']))
if __name__=='__main__':
    if sys.argv[1]=='import':import_data();fetch()
    else:
        if sys.argv[1]=='run':run(Path(sys.argv[2]).resolve(strict=True))
        x=check();path=D/'control/result.json'
        if sys.argv[1]=='run':path.open('x').write(json.dumps(x,indent=2)+'\n')
        need(json.loads(path.read_bytes())==x);print(x)
