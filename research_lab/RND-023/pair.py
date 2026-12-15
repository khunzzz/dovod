"""Pinned positive controls only. Input is the sealed corpus, not a command-line program."""
from pathlib import Path
import io,os,sys,csv,json,gzip,base64,zipfile,hashlib,subprocess as sp,tempfile
from collections import defaultdict
D=Path(__file__).resolve().parent
ZIP='3a611ed6d329191016be6a665117b2a0174e127b6cd7c51b8d406576721e9aa9'
OLD='4461653304c35c1c6962a25b935e594d757a26db71bdb5e5a4d32ebd5da2fff8'
CLI='d5d0281587e125eda58395d89c5ccaebc65b37823324b86b10239a447cdd68ff'
VER='1.0.0-rc.4+9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
ARGS=['scan','control.json','--fixed','all-params','--targets','all','--format','json','--no-solve','--no-refine']
def sha(b):return hashlib.sha256(b).hexdigest()
def need(v,msg='invalid input'):
    if not v:raise ValueError(msg)
def dump(x):return (json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':'))+'\n').encode()
def unpack(b,h,n,prefix):
    need(sha(b)==h,prefix)
    with zipfile.ZipFile(io.BytesIO(b))as z:
        ns=z.namelist();need(not z.testzip()and len(ns)==len(set(ns))==n and all(k.startswith(prefix)and '..'not in Path(k).parts for k in ns),prefix);return {k[len(prefix):]:z.read(k)for k in ns}
def fixed():
    z=unpack((D/'RND-022.zip').read_bytes(),ZIP,159,'RND-022/');prior=unpack(z['RND-017.zip'],OLD,51,'RND-017/');by={r['id']:r for r in csv.DictReader(z['pairs.csv'].decode().splitlines())};cs=defaultdict(list);proofs={};inputs={}
    for r in csv.DictReader(z['constants.csv'].decode().splitlines()):
        k=r['id'];need(k.endswith('_sample_comptime') and int(r['position'])==len(cs[k])and r['sha']==by[k]['enums_sha']);cs[k].append(int(r['value']))
    for k,values in cs.items():proofs[k]=(list(range(len(values))),values,by[k]['enums_sha'])
    for row in json.loads(prior['results.json'])['cases']:
        k=str(row['id'])+'_sample';need(k not in proofs and by[k]['chosen']==row['mode']);w=row['inputs'];proofs[k]=(list(range(w,w+row['slots'])),row['constants'],row['sha'])
    need(len(cs)==20 and len(proofs)==24)
    for k,(w,vals,h) in sorted(proofs.items()):
        p=by[k];m=p['chosen'];run=json.loads(z['runs/'+m+'/'+k+'.json']);a=run['artifact'];need(run['id']==k and run['source']==p['source_sha']and run['rc']==0 and run['mode']==m and a['noir_version']==VER,k)
        need(sha(gzip.decompress(base64.b64decode(a['bytecode'],validate=True)))==h==p[m+'_sha'],k)
        need('return values: ['+', '.join(f'w{i}'for i in w)+']' in run['out'].splitlines(),k)
        inputs[k]=dict(mode=m,sha=h,source=run['source'],outputs=w,constants=vals,internal=[12] if k=='13_sample' else [],warning='warning: Return variable contains a constant value' in run['err'].splitlines(),bytecode=a['bytecode'])
    return inputs

def run(exe,folder):
    exe=exe.resolve(strict=True);need(sha(exe.read_bytes())==CLI,'RND-021 binary');records=fixed();folder.mkdir()
    for k,t in records.items():
        with tempfile.TemporaryDirectory()as td:
            payload=dump(dict(noir_version=VER,bytecode=t['bytecode']));p=Path(td)/'control.json';p.write_bytes(payload)
            q=sp.run([exe,*ARGS],cwd=td,stdin=sp.DEVNULL,capture_output=True,timeout=20,env=dict(PATH=os.environ['PATH'],HOME=td,TMPDIR=td,LC_ALL='C.UTF-8',NO_COLOR='1'));need(p.read_bytes()==payload,k)
            record=dict(id=k,sha=t['sha'],input_sha=sha(payload),binary=CLI,args=ARGS,rc=q.returncode,err=q.stderr.decode(),out=q.stdout.decode());(folder/(k+'.json')).open('xb').write(dump(record))
    need(sha(exe.read_bytes())==CLI)
if __name__=='__main__':run(Path(sys.argv[1]),D/'runs')
