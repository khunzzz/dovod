"""Index previously archived, owned programs; do not execute them."""
import base64,gzip,json,sys
from collections import Counter
from census import D,sha,need,encode,REV
PINS={'007':'2fd820ebb9024c1615d22b1f0d5e68a2363a2f49b056f1177c99368b84a02172','012':'33061bbb14e35bb809579dbb7dcce0303a19961ba10714e3648ba4ca0a29801c','013':'cc61f584a485093cb27065d3d54cf83e04f7545be67e668cc6239e3cd7166c72','014':'c5e13663c4eb31318151f0635bf4f1352a674207c6986f8da3b567884752a367','015':'6b4f2a201665a72fdd8d33dbed37f988b4a8c2c395af957740e6fd78775c0b3d'}
V='1.0.0-rc.4+'+REV
GAP='a_I_7_mono_16'
def decode(b):
    data=gzip.decompress(base64.b64decode(b,validate=True));need(data.startswith(b'\x03\x92'));return data

def project():
    pins={};rows=[];args={}
    def get(n,k):
        b=(D.parent/('RND-'+n)/k).read_bytes();need(sha(b)==pins[n][k],k);return b
    def load(n,k):return json.loads(get(n,k))
    for n,h in PINS.items():
        v=(D.parent/('RND-'+n)/'SHA256SUMS').read_bytes();need(sha(v)==h,n)
        lines=v.decode().splitlines();pins[n]={l.split('  ',1)[1]:l.split('  ',1)[0]for l in lines};need(len(lines)==len(pins[n]))
    def append(n,k,src,art,refs,group='own',state='recorded'):
        need(art.get('noir_version',art.get('version'))==V,k)
        raw=decode(art['bytecode']);need(src.encode().decode()==src and src.strip())
        rows.append(dict(id=n+'_'+k,origin=group,state=state,source=src,compressed=art['bytecode'],source_sha=sha(src.encode()),acir_sha=sha(raw),refs={a+'/'+p:pins[a][p]for a,p in refs}))
    for p in pins['007']:
        if p.startswith('parameters/series/retained/'):
            z=load('007',p);args[(int(z['a'],0),int(z['b'],0))]=p
    need(set(args)=={(0,0),(1,71)})
    for p in sorted(pins['007']):
        if p.startswith('parameters/series/programs/') and p.endswith('/main.nr'):
            k=p.split('/')[-2];a,b,v=k.split('_');need(v in ('S','C'));path=p[:-7]+'run.json';t=load('007',path);need(t['compile']['rc']==0)
            append('007',k,get('007',p).decode(),t,[('007',r) for r in (p,path,args[int(a),int(b)])],'own_from_arguments')
    for t in load('012','inputs.json'):
        k=t['id'];refs=[('012','inputs.json')];flag='recorded'
        if k==GAP:
            a=load('012','interrupted.json');need(not a['complete'] and a['id']==k and a['source_sha']==t['src_sha'] and 'series/R/'+k+'.json' not in pins['012'])
            b=[json.loads(x)for x in get('013','control/repeat.jsonl').splitlines()];art=a['artifact'];need(b[2]['artifact']==art and b[0]['src']==a['source_sha'] and b[1]['compile']['rc']==0 and len(b[3:])==14)
            refs.extend([('012','interrupted.json'),('013','control/repeat.jsonl')]);flag='partial_then_repeat'
        else:
            p=f'series/R/{k}.json';q=load('012',p);art=q['artifact'];need(q['id']==k and q['mode']=='R' and q['src_sha']==t['src_sha'] and q['compile']['rc']==0);refs.append(('012',p))
        need(sha(decode(art['bytecode']))==t['reference'] and t['src_sha']==sha(t['source'].encode()))
        append('012',k,t['source'],art,refs,state=flag)
    for n,prefix in [('014','data/log/'),('015','data/')]:
        for p in sorted(pins[n]):
            if p.startswith(prefix) and p.endswith('/main.nr'):
                k=p.split('/')[-2];path=p[:-7]+'object.json';a=load(n,path);cp=p[:-7]+'build.json';need(load(n,cp)['rc']==0)
                wire='data/wire/'+k+'.bin' if n=='014' else p[:-7]+'wire.bin';need(get(n,wire)==decode(a['bytecode']))
                append(n,k,get(n,p).decode(),a,[(n,k2) for k2 in (p,cp,path,wire)])
    result=dict(version=V,pins=PINS,rows=rows);read_rows(result);return result

def read_rows(z):
    need(z['pins']==PINS and z['version']==V)
    a=z['rows'];need(len(a)==len({r['id']for r in a})==156)
    need(Counter(r['id'][:3] for r in a)=={'007':4,'012':108,'014':12,'015':32})
    out=[]
    for r in a:
        b=r['source'].encode();raw=decode(r['compressed']);need(sha(b)==r['source_sha'] and sha(raw)==r['acir_sha']);k=r['id']
        need(r['origin']==('own_from_arguments' if k.startswith('007_') else 'own'))
        need(r['state']==('partial_then_repeat' if k=='012_'+GAP else 'recorded'))
        out.append(dict(id=k,origin=r['origin'],source_sha=sha(b),source_bytes=len(b),path='archive.json#'+k,acir_sha=sha(raw),acir_bytes=len(raw),acir_state=r['state']))
    return out
if __name__=='__main__':
    b=encode(project());f=D/'archive.json'
    if sys.argv[1:] == ['freeze']:f.open('xb').write(b)
    need(f.read_bytes()==b);print(sha(b),len(b))
