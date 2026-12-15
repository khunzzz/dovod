"""Recount only the locked RND-004 positive archive. Not a general ACIR interpreter."""
import base64,gzip,hashlib,json,re,sys,csv,io
from pathlib import Path
from collections import Counter
D=Path(__file__).resolve().parent
IDS={f'{g}_{i}_{v}_{n}':(g,i) in [('I',7),('II',8)] for g,values in [('I',[2,5,7]),('II',[2,4,8])] for i in values for v in ['mono','sym'] for n in [1,2,4,8,16]}
def require(v):
    if not v:raise ValueError('comparison failed')
def load():return json.loads((D/'evidence.json').read_bytes())
def history(d):
    h=d['history'];revs=d['before'];require([x['rev'] for x in h[:len(revs)]]==revs and len(set(revs))==len(revs)==10)
    selectors={x['blobs']['src/targets.rs'] for x in h[:len(revs)]};require(selectors=={'78b0594417fe6e58aed3eff029f2b1c815219a9c'})
    features={'assert','and','xor','range','memory','initialization','abstraction','abi','old_hints','returns'}|{'test_'+k for k in ('linear_assert_zero','nonlinear_assert_zero','bitwise_and','bitwise_xor','range','memory_read','memory_write')}
    candidates=[x['rev'] for x in h[:len(revs)] if features<=x['lines'].keys()]
    require(h[-1]['rev']==d['base'] and (features-{'old_hints'}|{'return_data','internal','call','call_outputs','quadratic'})<=h[-1]['lines'].keys())
    return dict(selectors=sorted(selectors),compatible=candidates,features=sorted(features),new_selector=h[-1]['blobs']['src/targets.rs'])
def line(s):
    m=re.fullmatch(r'ASSERT w(\d+) = (.+)',s)
    if not m:raise ValueError('unrecognised row')
    require(re.fullmatch(r'-?(?:w?\d+)(?:\*w?\d+)*(?: [+-] w?\d+(?:\*w?\d+)*)*',m[2]))
    return int(m[1]),{int(i) for i in re.findall(r'w(\d+)',m[2])}
def project(r):
    k=r['id'];inp={0,1} if k.startswith('II_') else {0};y=len(inp);ls=r['text'].strip().splitlines()
    require(ls[:5]==['Compiled ACIR for main:','func 0','private parameters: '+('[w1]' if y==2 else '[]'),'public parameters: [w0]',f'return values: [w{y}]'])
    raw=gzip.decompress(base64.b64decode(r['encoded'],validate=True));require(hashlib.sha256(raw).hexdigest()==r['raw_sha'] and raw.count(b'AssertZero')==r['ops']==len(ls)-5)
    require(r['holdout']==IDS[k] and r['variant'] in ('A','B','C'))
    inventory={int(n) for n in re.findall(r'w(\d+)',r['text'])};seen=set(inp);fixed=[];introduced=[]
    for s in ls[5:]:
        i,deps=line(s);require(deps<=seen)
        if i in inp:fixed.append(i)
        else:require(i not in seen);introduced.append(i);seen.add(i)
    require(sorted(fixed)==sorted(inp) and seen==inventory and y in introduced and inventory-inp==set(introduced))
    require(len(introduced)==r['ops']-len(inp));return inp,y,sorted(introduced)
def audit(d):
    require(len(d['reports'])==len(IDS));cli={a['id']:a for a in d['reports']};require(set(cli)==set(IDS))
    by={};hashes={};grid=[]
    for r in d['records']:
        k=r['id'];v=r['variant'];require(k in IDS and (k,v) not in by);inp,y,coords=project(r)
        if v=='A':
            a=cli[k];require(a['fixed']==sorted(inp) and a['out']==[y]);require(sorted(a['targets'])==[[j,'output' if j==y else 'intermediate','verified'] for j in coords])
        h=r['raw_sha'];rec=dict(id=k,variant=v,holdout=int(IDS[k]),raw_sha=h,ops=r['ops'],fixed=len(inp),old=1,new=len(coords),added=len(coords)-1,cli_checked=int(v=='A'))
        signature=(r['text'],tuple(coords),y);require(hashes.setdefault(h,signature)==signature);by[k,v]=rec;grid.append(rec)
    require(set(by)=={(k,v) for k in IDS for v in 'ABC'})
    def summary(rows):return dict(n=len(rows),**{f:sum(x[f] for x in rows) for f in ['old','new','added','ops','fixed','cli_checked']})
    def group(keys,unique=False):
        out={}
        for v in 'ABC':
            rows=[by[k,v] for k in sorted(keys)]
            if unique:rows=list({x['raw_sha']:x for x in rows}.values())
            out[v]=summary(rows)
        return out
    def paired(keys,unique=False):
        rows={}
        for k in sorted(keys):
            a,c=by[k,'A'],by[k,'C'];z=(a['raw_sha'],c['raw_sha']) if unique else k
            require(a['new']-c['new']==a['ops']-c['ops']);rows[z]=a['new'],c['new']
        return dict(n=len(rows),a=sum(a for a,c in rows.values()),c=sum(c for a,c in rows.values()),fewer=sum(c<a for a,c in rows.values()),same=sum(c==a for a,c in rows.values()),more=sum(c>a for a,c in rows.values()))
    slices={'all':list(IDS),'holdout':[k for k in IDS if IDS[k]],'development':[k for k in IDS if not IDS[k]]}
    for g in ['I','II','mono','sym']:slices[g]=[k for k in IDS if g in k.split('_')]
    hs={v:{r['raw_sha'] for r in grid if r['variant']==v} for v in 'ABC'}
    return dict(all=group(IDS),unique=group(IDS,True),union=len(hashes),overlap={s:len(set.intersection(*(hs[v] for v in s))) for s in ('AB','AC','BC','ABC')},slices={k:{'all':group(keys),'unique':group(keys,True),'paired':paired(keys),'paired_unique':paired(keys,True)} for k,keys in slices.items()},rows=sorted(grid,key=lambda a:(a['id'],a['variant'])))
def csvdata(rows):
    out=io.StringIO();w=csv.DictWriter(out,fieldnames=list(rows[0]),lineterminator='\n');w.writeheader();w.writerows(rows);return out.getvalue().encode()
if __name__=='__main__':
    d=load();h=history(d);a=audit(d);b=csvdata(a.pop('rows'));a['history']=h
    for f,buf in [('counts.csv',b),('summary.json',(json.dumps(a,indent=2,sort_keys=True)+'\n').encode())]:
        if sys.argv[1:]==['--freeze']:(D/f).open('xb').write(buf)
        require((D/f).read_bytes()==buf)
    print('history',h['compatible']);print('all',a['all'],'unique',a['unique'],'union',a['union'],'overlap',a['overlap'])
    for k,v in a['slices'].items():print(k,v['paired'],v['paired_unique'])
