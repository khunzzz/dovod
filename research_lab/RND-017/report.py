"""Keep ordinary builds and the explicit language control in separate strata."""
import collections,csv,base64,gzip,json,io,re,sys
import batch as b,control as c,layout as l
from batch import D,need,sha,P

def receipt():return list(csv.reader((D/'proof.csv').read_text().splitlines()))
def verify_receipt(rows):
    target=[]
    for i in b.PIN:
        for j,v in enumerate(l.expected(i)):
            cat='constant' if v is not None else ('quotient' if j==0 else 'bool_copy')
            target.append([str(i),str(j),str(j+l.START[i]),cat,'-' if v is None else str(v)])
    need(rows==target,'proof mapping')

def summary():
    need(c.data_hash(D/'data')==c.PRIMARY and c.data_hash(D/'extra')==l.EXTRA)
    need((D/'extra/protocol.json').read_bytes()==b.dump(c.plan()))
    base=b.original();history=json.loads(base['archive.json'])['rows'];raw={gzip.decompress(base64.b64decode(x['compressed'],validate=True))for x in history}
    inputs={x['source'].encode()for x in history};need(len(raw)==148 and len(inputs)==len(history)==156)
    cases=[];table=b.inventory();errors=[]
    for i in b.PIN:
        path=D/'data'/str(i);cp=json.loads((path/'compile.json').read_bytes());src=base[f'official/raw/{i}_sample.txt']
        need(src==(path/'main.nr').read_bytes()==(l.rows(i)/'main.nr').read_bytes() and sha(src)==b.PIN[i])
        need(cp['tool']=='nargo' and cp['args']==b.CMD and cp['rc']==(1 if i==32 else 0))
        if cp['rc']:
            msgs=re.findall(r'^error: (.+)$',cp['err'],re.M);need(msgs==["This requires the unstable feature 'enums' which is not enabled"]*3)
            need({p.name for p in path.iterdir()}=={'main.nr','compile.json'})
            errors.append(dict(id=i,errors=len(msgs),warnings=len(re.findall('^warning:',cp['err'],re.M)),reason='enums',not_run=len(b.points(i))))
        r=l.read(i);cases.append(r);wire=(l.rows(i)/'raw.bin').read_bytes();need(wire not in raw and src not in inputs);raw.add(wire);inputs.add(src)
    def data(mode):
        records=[z for z in cases if z['mode']==mode];return dict(built=len(records),runs=sum(z['runs']for z in records),slots=sum(z['slots']for z in records),positions=sum(z['positions']for z in records),constant_slots=sum(sum(n is not None for n in z['constants'])for z in records),with_constant_warning=sum(z['constant_warning']for z in records))
    f=data('standard');g=data('enums');need(0<(1<<128)-1<P)
    return dict(standard=f,control=g,failed_standard=errors,selected=len(cases),not_attempted=len(table)-len(cases),selection=collections.Counter(x['scope']for x in table),all_modes={k:f[k]+g[k]for k in f},cases=cases,full_index=dict(texts=len(set(base[t['path']] for t in csv.DictReader(base['index.csv'].decode().splitlines()) if t['origin'].startswith('sample')) | {r['source'].encode()for r in history}),with_artifact=len(inputs),distinct_acir=len(raw),standard_only=len(raw)-g['built']),image_13=dict(domain_bn_slice=2*(2**128-1),distinct_pairs=2**128,denominators=2**128-1))

def make():
    d=summary();verify_receipt(receipt());source={v['id']:v for v in d['cases']}
    dst=io.StringIO();w=csv.writer(dst,lineterminator='\n');w.writerow(['id','source_sha256','scope','standard','control','raw_sha256','runs','slots','constants'])
    for r in b.inventory():
        k=int(r['id'][:2]);z=source.get(k);s=[r['id'],r['sha'],r['scope']]
        if not z:w.writerow(s+['not_attempted','not_attempted','','','','']);continue
        w.writerow(s+['feature_required' if k==32 else 'built','built' if k==32 else 'not_attempted',z['sha'],z['runs'],z['slots'],sum(t is not None for t in z['constants'])])
    return {'results.json':b.dump(d),'coverage.csv':dst.getvalue().encode()}
if __name__=='__main__':
    for name,v in make().items():
        if sys.argv[1:]==['freeze']:b.store(D/name,v)
        need((D/name).read_bytes()==v,name);print(name,sha(v))
