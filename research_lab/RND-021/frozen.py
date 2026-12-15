"""Project a sealed catalog down to the allow-list. No proof inputs in the new catalog."""
import io,zipfile,json,hashlib,base64,gzip,sys
from pathlib import Path
D=Path(__file__).resolve().parent
PIN='09fc8d4ccdf0b06a64c5d22f13026b1397eeb63b8de19cc18a70e5475e3317bb'
V='1.0.0-rc.4+9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
def need(b,msg='invalid data'):
    if not b:raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def dump(x):return (json.dumps(x,sort_keys=True,separators=(',',':'))+'\n').encode()
def archive():
    b=(D/'RND-020.zip').read_bytes();need(sha(b)==PIN,'020')
    with zipfile.ZipFile(io.BytesIO(b))as z:
        need(len(set(z.namelist()))==len(z.namelist())==94 and not z.testzip());return {k[8:]:z.read(k)for k in z.namelist()if k.startswith('RND-020/')}
def project():
    old=archive()['catalog.json'];need(sha(old)=='f901bc40eac1bde5966ea9fbf984105030fb737135ad055b0662fffed409847b');rows=[{k:r[k]for k in ('bytecode','sha','id')}for r in json.loads(old)]
    need(len({r['id']for r in rows})==len(rows)==len({r['sha']for r in rows})==24)
    for r in rows:need(r['sha']==sha(gzip.decompress(base64.b64decode(r['bytecode'],validate=True))))
    return rows

def validate(rows):need(dump(rows)==dump(project()),'allow-list')
if __name__=='__main__':
    p=D/'catalog.json';data=dump(project());validate(json.loads(data))
    if sys.argv[1:]==['freeze']:p.open('xb').write(data)
    need(p.read_bytes()==data);print('catalog',len(data),sha(data))
