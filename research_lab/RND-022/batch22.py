"""Compile only unmodified inputs from a fixed corpus. Do not execute outputs."""
import base64,csv,gzip,hashlib,io,json,os,subprocess as sp,sys,tempfile,zipfile
from pathlib import Path
D=Path(__file__).resolve().parent
PIN='4461653304c35c1c6962a25b935e594d757a26db71bdb5e5a4d32ebd5da2fff8'
INNER='1365000c792140fe18c7aecca06a8d4f316139af62ac0900f92103947835f9f0'
NARGO='4cf503b44c53438b64cd64f23e3e2ad77869388bb1047c818c4c916b61827c05'
V='1.0.0-rc.4+9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
CMD=['compile','--force','--print-acir'];MODES={'standard':CMD,'enums':CMD+['-Zenums']}
TOML='[package]\nname="native"\ntype="bin"\nauthors=[]\n[dependencies]\n'
def need(v,msg='invariant'):
    if not v:raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def dump(v):return (json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':'))+'\n').encode()
def unpack(data,pin,prefix,n):
    need(sha(data)==pin,prefix)
    with zipfile.ZipFile(io.BytesIO(data))as z:
        ns=z.namelist();need(len(ns)==len(set(ns))==n and not z.testzip()and all(k.startswith(prefix)and '..'not in Path(k).parts for k in ns),prefix)
        return {s[len(prefix):]:z.read(s)for s in ns}
def old():return unpack((D/'RND-017.zip').read_bytes(),PIN,'RND-017/',51)
def validate(rows,texts):
    need(len(rows)==len({r['id'] for r in rows})==len({r['source_sha']for r in rows})==220)
    subset={r['id']:r for r in rows if r['origin'] in ('sample','sample_comptime')};need(len(subset)==64 and texts.keys()==subset.keys())
    for k,r in subset.items():need(sha(texts[k])==r['source_sha']and len(texts[k])==int(r['source_bytes']),k)
def inputs():
    a=old();inner=unpack(a['RND-016.zip'],INNER,'RND-016/',156);rows=list(csv.DictReader(a['index.csv'].decode().splitlines()));texts={}
    for r in rows:
        if r['origin']not in ('sample','sample_comptime'):continue
        key='official/raw/'+r['id']+'.txt';need(r['path']=='RND-016.zip!RND-016/'+key);texts[r['id']]=inner[key]
    validate(rows,texts);return rows,texts
def raw(a):
    need(a['noir_version']==V and isinstance(a['abi'],dict));buf=gzip.decompress(base64.b64decode(a['bytecode'],validate=True));need(buf);return buf
def run(exe,d):
    exe=exe.resolve(strict=True);need(sha(exe.read_bytes())==NARGO,'nargo');rows,texts=inputs();d.mkdir()
    protocol=dict(archive=PIN,nargo=NARGO,version=V,timeout=30,manifest=TOML,modes=MODES,inputs={k:sha(t) for k,t in texts.items()},plan=sha((D/'PLAN.md').read_bytes()))
    (d/'protocol.json').open('xb').write(dump(protocol))
    for k,src in texts.items():
        for mode,args in MODES.items():
            with tempfile.TemporaryDirectory()as td:
                q=Path(td);(q/'src').mkdir();(q/'src/main.nr').write_bytes(src);(q/'Nargo.toml').write_text(TOML)
                env=dict(PATH=os.environ['PATH'],HOME=td,TMPDIR=td,NO_COLOR='1',RAYON_NUM_THREADS='1')
                try:
                    p=sp.run([exe,*args],cwd=td,env=env,capture_output=True,timeout=30,stdin=sp.DEVNULL);rc,out,err=p.returncode,p.stdout,p.stderr
                except sp.TimeoutExpired as e:rc,out,err=None,e.stdout or b'',e.stderr or b''
                need((q/'src/main.nr').read_bytes()==src,k);a=None;art=q/'target/native.json'
                if art.is_file():
                    obj=json.loads(art.read_bytes());a={f:obj[f] for f in ('noir_version','abi','bytecode')};raw(a)
                row=dict(id=k,source=sha(src),mode=mode,args=args,rc=rc,out=out.decode(),err=err.decode(),artifact=a)
                dest=d/mode;dest.mkdir(exist_ok=True);(dest/(k+'.json')).open('xb').write(dump(row))
    need(sha(exe.read_bytes())==NARGO)
if __name__=='__main__':run(Path(sys.argv[1]),D/'runs')
