"""The separate language feature control is not a replacement of the baseline."""
from pathlib import Path
import sys,hashlib,os,subprocess as sp,tempfile,json,base64,gzip
from batch import D,sha,need,protocol,dump,store,TOOL,VM,V,TOML,original
PRIMARY='ef4ffc689f8280c3f0cd6eb5ea8ad3fd38bb2392371f36f715c49d263678c522'
PIN={32:'d37b73ebb3c88b3c286530a6a66ed5c526eb7391530fead4b0d970d59bb1e001'}
CMD=['compile','--force','--print-acir','-Zenums']
def data_hash(d):return sha(b''.join(f.relative_to(d).as_posix().encode()+b'\0'+hashlib.sha256(f.read_bytes()).digest() for f in sorted(d.rglob('*')) if f.is_file()))
def plan():
    need(data_hash(D/'data')==PRIMARY);p=protocol();need((D/'data/protocol.json').read_bytes()==dump(p))
    return dict(original_hash=PRIMARY,tools=TOOL,source=PIN[32],version=V,compile=CMD,vm=VM,points={'32':p['points']['32']},hashes={k:sha((D/k).read_bytes())for k in ['CONTROL.md','control.py','test_control.py']})
def run(home,out):
    config=plan();src=original()['official/raw/32_sample.txt'];need(sha(src)==PIN[32]);need(all(sha((home/k).read_bytes())==h for k,h in TOOL.items()))
    out.mkdir();store(out/'protocol.json',dump(config));store(out/'main.nr',src)
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);(root/'src').mkdir();(root/'src/main.nr').write_bytes(src);(root/'Nargo.toml').write_text(TOML)
        def call(exe,cmd):
            try:
                r=sp.run([home/exe,*cmd],cwd=tmp,timeout=30,capture_output=True,env=dict(TMPDIR=tmp,HOME=tmp,PATH=os.environ['PATH'],RAYON_NUM_THREADS='1',NO_COLOR='1'),stdin=sp.DEVNULL)
                return dict(tool=exe,args=cmd,rc=r.returncode,out=r.stdout.decode(),err=r.stderr.decode())
            except sp.TimeoutExpired as e:return dict(tool=exe,args=cmd,rc=None,out=(e.stdout or b'').decode(errors='replace'),err=(e.stderr or b'').decode(errors='replace'))
        q=call('nargo',CMD);store(out/'compile.json',dump(q));print('build',q['rc'])
        if q['rc']==0:
            obj=root/'target/native.json';a=json.loads(obj.read_bytes());need(a['noir_version']==V);store(out/'artifact.json',dump({k:a[k] for k in ('abi','bytecode','noir_version')}));store(out/'raw.bin',gzip.decompress(base64.b64decode(a['bytecode'],validate=True)))
            with (out/'outputs.jsonl').open('x') as fp:
                for j,txt in enumerate(config['points']['32']):
                    f=root/'Prover.toml';f.write_text(txt);need(f.read_text()==txt);z=call('noir-execute',VM);need(f.read_text()==txt and json.loads(obj.read_bytes())==a)
                    fp.write(json.dumps(dict(index=j,prover=txt,vm=z),sort_keys=True)+'\n');fp.flush();os.fsync(fp.fileno())
    need(data_hash(D/'data')==PRIMARY and all(sha((home/k).read_bytes())==h for k,h in TOOL.items()))
if __name__=='__main__':run(Path(sys.argv[1]).resolve(strict=True),D/'extra')
