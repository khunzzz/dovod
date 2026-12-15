import csv,io,json,sys
from batch import D,original,sha,need,store,PIN
from layout import rows

def read_old():return list(csv.DictReader(original()['index.csv'].decode().splitlines()))
def read_new():return list(csv.DictReader((D/'coverage.csv').read_text().splitlines()))
def merge(old,new):
    need(len(old)==len({r['id'] for r in old})==220,'archive size')
    links={r['id']:r for r in new};need(len(links)==len(new)==64,'scope size')
    need(set(links)=={r['id']for r in old if r['acir_state']=='not_measured'},'scope join')
    result=[]
    for row in old:
        k=row['id'];r=dict(row,standard_outcome='prior',artifact_path='RND-016.zip!RND-016/'+row['path'] if row['acir_sha'] else '')
        r['path']='RND-016.zip!RND-016/'+row['path']
        if k in links:
            q=links[k];need(q['source_sha256']==r['source_sha'],k);r['standard_outcome']=q['standard'];i=int(k[:2])
            if i in PIN:
                need(q['scope']=='selected' and (q['standard'],q['control'])==(('feature_required','built') if i==32 else ('built','not_attempted')))
                p=rows(i)/'raw.bin';raw=p.read_bytes();need(sha(raw)==q['raw_sha256'] and sha((rows(i)/'main.nr').read_bytes())==r['source_sha'],k)
                r.update(acir_bytes=str(len(raw)),acir_sha=sha(raw),acir_state='control_enums' if i==32 else 'standard',artifact_path=p.relative_to(D).as_posix())
            else:need(q['standard']==q['control']=='not_attempted' and not q['raw_sha256'])
        result.append(r)
    return result

def render():
    d=merge(read_old(),read_new());stats=json.loads((D/'results.json').read_bytes())['full_index']
    need(len({r['source_sha'] for r in d})==stats['texts'] and sum(bool(r['acir_sha']) for r in d)==stats['with_artifact'])
    need(len({r['acir_sha'] for r in d if r['acir_sha']})==stats['distinct_acir'])
    need(len({r['acir_sha'] for r in d if r['acir_sha'] and r['acir_state']!='control_enums'})==stats['standard_only'])
    buf=io.StringIO();wr=csv.DictWriter(buf,fieldnames=list(d[0]),lineterminator='\n');wr.writeheader();wr.writerows(d);return buf.getvalue().encode()
if __name__=='__main__':
    p=D/'index.csv';v=render()
    if sys.argv[1:]==['freeze']:store(p,v)
    need(p.read_bytes()==v);print(sha(v))
