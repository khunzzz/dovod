"""Only the 24 frozen fold certificates from the owned RND-009 archive."""
from pathlib import Path
import base64,gzip,hashlib,json,zipfile,io,sys
D=Path(__file__).resolve().parent
PIN='8f7844a92916404da8e64a6130568623c8720a508541bde50a3d3af17aff57dc'
V='1.0.0-rc.4+9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
KEYS=sorted(f'{g}_{c}_fold'for c in (1,2,3,5,7,11)for g in ('one','parallel','nested','twice'))
def need(v,label='bad record'):
    if not v:raise ValueError(label)
def sha(b):return hashlib.sha256(b).hexdigest()
def dump(o):return (json.dumps(o,sort_keys=True,separators=(',',':'))+'\n').encode()
def raw(t):return gzip.decompress(base64.b64decode(t,validate=True))
def archive():
    b=(D/'RND-009.zip').read_bytes();need(sha(b)==PIN)
    with zipfile.ZipFile(io.BytesIO(b))as z:
        need(len(z.namelist())==len(set(z.namelist()))==79 and not z.testzip());return {k[8:]:z.read(k)for k in z.namelist() if k.startswith('RND-009/')}
def items():
    data=archive();p=json.loads(data['proofs.json'])['programs'];out=[]
    need(sorted(k for k in p if k.endswith('_fold'))==KEYS)
    for k in KEYS:
        q=json.loads(data['series/'+k+'.json']);b=q['bytecode'];f=p[k];need(q['version']==V and q['id']==k and f['sha']==sha(raw(b)))
        out.append(dict(id=k,sha=f['sha'],bytecode=b,coefficients=f['coefficients'],trace=f['trace']))
    return out

def check(a):need(dump(a)==dump(items()),'archive mismatch')
if __name__=='__main__':
    a=items();check(a);s=dump(a);path=D/'catalog.json'
    if sys.argv[1:]==['freeze']:path.open('xb').write(s)
    need(path.read_bytes()==s);print(len(a),sum(len(r['trace'])for r in a),len(s),sha(s))
