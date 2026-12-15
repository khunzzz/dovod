"""Read-only equality of opaque serialized fields on three frozen Git snapshots."""
from pathlib import Path
import os,sys,json,hashlib,subprocess as sp,base64,gzip,csv,io
from collections import Counter
D=Path(__file__).resolve().parent
PIN='2ee6f0cd3045624182bc6cb6189bcb73fe4f2627221acd9086eac9a73981e67d'
NAMES=('name','ops','private','public','returns','messages','tail')

def need(x):
    if not x:raise ValueError('unexpected archive shape')
def sha(b):return hashlib.sha256(b).hexdigest()
def fields(b,era):
    need(era in ['may','dec','now'] and 10<len(b)<1000000);stream=io.BytesIO(b)
    def take(n):
        data=stream.read(n);need(len(data)==n);return data
    def num(n):return int.from_bytes(take(n),'big')
    def skip(depth):
        need(depth<48);v=num(1)
        if v<128 or v>=224 or v in [192,194,195]:return
        if 160<=v<=191:take(v-160);return
        if v in [196,197,198,217,218,219]:take(num({196:1,197:2,198:4,217:1,218:2,219:4}[v]));return
        if v in range(204,212):take(1<<((v-204)%4));return
        if v in (202,203):take(4 if v==202 else 8);return
        if 144<=v<=159:n=v-144
        elif 128<=v<=143:n=(v-128)*2
        elif v in [220,221,222,223]:n=num(2 if v%2==0 else 4)*(2 if v>=222 else 1)
        else:raise ValueError('unsupported archive token '+str(v))
        need(n<=len(b)-stream.tell())
        for _ in range(n):skip(depth+1)
    def span():
        start=stream.tell();skip(0);return b[start:stream.tell()]
    head=take(4);need(head==(bytes.fromhex('03929197') if era=='may' else bytes.fromhex('03929196')));name=span();need(name==b'\xa4main');idx=take(1) if era=='may' else b'';need(not idx or idx==b'\0');parts=(name,)+tuple(span() for _ in range(6));need(stream.read()==b'' and head+name+idx+b''.join(parts[1:])==b);return parts

def git(*args):return sp.check_output(['git','--no-optional-locks',*args],cwd=D.parents[1],env=dict(os.environ,GIT_NO_LAZY_FETCH='1',GIT_NO_REPLACE_OBJECTS='1',GIT_ALLOW_PROTOCOL=''))
def archive():
    b=(D.parent/'RND-011/inventory.json').read_bytes();need(sha(b)==PIN);source=json.loads(b);sets={};blobs={}
    for era in ('may','dec','now'):
        v=source[era];rows=[r for r in v['rows'] if r['mode']=='public'];sets[era]={r['key']:r for r in rows};need(len(sets[era])==len(rows)==81);rev=v['revision'];folder='experiments/datasets/corpus' if era=='now' else 'corpus';wanted={r['file'] for r in rows};blobs[era]={}
        for l in git('ls-tree','-r',rev,'--',folder).decode().splitlines():
            if not l.endswith('.json'):continue
            data=git('cat-file','blob',l.split()[2]);f=sha(data)
            if f not in wanted:continue
            a=json.loads(data);raw=gzip.decompress(base64.b64decode(a['bytecode'],validate=True));blobs[era][f]=(raw,a['noir_version'])
        need(set(blobs[era])==wanted)
    need(sets['may'].keys()==sets['dec'].keys()==sets['now'].keys());out=[]
    for k in sorted(sets['may']):
        base=sets['may'][k];r=dict(id=k,group=base['group'],tier=base['tier']);data={};par={}
        for era in sets:
            item=sets[era][k];need(all(base[x]==item[x] for x in ('source','toml','scope','mode','expected','tier','family','group')));raw,version=blobs[era][item['file']];need(sha(raw)==item['raw'] and version==item['version']);data[era]=raw;par[era]=fields(raw,era)
            r[era]=dict(sha=sha(raw),size=len(raw),parts={name:[sha(a),len(a)] for name,a in zip(NAMES,par[era],strict=True)})
        need(data['dec']==data['now']);r['direct']=data['may'][4:9]==data['now'][4:9] and data['may'][10:]==data['now'][9:];need(r['direct']==(par['may']==par['now']));out.append(r)
    return out

def derive(rows):
    need(len(rows)==len({r['id'] for r in rows})==81 and Counter(r['group'] for r in rows)=={'short':40,'pair':40,'reg':1});by_pair={};by_left={};by_right={};grid=[]
    for r in rows:
        a=r['may'];b=r['now'];need(b==r['dec']);need(a['sha']!=b['sha']);
        for side,header in ((a,5),(b,4)):
            need(set(side['parts'])==set(NAMES) and sum(v[1] for v in side['parts'].values())+header==side['size'])
        diff=[name for name in NAMES if a['parts'][name]!=b['parts'][name]];need(r['direct']==(not diff));q=dict(id=r['id'],group=r['group'],tier=r['tier'],same=int(not diff),changed=';'.join(diff),size_may=a['size'],size_now=b['size'],delta=a['size']-b['size']);grid.append(q);key=(a['sha'],b['sha']);by_pair.setdefault(key,q);need(by_left.setdefault(key[0],key[1])==key[1] and by_right.setdefault(key[1],key[0])==key[0])
    def stats(rs):
        return dict(n=len(rs),same=sum(q['same'] for q in rs),patterns=dict(Counter(q['changed'] or 'equal' for q in rs)),diff_lengths=dict(Counter(q['delta'] for q in rs)))
    ans=dict(all=stats(grid),unique_pairs=stats(list(by_pair.values())),left=len(by_left),right=len(by_right),by_group={k:stats([r for r in grid if k in [r['group'],r['tier']]]) for k in ['short','pair','reg','medium','large','stress']});buf=io.StringIO();w=csv.DictWriter(buf,fieldnames=list(grid[0]),lineterminator='\n');w.writeheader();w.writerows(grid);return ans,buf.getvalue().encode()
if __name__=='__main__':
    cmd=sys.argv[1];need(cmd in ['freeze','source','check']);p=D/'fields.json'
    if cmd=='freeze':p.open('x').write(json.dumps(archive(),sort_keys=True,indent=1)+'\n')
    rows=json.loads(p.read_bytes());
    if cmd=='source':need(rows==archive())
    d,table=derive(rows);print(d)
    for f,b in [('comparison.csv',table),('summary.json',(json.dumps(d,indent=2,sort_keys=True)+'\n').encode())]:
        path=D/f
        if cmd=='freeze':path.open('xb').write(b)
        need(path.read_bytes()==b)
