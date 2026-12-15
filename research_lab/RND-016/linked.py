"""Bind the two closed Rust studies to this index, never to uncompiled printouts."""
import csv,io,json,os,subprocess,sys,tempfile,zipfile
from pathlib import Path
from census import D,sha,need,encode
from owned import PINS,decode
BUNDLES={'014':'3e27fb4d638197d9d46264401ebd20ebd9e43fa9e9474e90c1a77610bcac9843','015':'a1df8d1b0280f436e777a6ebfeaed280a889e827d54041b66e983e529eb802bb'}

def load(n):
    blob=(D/'verified'/('RND-'+n+'.zip')).read_bytes();need(sha(blob)==BUNDLES[n],n)
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        names=z.namelist();prefix='RND-'+n+'/'
        need(z.testzip() is None and len(names)==len(set(names)) and all(k.startswith(prefix) and '..' not in Path(k).parts for k in names),n)
        content={k[len(prefix):]:z.read(k) for k in names};manifest=content.pop('SHA256SUMS');need(sha(manifest)==PINS[n],n)
        checks=manifest.decode().splitlines();need(len(checks)==len(content))
        need({s.split('  ',1)[1]:s.split('  ',1)[0]for s in checks}=={k:sha(b)for k,b in content.items()},n)
        content['SHA256SUMS']=manifest;return content

def evidence():
    records=[]
    for n in BUNDLES:
        obj=load(n);lines=list(csv.reader(obj['proof.csv'].decode().splitlines()));units={}
        if n=='014':lines=lines[1:]
        for row in lines:units.setdefault(row[0],[]).append(row)
        for tag,rows in sorted(units.items()):
            if n=='014':
                root='data/log/'+tag+'/';wire='data/wire/'+tag+'.bin'
                need([int(r[1])for r in rows]==list(range(len(rows))))
                calls=2*sum(r[3]!='-1'for r in rows)
            else:
                root='data/'+tag+'/';wire=root+'wire.bin'
                need([int(r[1])for r in rows]==list(range(len(rows))) and all(r[2] in ('M','L')for r in rows))
                calls=2*sum(r[2]=='M' for r in rows)
            raw=obj[wire];need(decode(json.loads(obj[root+'object.json'])['bytecode'])==raw)
            need(json.loads(obj[root+'build.json'])['out'].count('CALL func:')==calls)
            records.append(dict(id=n+'_'+tag,sha=sha(raw),text=sha(obj[root+'main.nr']),rules=len(rows),calls=calls))
    return records

def join(records,archive):
    roster={r['id']:r for r in archive if r['id'][:3] in BUNDLES}
    need(len(records)==len(roster)==len({r['id']for r in records}) and set(roster)=={r['id']for r in records},'roster')
    for r in records:
        src=roster[r['id']];need(sha(src['source'].encode())==src['source_sha']==r['text'] and sha(decode(src['compressed']))==src['acir_sha']==r['sha'],r['id'])
    return dict(sources=len(records),distinct=len({t['sha'] for t in records}),rules=sum(t['rules']for t in records),calls=sum(t['calls']for t in records),rows=records)

def run(rust=False):
    for n in BUNDLES:
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            for k,b in load(n).items():
                f=root/k;f.parent.mkdir(exist_ok=True,parents=True);f.open('xb').write(b)
            args=[sys.executable,'-IB','verify.py']+(['--rust'] if rust else [])
            q=subprocess.run(args,cwd=root,env=dict(PATH=os.environ['PATH'],HOME=td,TMPDIR=td,LC_ALL='C.UTF-8'),timeout=150,capture_output=True)
            need(q.returncode==0,(n,q.stderr.decode()[-600:]));print(n,'OK','rust' if rust else 'offline')

def merged():return join(evidence(),json.loads((D/'archive.json').read_bytes())['rows'])
if __name__=='__main__':
    d=merged();run('--rust'in sys.argv);print({k:v for k,v in d.items()if k!='rows'})
    p=D/'links.json'
    if '--freeze'in sys.argv:p.open('xb').write(encode(d))
    need(encode(d)==p.read_bytes(),'links')
