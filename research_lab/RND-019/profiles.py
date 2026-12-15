"""Lossless only for the stated grouping, never a new execution roster."""
from collections import defaultdict,Counter
from joint import D,need,dump,sha,join
from summary import rows_csv,count,split
import sys

def profile(targets):return tuple(sorted(Counter(('main'if i==0 else 'helper',role,v)for i,j,role,v,why,step in targets).items()))
def key(r):return (r['graph'],r['main'],profile(r['targets']),r['sha'])
def buckets(rows,level):
    need(len({r['id']for r in rows})==len(rows),'duplicate id');d=defaultdict(list)
    for r in rows:d[key(r)[:level]].append(r)
    return [sorted(v,key=lambda r:(r['sha'],r['id']))for k,v in sorted(d.items())]

def reduce_profiles(rows):
    result={}
    for n,name in enumerate(['function','answer','profile','wire'],1):
        b=buckets(rows,n);ids=sorted(v[0]['id']for v in b);sel=[r for r in rows if r['id']in ids];need(len(sel)==len(b) and {key(r)[:n]for r in rows}=={key(r)[:n]for r in sel})
        result[name]=dict(n=len(b),ids=ids,min_targets=sum(min(len(r['targets'])for r in v)for v in b),max_targets=sum(max(len(r['targets'])for r in v)for v in b),selected=count(sel))
    need(result['answer']['ids']==split(rows)[2]);return result

def weighted(rows):return [(v[0]['id'],len({r['sha']for r in v})) for v in buckets(rows,3)]
def verify_weight(rows,groups):
    unique,_,_=split(rows);d={r['id']:r for r in rows};need(len(groups)==len(set(k for k,w in groups)) and all(k in d and type(w)is int and w>0 for k,w in groups));expanded=[d[k]for k,w in groups for _ in range(w)];need(Counter(key(r)[:3] for r in expanded)==Counter(key(r)[:3] for r in unique),'profile weight');need(len(groups)==len({key(r)[:3]for r in unique}));need(count(expanded)==count(unique),'weighted total')

def outputs():
    rows=join();groups=weighted(rows);verify_weight(rows,groups);s=reduce_profiles(rows);weights=dict(groups)
    table=[['id','raw_sha256','function','answer','profile','wire','acir_weight_for_profile']]
    for r in rows:
        k=r['id'];table.append([k,r['sha'],*(int(k in s[z]['ids'])for z in ('function','answer','profile','wire')),weights.get(k,0)])
    return {'profiles.json':dump(s),'basis.csv':rows_csv(table)}
if __name__=='__main__':
    for k,b in outputs().items():
        if sys.argv[1:]==['freeze']:(D/k).open('xb').write(b)
        need((D/k).read_bytes()==b,k);print(k,len(b),sha(b))
