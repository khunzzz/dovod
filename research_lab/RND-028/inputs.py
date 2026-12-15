"""Only archived author controls. The native catalog contains no stored proof or status."""
import base64,hashlib,zipfile,csv,io,gzip,json,re,sys
from pathlib import Path
D=Path(__file__).resolve().parent
P=21888242871839275222246405745257275088548364400416034343698204186575808495617
VERSION='1.0.0-rc.4+9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
PINS={9:(79,'8f7844a92916404da8e64a6130568623c8720a508541bde50a3d3af17aff57dc'),14:(117,'3e27fb4d638197d9d46264401ebd20ebd9e43fa9e9474e90c1a77610bcac9843'),15:(189,'a1df8d1b0280f436e777a6ebfeaed280a889e827d54041b66e983e529eb802bb'),24:(45,'3694ab4a885d60447de6eb9267d0a45e079d3fc36cb0c1c164d08f51187ac40c')}
def sha(b):return hashlib.sha256(b).hexdigest()
def need(x,msg='contract'):
    if not x:raise ValueError(msg)
def enc(v):return (json.dumps(v,separators=(',',':'),sort_keys=True)+'\n').encode()
def archive(n):
    r=f'RND-{n:03}';b=(D/(r+'.zip')).read_bytes();count,h=PINS[n];need(sha(b)==h,r)
    with zipfile.ZipFile(io.BytesIO(b))as z:
        names=z.namelist();need(len(names)==len(set(names))==count and not z.testzip() and all(s.startswith(r+'/') and '..' not in Path(s).parts for s in names),r)
        data={s[len(r)+1:]:z.read(s)for s in names}
    lines=data.pop('SHA256SUMS').decode().splitlines();need(len(lines)==len(data) and set(lines)=={sha(v)+'  '+k for k,v in data.items()},r+' manifest');return data

def solved(args,v):
    need(v['rc']==0 and v['err']=='' and v['args']==['-a','target/positive.json','-p','Prover.toml']);head='[positive] Circuit witness successfully solved\n[positive] Circuit output: ';s=v['out'];need(s.startswith(head));text=s[len(head):].strip();vals=[int(x,0)for x in text.strip('()').split(', ')];need(len(vals)==len(args) and all(0<=x<P for x in [*args,*vals]));return args,vals

def get(n,a,k):
    if n==9:
        v=json.loads(a['series/'+k+'.json']);need(v['id']==k);obj=dict(abi=v['abi'],noir_version=v['version'],bytecode=v['bytecode']);src=v['source'].encode();build=v['compile'];vm=[solved([r['x']],r['run'])for r in v['executions']]
    elif n==24:
        v=json.loads(a['data/'+k+'.json']);need(v['id']==k);obj=v['artifact'];src=v['src'].encode();build=v['compile'];vm=[solved([r['x']],r)for r in v['vm']]
    else:
        pre=('data/log/'if n==14 else 'data/')+k+'/';obj=json.loads(a[pre+'object.json']);src=a[pre+'main.nr'];build=json.loads(a[pre+'build.json']);xs=json.loads(a['data/plan.json'])['points']
        if n==14:vm=[solved([x],json.loads(a[pre+f'point{i}.json']))for i,x in enumerate(xs)]
        else:
            vm=[]
            for args,line in zip(xs,a[pre+'runs.jsonl'].splitlines(),strict=True):
                r=json.loads(line);need(r['prover']==f'x = "{args[0]}"\ny = "{args[1]}"\n');vm.append(solved(args,r['process']))
        need(a['data/wire/'+k+'.bin' if n==14 else pre+'wire.bin']==gzip.decompress(base64.b64decode(obj['bytecode'])))
    need(build['rc']==0 and not build['err']and build['args']==['compile','--force','--print-acir'],k);need(len(vm)=={9:5,24:7,14:4,15:5}[n]);need(obj['noir_version']==VERSION,k)
    field={'kind':'field'};arity=2 if n==15 else 1;ret=field if arity==1 else dict(kind='tuple',fields=[field,field]);need(obj['abi']==dict(abi_version=1,parameters=[dict(name=x,type=field,visibility='public')for x in 'xy'[:arity]],return_type=dict(abi_type=ret,visibility='public'),error_types={}),k+' abi');h=sha(gzip.decompress(base64.b64decode(obj['bytecode'],validate=True)))
    return dict(id=k,origin=n,sha=h,src=sha(src),artifact=obj,vm=vm,print=build['out'],arity=arity)

def records():
    idx=(D/'Noir-index-027.csv').read_bytes();need(sha(idx)=='8d6f2f03e8f716424e5bbdf7d466007cb1ae7bcb893bd8ba8d4615cfbc2112d1');lookup={r['id']:r for r in csv.DictReader(io.StringIO(idx.decode()))};need(len(lookup)==259);out=[]
    for n in [9,24,14,15]:
        a=archive(n);prefix={9:'012_b_',24:'',14:'014_',15:'015_'}[n]
        if n==9:ks=[Path(s).stem for s in a if re.fullmatch('series/[^/]+_fold.json',s)]
        elif n==24:ks=[Path(s).stem for s in a if s.startswith('data/r24_')and s.endswith('.json')]
        else:ks=[Path(s).parent.name for s in a if s.endswith('/object.json')]
        need(len(ks)=={9:24,24:12,14:12,15:32}[n],(n,len(ks)))
        order=sorted(ks) if n!=24 else [r['id'] for r in json.loads(a['controls.json'])]
        need(sorted(order)==sorted(ks),n)
        for k in order:
            v=get(n,a,k);r=lookup[prefix+k];need((r['origin'],r['acir_sha'],r['source_sha'])==('own',v['sha'],v['src']),k+' index');out.append(v)
    need(len({r['id']for r in out})==len({r['sha']for r in out})==len(out)==80);return out

def refs(rs):return [dict(id=r['id'],sha=r['sha'],bytecode=r['artifact']['bytecode'])for r in rs]
if __name__=='__main__':
    rs=records();p=D/'deep.json';b=enc(refs(rs[36:]));
    if sys.argv[1:]==['freeze']:
        for k,part in [('catalog',rs[:24]),('controls',rs[24:36])]:need(refs(part)==json.loads((D.parent.parent/'src/positive_replay'/(k+'.json')).read_bytes()),k)
        p.open('xb').write(b)
    need(p.read_bytes()==b);print(len(rs),sum(len(r['vm']) for r in rs),len(b),sha(b))
