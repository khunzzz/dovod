"""Reconcile both recorded orders, preserving byte identity, mode and input number."""
import csv
import io
import json
from pathlib import Path
from statistics import median
import sys

D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
import balance
import corpus as c
from corpus import need, digest, encode

PIN='919a56d7c40e7746ed4bbeaeccdf3295a56f130fd9a736ccf660a87d4abe6342'
DESIGN='12f8c1041727338a887003c5f604eacc34b9fa47ce93347217cc91228dc74545'
PRIOR='c8ac1a2b190295006aa1ee026cbbcfd146bb05bd3b720068bcd252d89bd6f741'


def read(folder,order,pin):
    plan=json.loads((D/'design.json').read_bytes())
    lines=(folder/'attempts.jsonl').read_bytes().splitlines(keepends=True)
    expected=plan['orders'][order]
    need(len(lines)==len(expected)==64,'record count')
    out={}
    paths={'attempts.jsonl'}
    for j,(line,(i,m)) in enumerate(zip(lines,expected,strict=True)):
        name=f'{i:02}_{m}'
        paths.update((name+'.txt',name+'.err'))
        raw=(folder/(name+'.txt')).read_bytes()
        err=(folder/(name+'.err')).read_bytes()
        # These frozen runs were all successful. A new failure is not an empty program.
        row=dict(position=j,order=order,mode=m,number=i,rc=0,status='text',input=plan['inputs'][i],
                 binary=pin,stdout=digest(raw),stderr=digest(err),length=len(raw),error_bytes=len(err))
        need(encode(row)==line and not err and raw.decode('utf8').strip(),'record '+name)
        need((i,m) not in out,'record collision')
        out[i,m]=(raw,err)
    need({p.name for p in folder.iterdir()}==paths,'run inventory')
    return out


def csv_bytes(rows):
    buf=io.StringIO()
    w=csv.DictWriter(buf,fieldnames=list(rows[0]),lineterminator='\n')
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue().encode()


def tables():
    plan=(D/'design.json').read_bytes()
    need(digest(plan)==DESIGN and plan==encode(c.design()),'design')
    build=json.loads((D/'build.json').read_bytes())
    need(build['driver']==PIN and build['revision']==c.REV,'producer')
    a=read(D/'forward',0,PIN)
    b=read(D/'reverse',1,PIN)
    need(a==b,'order drift')
    old=(D/'Noir-index-030.csv').read_bytes()
    need(digest(old)==PRIOR,'index pin')
    rows=list(csv.DictReader(io.StringIO(old.decode())))
    existing={r['source_sha'] for r in rows}
    need(len(existing)==len(rows)==271,'old inventory')
    texts={v[0] for v in a.values()}
    new={digest(v) for v in texts}
    overlap=len(new&existing)
    need(len(new)==len(texts)==len(a) and not overlap,'current corpus not distinct')
    for (i,mode),(raw,_) in a.items():
        rows.append(dict(id=f'r31_{i:02}_{mode}',origin='seeded_'+mode,source_sha=digest(raw),
                         source_bytes=str(len(raw)),path=f'RND-031.zip!RND-031/forward/{i:02}_{mode}.txt',
                         acir_sha='',acir_bytes='',acir_state='not_attempted',standard_outcome='not_attempted',artifact_path=''))
    index=csv_bytes(rows)
    need(index.startswith(old) and len({r['id'] for r in rows})==len(rows),'index join')
    stats=dict(texts=len({r['source_sha']for r in rows}),artifacts=sum(bool(r['acir_sha'])for r in rows),
               acir=len({r['acir_sha']for r in rows if r['acir_sha']}))
    pairs=[]
    for i in range(32):
        left,right=a[i,'normal'][0],a[i,'comptime'][0]
        pairs.append(dict(number=i,input=digest(c.material(i)),normal=len(left),comptime=len(right),
                          delta=len(right)-len(left),equal=int(left==right)))
    delta=[p['delta']for p in pairs]
    lengths={k:[p[k]for p in pairs]for k in c.MODES}
    quotas=balance.profile(*lengths.values())
    summary=dict(attempts=len(a)+len(b),stable=sum(a[k]==b[k] for k in a),texts=len(texts),
                 prior_overlap=overlap,index=stats,within=sum(r['equal']for r in pairs),
                 total={m:sum(v)for m,v in lengths.items()},medians={m:median(v)for m,v in lengths.items()},
                 positive=sum(x>0 for x in delta),zero=delta.count(0),negative=sum(x<0 for x in delta),
                 delta_total=sum(delta),delta_median=median(delta),selected=quotas[16])
    return {'summary.json':encode(summary),'quotas.json':encode(quotas),'index.csv':index,'pairs.csv':csv_bytes(pairs)}


if __name__=='__main__':
    for k,b in tables().items():
        if sys.argv[1:]==['freeze']:
            (D/k).open('xb').write(b)
        need((D/k).read_bytes()==b,k)
    print(json.loads((D/'summary.json').read_bytes()))
