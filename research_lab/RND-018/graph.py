"""Read fixed evidence only. No execution of the archive contents."""
from pathlib import Path
from itertools import combinations,product
from collections import Counter
import base64,gzip,zipfile,hashlib,io,csv,json
D=Path(__file__).resolve().parent
P=21888242871839275222246405745257275088548364400416034343698204186575808495617
pins={13:'64c590641e4983065e046c823388e45fba31223def5df642ec7a44d02fc00b9f',16:'1365000c792140fe18c7aecca06a8d4f316139af62ac0900f92103947835f9f0',17:'4461653304c35c1c6962a25b935e594d757a26db71bdb5e5a4d32ebd5da2fff8'}
def sha(b):return hashlib.sha256(b).hexdigest()
def need(b,label='invalid evidence'):
    if not b:raise ValueError(label)
def pick(i,*names,body=None):
    prefix=f'RND-{i:03}'
    if body is None:body=(D/(prefix+'.zip')).read_bytes()
    need(sha(body)==pins[i],prefix)
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        need(len(z.namelist())==len(set(z.namelist())) and not z.testzip())
        return [z.read(prefix+'/'+name) for name in names]
def attrs(k):
    a,g,t,h,j=k.split('_');t=int(t);j=int(j)
    need(a=='a' and (g,t) in product(('I','II'),(2,4,5,7,8)) and t in ({2,5,7} if g=='I' else {2,4,8}) and h in ('mono','sym') and j in (1,2,4,8,16))
    return g,t,h,j

def table(row):
    g,t,h,j=attrs(row['id']);I=g=='I';m=2*t-1 if I else t
    a={};roots=set();label='separate' if row['id']=='a_I_7_mono_16' else 'R'
    for pt in row['items']:
        need(set(pt)=={'A','B','C','H','T',label,'ref','x','z'})
        x,z=pt['x'],pt['z'];need(all(type(y)is int and 0<=y<P for y in pt.values()))
        u=x if I else z;need(u not in roots);roots.add(u)
        need(z*z%P==x and (pow(x,t,P)==z if I else pow(x,t,P)*z%P==z))
        y=pow(z,2*j,P) if h=='mono' else (pow(z+1,2*j,P)+pow(z-1,2*j,P))%P
        need(a.setdefault(x,y)==y and y==pt['ref']==pt[label]);need(pow(x,m+1,P)==x)
    need(len(roots)==(m+1 if I else 2*m+1) and len(a)==m+1,'incomplete domain');return a

def load():
    pts,=pick(13,'points.json');idx,z=pick(17,'index.csv','RND-016.zip');pack,=pick(16,'archive.json',body=z)
    def index(rows):
        kept=[r for r in rows if r['id'].startswith('012_a_')];a={r['id'][4:]:r for r in kept};need(len(a)==len(kept)==60);return a
    raw=index(json.loads(pack)['rows']);links=index(csv.DictReader(idx.decode().splitlines()));records=json.loads(pts);need(len(records)==60 and set(raw)==set(links)=={r['id'] for r in records})
    ans=[]
    for r in sorted(records,key=lambda r:r['id']):
        k=r['id'];u=raw[k];v=links[k];b=gzip.decompress(base64.b64decode(u['compressed'],validate=True));need(v['origin']==u['origin']=='own' and r['source']==u['source'] and sha(r['source'].encode())==v['source_sha']==u['source_sha'] and sha(b)==v['acir_sha']==u['acir_sha'] and len(b)==int(v['acir_bytes']),k)
        ans.append((r,b,table(r)))
    return ans

def partition(tables,keys):
    seen={};return [seen.setdefault(tuple(t.get(x)for x in keys),len(seen))for t in tables]
