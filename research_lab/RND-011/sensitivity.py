"""Descriptive denominators, no pooling across historical modes."""
import json,sys,hashlib,gzip,base64,csv,re
from fractions import Fraction as F
from collections import Counter
from pathlib import Path
D=Path(__file__).resolve().parent

def need(v):
    if not v:raise ValueError('archive mismatch')
def sha(b):return hashlib.sha256(b).hexdigest()
def inputs():return json.loads((D/'roster.json').read_bytes())
def totals(rows):
    groups=Counter();all_rows=[];per=[];primary=Counter();by_primary=Counter()
    for r in rows:
        t=r['status'];main,=[s for i,j,w,s,m in t if i==0 and w=='output'];primary[main]+=1;groups[r['group']]+=1;by_primary[r['group'],main]+=1
        all_rows.extend(t);per.append(F(sum(x[3]=='verified' for x in t),len(t)))
    v=sum(x[3]=='verified' for x in all_rows);n=len(rows)
    return dict(count=n,total=len(all_rows),verified=v,unknown=len(all_rows)-v,main=dict(primary),groups=dict(groups),main_rate=str(F(primary['verified'],n)),micro=str(F(v,len(all_rows))),macro=str(sum(per,F(0))/n),equal_group_primary=str(sum(F(by_primary[g,'verified'],groups[g]) for g in groups)/len(groups)))

def analyze(rows=None):
    data=inputs() if rows is None else rows;counts=Counter();by={};keys=set();texts=set();records={r['id']:r for r in csv.DictReader((D/'paired.csv').read_text().splitlines())}
    need(len(data)==len(records)==108)
    for r in data:
        k=r['id'];need(k not in keys and k in records);keys.add(k);texts.add(r['source_sha']);o=json.loads((D/'diagnostics'/(k+'.json')).read_bytes());need(o['source_sha']==sha(r['source'].encode())==r['source_sha'] and o['rc']==0 and o['err']=='')
        h=sha(gzip.decompress(base64.b64decode(o['bytecode'],validate=True)));need(h==r['acir']==records[k]['acir'])
        c=Counter(l.split()[0] for l in o['out'].splitlines() if l.strip());need(c['Compiled']==1 and c['func']==c['private']==c['public']==c['return']);need(set(c)<={'Compiled','func','private','public','return','CALL','ASSERT'});counts.update(c)
        seen=set();vs=Counter()
        for i,j,role,st,method in r['status']:
            need((i,j) not in seen and (st,method) in [('verified','linear_propagation'),('unknown','not_decided')]);seen.add((i,j));vs[('main' if i==0 else 'helper')+'_'+role+'_'+st]+=1
        printed=set();returns=set()
        for fn,fragment in enumerate(o['out'].strip().split('\n\n')):
            need(f'func {fn}' in fragment.splitlines());numbers=lambda s:set(map(int,re.findall(r'w(\d+)',s)))
            fixed={w for line in fragment.splitlines() if line.startswith(('private parameters:','public parameters:')) for w in numbers(line)}
            returns.update((fn,w) for line in fragment.splitlines() if line.startswith('return values:') for w in numbers(line))
            printed.update((fn,w) for w in numbers(fragment)-fixed)
        need(seen==printed and returns=={(i,j) for i,j,role,st,method in r['status'] if role=='output'})
        need(all(int(records[k][name])==vs[name] for name in records[k] if name.endswith(('_unknown','_verified'))));need(int(records[k]['representative'])==int(h not in by))
        need(by.setdefault(h,r)['status']==r['status'])
    need(len(texts)==108);historic=json.loads((D/'inventory.json').read_bytes());prior={}
    for name in ('may','now'):
        prior[name]={r['key']:r for r in historic[name]['rows'] if r['mode']=='public'}
    old,new=prior.values();need(old.keys()==new.keys() and len(new)==81)
    stable=dict(raw_intersection=len({v['raw'] for v in old.values()}&{v['raw'] for v in new.values()}),historic_overlap=len(set(by)&{v['raw'] for v in new.values()}),same_source=sum(old[k]['source']==new[k]['source'] for k in old),changed_project_families=len({r['family'] for k,r in new.items() if r['project']!=old[k]['project']}))
    return dict(stable=stable,lines=dict(counts),source=totals(data),distinct=totals(list(by.values())))
if __name__=='__main__':
    a=analyze();f=D/'sensitivity.json';b=(json.dumps(a,sort_keys=True,indent=2)+'\n').encode()
    if sys.argv[1:]==['--freeze']:f.open('xb').write(b)
    need(f.read_bytes()==b);print(a)
