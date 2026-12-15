"""Fixed positive word maps only. Source, VM and ABI independent of the Rust proof."""
import base64,gzip,hashlib,os,json,re,sys,subprocess as sp,tempfile
from pathlib import Path
D=Path(__file__).resolve().parent
VERSION='1.0.0-rc.4+9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
PINS={'nargo':'4cf503b44c53438b64cd64f23e3e2ad77869388bb1047c818c4c916b61827c05','noir-execute':'45b6c0447acd4456bfe8e18b3cf4a2412e63a91084b6159c9a8c01a5e333f4b2'}
TOML='[package]\nname="word"\ntype="bin"\nauthors=[]\n[dependencies]\n'
BUILD=['compile','--force','--print-acir'];VM=['-a','target/word.json','-p','Prover.toml']
def sha(b):return hashlib.sha256(b).hexdigest()
def dump(x):return (json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False)+'\n').encode()
def need(v,k='contract'):
    if not v:raise ValueError(k)
def cases():return [(g,m,n)for g in ('swap','merge','select')for m,n in ((8,8),(8,32),(16,64),(32,128))]
def name(g,m,n):return f'word_{g}_{m}_{n}'
def mask(n):return ((1<<n)-1)//3
def source(g,m,n):
    need((g,m,n) in cases());a='x' if m==n else f'x as u{n}';c=mask(n);body={'swap':f'let t = (u ^ y) & {c}; (u ^ t, y ^ t)','merge':f'((u ^ y) ^ {c}, u & y)','select':f'(u ^ y, u & {c})'}[g]
    return f'fn main(x: u{m}, y: u{n}) -> pub (u{n}, u{n}) {{\n    let u = {a};\n    {body}\n}}\n'
def answer(g,m,n,x,y):
    need((g,m,n)in cases() and 0<=x<1<<m and 0<=y<1<<n);a=mask(n);b=((1<<n)-1)^a
    if g=='swap':return ((x&b)|(y&a),(x&a)|(y&b))
    if g=='merge':return ((x^y)^a,x&y)
    return (x^y,x&a)
def points(m,n):
    a=(1<<m)-1;b=(1<<n)-1;return [(0,0),(0,b),(a,0),(a,b),(1,2),(2,1),(mask(m),b-mask(n)),(a-mask(m),mask(n)),(1<<(m-1),1<<(n-1)),(17,131)]
def plan():return dict(tools=PINS,version=VERSION,manifest=TOML,build=BUILD,vm=VM,sources={name(*t):sha(source(*t).encode())for t in cases()},pins={s:sha((D/s).read_bytes())for s in ['PLAN.md','words.py','test_words.py']})
def call(exe,args,p):
    q=sp.run([exe,*args],cwd=p,env=dict(PATH=os.environ['PATH'],HOME=str(p),TMPDIR=str(p),RAYON_NUM_THREADS='1',NO_COLOR='1',LC_ALL='C.UTF-8'),stdin=sp.DEVNULL,capture_output=True,timeout=30);return dict(args=args,rc=q.returncode,out=q.stdout.decode(),err=q.stderr.decode())
def run(home,d):
    home=home.resolve(strict=True)
    def check():need({k:sha((home/k).read_bytes())for k in PINS}==PINS,'tools')
    check();d.mkdir();(d/'plan.json').open('xb').write(dump(plan()))
    for t in cases():
        g,m,n=t;k=name(*t);src=source(*t);z=dict(id=k,source=src,vm=[])
        with tempfile.TemporaryDirectory()as td:
            p=Path(td);(p/'src').mkdir();(p/'src/main.nr').write_text(src);(p/'Nargo.toml').write_text(TOML);z['compile']=call(home/'nargo',BUILD,p)
            if z['compile']['rc']==0:
                target=p/'target/word.json';obj=json.loads(target.read_bytes());z['artifact']={key:obj[key]for key in ('abi','noir_version','bytecode')}
                for x,y in points(m,n):
                    (p/'Prover.toml').write_text(f'x="{x}"\ny="{y}"\n');z['vm'].append(dict(x=x,y=y,**call(home/'noir-execute',VM,p)))
                need(json.loads(target.read_bytes())==obj and (p/'src/main.nr').read_text()==src)
        (d/(k+'.json')).open('xb').write(dump(z));print(k,z['compile']['rc'],len(z['vm']),sum(r['rc']==0 for r in z['vm']))
    check()
def catalog(d):
    need((d/'plan.json').read_bytes()==dump(plan()));out=[];need({p.name for p in d.iterdir()}=={'plan.json'}|{name(*t)+'.json'for t in cases()})
    for t in cases():
        g,m,n=t;k=name(*t);z=json.loads((d/(k+'.json')).read_bytes());need(z['source']==source(*t)and z['id']==k and z['compile']['rc']==0 and z['compile']['args']==BUILD,k);a=z['artifact'];abi=a['abi'];need(a['noir_version']==VERSION,k)
        integer=lambda w:dict(kind='integer',sign='unsigned',width=w)
        need(abi['parameters']==[dict(name=key,type=integer(width),visibility='private')for key,width in [('x',m),('y',n)]] and abi['return_type']==dict(abi_type=dict(kind='tuple',fields=[integer(n),integer(n)]),visibility='public'),k)
        for (x,y),r in zip(points(m,n),z['vm'],strict=True):
            match=re.fullmatch(r'\[word\] Circuit witness successfully solved\s+\[word\] Circuit output: \((\d+), (\d+)\)\s*',r['out']);need(r['rc']==0 and r['args']==VM and (x,y)==(r['x'],r['y']) and match and tuple(map(int,match.groups()))==answer(*t,x,y),(k,x,y,r['out'][:130]))
        raw=gzip.decompress(base64.b64decode(a['bytecode'],validate=True));need(raw);out.append(dict(id=k,sha=sha(raw),m=m,n=n,bytecode=a['bytecode']))
    need(len({r['sha']for r in out})==12);return out
if __name__=='__main__':
    if sys.argv[1:]:run(Path(sys.argv[1]),D/'data');(D/'word_catalog.json').open('xb').write(dump(catalog(D/'data')))
    need((D/'word_catalog.json').read_bytes()==dump(catalog(D/'data')));print('checked',sum(len(points(m,n))for _,m,n in cases()))
