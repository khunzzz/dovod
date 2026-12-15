import json,sys,csv,io
from collections import Counter
from pair import D,ZIP,VER,CLI,ARGS,unpack,sha,dump,fixed,need

def read():
    records=fixed();files={p.stem:p for p in (D/'runs').glob('*.json')};need(files.keys()==records.keys(),'reports');reports={}
    for k,p in files.items():
        r=records[k];q=json.loads(p.read_bytes());want=sha(dump(dict(noir_version=VER,bytecode=r['bytecode'])))
        need({**q,'out':''}==dict(id=k,sha=r['sha'],input_sha=want,binary=CLI,args=ARGS,rc=0,err='',out=''),k);reports[k]=json.loads(q['out'])
    return reports

def score(reports):
    expected=fixed();need(reports.keys()==expected.keys(),'id');table=[];seen={};samples=[]
    for k,r in expected.items():
        doc=reports[k];need((doc['schema_version'],doc['noir_version'],doc['fixed_mode'],doc['target_mode'])==(3,VER,'all-params','all'),k);p,=doc['programs'];c,=p['circuits'];out=r['outputs'];mid=r['internal'];need(c['index']==0 and c['return_values']==out and sorted(c['fixed_witnesses'])==list(range(min(out))),k)
        targets=c['targets'];status=Counter(q['status']for q in targets);need(doc['summary']==dict(targets=len(targets),**{s:status[s]for s in ('verified','unsafe','unknown','unsupported','error')})and sum(doc['summary'].values())==2*len(targets),'summary')
        by={t['witness_index']:t for t in targets};need(len(by)==len(targets)and set(by)==set(out+mid),k);common=dict(id=k,sha=r['sha'],mode=r['mode']);start=len(table)
        for w in out+mid:
            q=by[w];role='output'if w in out else 'intermediate';idx=out.index(w)if w in out else None
            need(q['category']==role and q['witness']=='w'+str(w),k)
            if w in out:need(dict(kind='return_value',return_index=idx)in q['origins'],k)
            else:need(dict(kind='intermediate')in q['origins'],k)
            table.append(dict(**common,witness=w,role=role,position=idx,constant=int(r['constants'][idx]is not None)if idx is not None else '',status=q['status'],reason=q['decided_by']))
        data=table[start:];same=[(t['witness'],t['role'],t['constant'],t['status'],t['reason']) for t in data];need(seen.setdefault(r['sha'],same)==same,'duplicate disagreement')
        samples.append(dict(**common,warned=int(r['warning']),slots=len(out),constant=sum(x is not None for x in r['constants']),internal=len(mid),outputs_verified=sum(t['status']=='verified' for t in data if t['role']=='output'),internal_verified=sum(t['status']=='verified' for t in data if t['role']=='intermediate')))
    def stats(lst):
        return dict(texts=len(lst),warned=sum(t['warned']for t in lst),all_constant=sum(t['constant']==t['slots']for t in lst),some_constant=sum(t['constant']>0 for t in lst),**{k:sum(t[k]for t in lst)for k in ('slots','constant','internal','outputs_verified','internal_verified')})
    unique={}
    for q in samples:unique.setdefault(q['sha'],q)
    counts=dict(source=stats(samples),distinct=stats(list(unique.values())),**{m:stats([q for q in samples if q['mode']==m])for m in ('standard','enums')},status=dict(Counter(t['status']for t in table)),reason=dict(Counter(t['reason']for t in table)))
    z=unpack((D/'RND-022.zip').read_bytes(),ZIP,159,'RND-022/');a=list(csv.DictReader(z['pairs.csv'].decode().splitlines()));warned={q['id']for q in a if q['chosen']and q[q['chosen']+'_constant']=='1'};need(warned&expected.keys()=={t['id']for t in samples if t['warned']})
    extra=len(warned-expected.keys());known=sum(t['warned']and t['slots']==t['constant']for t in samples);counts['bounds']=dict(warned=len(warned),unlabelled=extra,at_least=known,at_most=known+extra)
    def render(rows):
        buf=io.StringIO();w=csv.DictWriter(buf,fieldnames=list(rows[0]),lineterminator='\n');w.writeheader();w.writerows(rows);return buf.getvalue().encode()
    return {'answers.csv':render(table),'programs.csv':render(samples),'summary.json':dump(counts)}
if __name__=='__main__':
    for k,v in score(read()).items():
        if sys.argv[1:]==['freeze']:(D/k).open('xb').write(v)
        need(v==(D/k).read_bytes(),k);print(k,sha(v))
    print(json.loads(v))
