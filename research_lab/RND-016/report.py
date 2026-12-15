"""Independent of compiler execution: make the manifest and reconcile the two strata."""
import collections,csv,io,json,statistics,sys
from census import D,PRINT,check,partition,encode,need,sha
from owned import read_rows
ROOT=D/'official'
PINS={'archive.json':'c3c3a1af6b537ab7c989241bb729e24bb211d1295cdca96fa343413e556148ad','official/build.json':'d23b684e0cf5a47f07aeba04d106ca8a66b63f58129569ba753a2d108f22693a','official/attempts.jsonl':'f17a87641fba0530be6e700e454d96acd96ab4ecf35eaa8ffe21a32f2e4283ba'}

def combine(official,owned):
    seen={};groups=collections.defaultdict(list);hashes={};labels=set()
    for r in official:
        need(r['origin'] in PRINT and r['acir_sha'] is None and r['acir_bytes'] is None and r['acir_state']=='not_measured','AST is not ACIR')
    for r in owned:
        need(r['origin'] in ('own','own_from_arguments') and r['acir_sha'] and r['acir_bytes']>0,'missing object')
        h=r['acir_sha'];need(seen.setdefault(r['source_sha'],h)==h,'source -> object conflict');groups[h].append(r['id']);need(hashes.setdefault(h,r['acir_bytes'])==r['acir_bytes'],'sizes')
    rows=official+owned
    for r in rows:need(r['id'] not in labels,'id');labels.add(r['id'])
    alltext=partition((v['origin'],v['source_sha'])for v in rows)
    sizes={}
    for g in sorted({v['origin']for v in rows}):
        b=[r['source_bytes'] for r in rows if r['origin']==g];sizes[g]=dict(bytes=sum(b),minimum=min(b),median=statistics.median(b),maximum=max(b))
    groups_by_series=partition((v['id'][:3],v['acir_sha'])for v in owned)
    ties={h:sorted(v) for h,v in groups.items()if len(v)>1}
    return dict(texts=alltext,acir_by_series=groups_by_series,source_sizes=sizes,acir_by_origin=partition((v['origin'],v['acir_sha'])for v in owned),acir_group_sizes=collections.Counter(map(len,groups.values())),acir_unique_bytes=sum(hashes.values()),acir_all_bytes=sum(v['acir_bytes']for v in owned),all_text_bytes=sum(v['source_bytes']for v in rows),source_to_acir=len(seen),unmeasured=len(official),duplicates=ties)

def report():
    for p,h in PINS.items():need(sha((D/p).read_bytes())==h,p)
    texts,counts=check(ROOT);own=read_rows(json.loads((D/'archive.json').read_bytes()));stats=combine(texts,own);stats['prints']=counts
    out=io.StringIO();w=csv.DictWriter(out,fieldnames=['id','origin','source_sha','source_bytes','path','acir_sha','acir_bytes','acir_state'],lineterminator='\n');w.writeheader();w.writerows(texts+own)
    return {'summary.json':encode(stats),'index.csv':out.getvalue().encode()}
if __name__=='__main__':
    for path,b in report().items():
        p=D/path
        if sys.argv[1:]==['freeze']:p.open('xb').write(b)
        need(p.read_bytes()==b,path);print(path,len(b),sha(b))
