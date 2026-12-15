"""Second recount, only on the SHA-pinned, archived RND-004 A/B/C positive packet."""
import base64,csv,gzip,hashlib,io,json,sys
from pathlib import Path
from collections import defaultdict,Counter
D=Path(__file__).resolve().parent
PIN='88128b862d39afba7b47cd0489ca1963ce265c9ab439ec4393d82bc6cf61be17'

def ok(v):
    if not v:raise ValueError('cross-check failed')
def frozen(b):
    ok(hashlib.sha256(b).hexdigest()==PIN);return json.loads(b)

def recount():
    data=frozen((D/'evidence.json').read_bytes());csvrows=list(csv.DictReader((D/'counts.csv').read_text().splitlines()))
    expected={(q['id'],q['variant']):q for q in csvrows};ok(len(expected)==len(csvrows)==180)
    groups=defaultdict(list);sizes={};by_id=defaultdict(dict);roles={};ops=0
    for r in data['records']:
        name,v=r['id'],r['variant'];e=expected.pop((name,v));b=gzip.decompress(base64.b64decode(r['encoded'],validate=True));stream=io.BytesIO(b)
        def take(n):
            x=stream.read(n);ok(len(x)==n);return x
        def byte():return take(1)[0]
        def count():
            t=byte()
            if t==220:return int.from_bytes(take(2),'big')
            ok(144<=t<=159);return t-144
        def scalar():ok(take(2)==b'\xc4\x20');return int.from_bytes(take(32),'big')
        def wires():return [byte() for _ in range(count())]
        ok(take(9)==b'\x03\x92\x91\x96\xa4main');n=count();used=set();ops+=n
        for _ in range(n):
            ok(take(13)==b'\x81\xaaAssertZero\x93')
            for arity in [2,1]:
                for _ in range(count()):
                    ok(count()==arity+1);ok(scalar()!=0);used.update(take(arity))
            scalar()
        private,public,outputs=wires(),wires(),wires();ok(take(2)==b'\x90\x90' and not stream.read())
        fixed=set(private+public);out=set(outputs);ok(public==[0] and private==([1] if name.startswith('II_') else []) and len(out)==len(outputs)==1 and not out&fixed and out|fixed<=used)
        noninputs=used-fixed;ok(len(noninputs)==n-len(fixed));h=hashlib.sha256(b).hexdigest();ok(e['raw_sha']==h==r['raw_sha']);ok([int(e[k]) for k in ['fixed','old','new','added','ops']]==[len(fixed),len(out),len(noninputs),len(noninputs-out),n]);groups[h].append(r);by_id[name][v]=h;ok(sizes.setdefault(h,len(noninputs))==len(noninputs))
        if v=='A':roles[name]=sorted([[i,'output' if i in out else 'intermediate','verified'] for i in noninputs])
    ok(not expected and len(roles)==len(data['reports'])==60)
    for row in data['reports']:ok(roles.pop(row['id'])==sorted(row['targets']))
    ok(not roles)
    counts=Counter(''.join(sorted({x['variant'] for x in g})) for g in groups.values());pairs={(q['A'],q['C']) for q in by_id.values()};total=lambda hs:sum(sizes[h] for h in hs)
    a=total(x for x,y in pairs);c=total(y for x,y in pairs);ca=total({x for x,y in pairs});cc=total({y for x,y in pairs});extra=(ca-cc)-(a-c)
    ok(all(len({x['holdout'] for x in g})==1 for g in groups.values()))
    return dict(n=len(data['records']),sources=len({r['source_sha'] for r in data['records']}),bytecodes=len(groups),distinct_hits=sum(sizes.values()),all_hits=sum(sizes[h]*len(g) for h,g in groups.items()),operators=ops,groups=counts,overlap_splits=0,AC=dict(pairs=len(pairs),paired_A=a,paired_C=c,unique_A=ca,unique_C=cc,matched_diff=a-c,extra_collapse=extra))
if __name__=='__main__':
    b=(json.dumps(recount(),indent=2,sort_keys=True)+'\n').encode();dest=D/'cross.json'
    if sys.argv[1:]==['--freeze']:dest.open('xb').write(b)
    ok(dest.read_bytes()==b);print(b.decode())
