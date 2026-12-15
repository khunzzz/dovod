"""Read-only inventory for three pinned Git trees. No builds, source execution or network."""
import csv,hashlib,base64,gzip,os,subprocess as sp,sys,json,re
from pathlib import Path
from collections import Counter
D=Path(__file__).resolve().parent
REV={'may':'e93563d226d829598901dc7293e0efb4cec1b859','dec':'3e4831443238a966a73ee186cbe1c3ffd6cee642','now':'89f04d72cfa797fa25bc0e5a8565bbac09edf0a4'}
TYPES=[('short','','vulnerable'),('pair','realistic_','realistic'),('reg','compiler_regression_','compiler_regression')]

def need(b):
    if not b:raise ValueError('historical record contract')
def sha(b):return hashlib.sha256(b).hexdigest()
def git(*args):return sp.check_output(['git','--no-optional-locks',*args],cwd=D.parents[1],env=dict(os.environ,GIT_NO_LAZY_FETCH='1',GIT_NO_REPLACE_OBJECTS='1',GIT_ALLOW_PROTOCOL=''))
def join(left,right):
    def lookup(rs):
        out={(r['case'],r.get('variant','')):r for r in rs};need(len(out)==len(rs) and len(rs)>0);return out
    a,b=lookup(left),lookup(right);need(a.keys()==b.keys())
    for k in a:need(all(a[k][col]==b[k][col] for col in a[k].keys()&b[k].keys()))
    return [(k,a[k],b[k]) for k in sorted(a)]

def collect():
    codes={};result={}
    def token(kind,value):
        if not value:return ''
        choices=codes.setdefault(kind,{});return choices.setdefault(value,kind+str(len(choices)+1).zfill(3))
    for era,rev in REV.items():
        pre='experiments/datasets/corpus/' if era=='now' else 'corpus/'
        files={line.split('\t')[1]:line.split('\t')[0].split()[-1] for line in git('ls-tree','-r',rev,'--',pre).decode().splitlines()}
        def read(k):
            need(k in files);b=git('cat-file','blob',files[k]);need(hashlib.sha1(b'blob %d\0'%len(b)+b).hexdigest()==files[k]);return b
        digests={};used=set();rows=[]
        for group,tag,base in TYPES:
            def table(kind):
                n=tag+kind+'.tsv';b=read(pre+n);digests[n]=sha(b);return list(csv.DictReader(b.decode().splitlines(),delimiter='\t'))
            for (name,v),m,s in join(table('manifest'),table('provenance')):
                fname=m['artifact']+'.json';need(fname not in used and fname.startswith(pre));used.add(fname)
                b=read(fname);obj=json.loads(b);need(set(obj)=={'bytecode','noir_version'})
                raw=gzip.decompress(base64.b64decode(obj['bytecode'],validate=True));need(bool(raw))
                package=pre+base+'/'+name+'/'+(v+'/' if v else '')
                src=read(package+'src/main.nr');manifest=read(package+'Nargo.toml');need(src and manifest)
                mode=m.get('fixed',m.get('scan_fixed'));scope=m.get('targets',m.get('scan_targets'));source=s['source_url'];project=s.get('project','')
                rows.append(dict(key=token('K',(group,name,v)),family=token('F',(group,name)),group=group,mode=mode,scope=scope,project=token('P',project),reference=token('R',source),web=bool(re.fullmatch(r'https?://[^ ]+',source)),tier=m.get('tier',''),expected=token('E',m.get('expected',m.get('expected_scan'))),source=sha(src),toml=sha(manifest),file=sha(b),raw=sha(raw),version=obj['noir_version']))
        need(used=={p for p in files if p.endswith('.json')})
        shared={p[len(pre):]:sha(read(p)) for p in files if p.startswith(pre+'realistic_common/')};need(len(shared)==2)
        result[era]=dict(revision=rev,tsv=digests,shared=shared,rows=rows)
    return result

def derive(d):
    need(d.keys()==REV.keys());out={};index={}
    for era,v in d.items():
        need(v['revision']==REV[era] and len(v['tsv'])==6 and len(v['shared'])==2)
        rows=v['rows'];ix={r['key']:r for r in rows};index[era]=ix;need(len(rows)==len(ix)==(86 if era=='may' else 81))
        for r in rows:
            need(all(re.fullmatch('[a-f0-9]{64}',r[k]) for k in ['raw','file','toml','source']))
            need(r['scope']=='returns' and r['mode'] in ['public','none'] and r['version'] and r['reference'])
        scan=[r for r in rows if r['mode']=='public'];need(len(scan)==81)
        models=[r for r in rows if r['group'] in ('short','pair')];need(len(models)==80 and all(r['project'] for r in models))
        pair=[r for r in models if r['group']=='pair'];need(len(pair)==40 and set(Counter(r['family'] for r in pair).values())=={2})
        need(len(set((r['family'],r['project'],r['reference']) for r in pair))==20)
        out[era]=dict(n=len(rows),eligible=len(scan),distinct_raw=len({r['raw'] for r in rows}),eligible_distinct_raw=len({r['raw'] for r in scan}),versions=dict(Counter(r['version'] for r in rows)),models=len(models),labels=len({r['project'] for r in models}),refs=len({r['reference'] for r in models}),urls=len({r['reference'] for r in models if r['web']}),non_url_rows=sum(not r['web'] for r in models),tiers=dict(Counter(r['tier'] for r in pair)))
    for i,j in [('may','dec'),('dec','now'),('may','now')]:
        a,b=index[i],index[j];both=a.keys()&b.keys();need(len(both)==81 and all(a[k]['mode']==b[k]['mode']=='public' for k in both));need(all(a[k]['mode']=='none' for k in a.keys()-both))
        out[i+'_'+j]=dict(common=len(both),only_left=len(a)-len(both),only_right=len(b)-len(both),shared_equal=d[i]['shared']==d[j]['shared'],**{field+'_same':sum(a[k][field]==b[k][field] for k in both) for field in ['source','toml','file','raw','expected','project','reference','tier','scope','version']})
    return out

def frozen():return json.loads((D/'inventory.json').read_bytes())
if __name__=='__main__':
    action=sys.argv[1];need(action in ['freeze','git','check'])
    if action=='freeze':(D/'inventory.json').open('x').write(json.dumps(collect(),indent=1,sort_keys=True)+'\n')
    if action=='git':need(frozen()==collect())
    x=derive(frozen());b=(json.dumps(x,indent=2,sort_keys=True)+'\n').encode();p=D/'history.json'
    if action=='freeze':p.open('xb').write(b)
    need(p.read_bytes()==b);print(x['may'],x['may_now'],x['dec_now'])
