"""Positive mask experiment: bind each observation and reconstruct every coordinate."""
import base64
from collections import Counter
import csv
import gzip
import io
import itertools
import json
from pathlib import Path
import sys

D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
import design as d
import trial as t
from design import P, dump, need, sha


def read(case):
    return json.loads((D/'data'/(d.name(case)+'.json')).read_bytes())


def raw(row):
    return gzip.decompress(base64.b64decode(row['artifact']['bytecode'],validate=True))


def signed(x):
    x%=P
    return x if x<=P//2 else x-P


def difference(values):
    if len(values)==1:
        return [values[0],0,0]
    y0,y1,y2=values[:3]
    quad=(y2-2*y1+y0)*pow(2,-1,P)%P
    return [y0,signed(y1-y0-quad),signed(quad)]


def expression(coeff):
    c,b,a=coeff
    if a:
        prefix='' if a==1 else str(a)+'*'
        return f'{prefix}w0*w0 - {prefix}w0 + {c}'
    if b:
        prefix='' if b==1 else str(b)+'*'
        return f'{prefix}w0 + {c}'
    return str(c)


def report(row,case):
    s=row['scan']
    payload=dump(dict(noir_version=d.VER,bytecode=row['artifact']['bytecode']))
    need(s['rc']==0 and s['args']==d.SCAN and not s['err'] and row['scan_input']==sha(payload),'scan')
    q=json.loads(s['out'])
    need((q['schema_version'],q['artifact'],q['noir_version'],q['fixed_mode'],q['target_mode'])==
         (3,'control.json',d.VER,'all-params','all'),'mode')
    program,=q['programs']
    circuit,=program['circuits']
    n=int(case[1]!=7)
    outs=list(range(n,n+3))
    need(circuit['index']==0 and circuit['name']=='main' and circuit['return_values']==outs and
         circuit['private_parameters']==[] and circuit['public_parameters']==list(range(n)) and
         circuit['fixed_witnesses']==list(range(n)),'interface')
    targets=circuit['targets']
    need(len(targets)==3,'target count')
    for j,(w,target) in enumerate(zip(outs,targets,strict=True)):
        need(target['witness_index']==w and target['witness']==f'w{w}' and target['category']=='output' and
             target['origins']==[dict(kind='return_value',return_index=j)],'target')
    counts=Counter(r['status'] for r in targets)
    need(q['summary']==dict(targets=3,**{k:counts[k]for k in ('verified','unknown','unsafe','unsupported','error')})
         and sum(q['summary'].values())==6,'status')
    return circuit


def expected(row,case):
    offset,m,shape=case
    n=int(m!=7)
    need(row['id']==d.name(case) and row['source']==d.source(case),'source')
    process=row['compile']
    need(process['args']==d.BUILD and process['rc']==0,'build')
    obj=row['artifact']
    need(obj['noir_version']==d.VER and sha(raw(row))==row['wire'],'wire')
    field={'kind':'field'}
    params=[dict(name='x',type=field,visibility='public')] if n else []
    need(obj['abi']==dict(abi_version=1,error_types={},parameters=params,
         return_type=dict(visibility='public',abi_type=dict(kind='tuple',fields=[field]*3))),'ABI')
    report(row,case)
    vals=[]
    for r,x in zip(row['vm'],d.points(case),strict=True):
        q=r['process']
        need(r['x']==x and q['rc']==0 and q['args']==d.VM and not q['err'],'VM input')
        v=t.output(q['out'])
        need(v==d.value(case,x),'VM value')
        vals.append(v)
    ret=', '.join('w'+str(w) for w in range(n,n+3))
    header=['Compiled ACIR for main:','func 0','private parameters: []',
            'public parameters: '+('[w0]' if n else '[]'),f'return values: [{ret}]']
    coordinates=[]
    for j in range(3):
        ys=[v[j] for v in vals]
        coef=difference(ys)
        a=0 if (m>>j)&1 else j+1
        want=[offset+j,-a,a] if shape=='quadratic' else [offset+j,a,0]
        need(coef==want,'source coefficients')
        header.append(f'ASSERT w{n+j} = '+expression(coef))
        degree=2 if coef[2] else int(coef[1]!=0)
        diff=[signed(ys[i]-ys[0]) for i in (1,2)] if n else []
        sep=next((i for i,v in enumerate(diff,1) if v),None)
        need(bool(degree)==(sep is not None),'separation')
        coordinates.append(dict(witness=n+j,degree=degree,coefficients=coef,difference=diff,separating_input=sep))
    need(process['out']=='\n'.join(header)+'\n\n\n','ACIR print')
    return dict(wire=row['wire'],arity=n,coordinates=coordinates,mask=m)


def dataset():
    need(sha(dump(d.plan()))==t.PIN==sha((D/'design.json').read_bytes()),'design')
    need({p.name for p in (D/'data').iterdir()}=={d.name(c)+'.json'for c in d.cases()},'inventory')
    rows=[]
    for c in d.cases():
        row=read(c)
        rows.append((c,row,expected(row,c)))
    need(len(set(r['wire'] for _,r,_ in rows))==len(rows),'duplicate ACIR')
    return sorted(rows,key=lambda entry:entry[1]['wire'])


def catalog():
    return [dict(wire=r['wire'],bytecode=r['artifact']['bytecode'])for _,r,_ in dataset()]


def verify(packet):
    need(dump(packet)==dump(dict(version=d.VER,records=[e for _,_,e in dataset()])), 'certificate mismatch')


def csv_data(rows):
    result=io.StringIO()
    writer=csv.DictWriter(result,fieldnames=list(rows[0]),lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return result.getvalue().encode()


def tables():
    old=(D/'Noir-index-031.csv').read_bytes()
    index=list(csv.DictReader(io.StringIO(old.decode())))
    samples=[]
    slots=[]
    for case,row,proof in dataset():
        tag=d.name(case)
        wire=proof['wire']
        src=row['source'].encode()
        need(all(r['id']!=tag and r['source_sha']!=sha(src) and r['acir_sha']!=wire for r in index),'overlap')
        path=f'RND-032.zip!RND-032/data/{tag}.json#'
        index.append(dict(id=tag,origin='own',source_sha=sha(src),source_bytes=len(src),path=path+'source',
                          acir_sha=wire,acir_bytes=len(raw(row)),acir_state='standard',standard_outcome='built',artifact_path=path+'artifact'))
        circuit=report(row,case)
        w,other=t.warnings(row['compile']['err'])
        samples.append(dict(id=tag,wire=wire,arity=proof['arity'],mask=proof['mask'],constant=proof['mask'].bit_count(),
                            warnings=w,other_warnings=other,constant_wires=circuit['constant_wires'],vm=len(row['vm'])))
        for j,(p,r) in enumerate(zip(proof['coordinates'],circuit['targets'],strict=True)):
            slots.append(dict(id=tag,position=j,witness=p['witness'],degree=p['degree'],constant=int(p['degree']==0),
                              first_separation=p['separating_input'],status=r['status'],reason=r['decided_by']))
    buf=csv_data(index)
    need(buf.startswith(old),'prior changed')
    return index,samples,slots,buf


def stats():
    index,samples,slots,_=tables()
    keys=['0','1','2','3','-1']
    pair_counts={f'{keys[i]}:{keys[j]}':0 for i,j in itertools.combinations(range(5),2)}
    same01=same012=false01=false012=0
    for case,row,proof in dataset():
        if proof['arity']==0:
            continue
        vals=[t.output(v['process']['out'])for v in row['vm']]
        for k,p in enumerate(proof['coordinates']):
            ys=[v[k] for v in vals]
            constant=p['degree']==0
            same01+=int(ys[0]==ys[1])
            same012+=int(ys[0]==ys[1]==ys[2])
            false01+=int(not constant and ys[0]==ys[1])
            false012+=int(not constant and ys[0]==ys[1]==ys[2])
            for i,j in itertools.combinations(range(5),2):
                x,z=d.points(case)[i],d.points(case)[j]
                _,b,a=p['coefficients']
                need((ys[i]==ys[j])==((b+a*(x+z))%P==0),'pair criterion')
                pair_counts[f'{keys[i]}:{keys[j]}']+=int(not constant and ys[i]==ys[j])
    n=sum(r['arity'] for r in samples)
    return dict(programs=len(samples),with_input=n,with_input_slots=3*n,no_input_slots=3*(len(samples)-n),
                vm=sum(r['vm']for r in samples),values=3*sum(r['vm']for r in samples),
                degree=dict(Counter(p['degree']for p in slots)),verified=sum(p['status']=='verified'for p in slots),
                warned=sum(r['warnings']>0 for r in samples),other_warnings=sum(r['other_warnings']for r in samples),
                agrees_some=sum((r['warnings']>0)==bool(r['mask'])for r in samples),
                agrees_all=sum((r['warnings']>0)==(r['mask']==7)for r in samples),
                count_agrees=sum(r['constant']==r['constant_wires']for r in samples),
                masks=dict(Counter(r['mask'] for r in samples)),same01=same01,same012=same012,false01=false01,false012=false012,
                two_point_counts=pair_counts,index=dict(texts=len(set(r['source_sha'] for r in index)),
                artifacts=sum(bool(r['acir_sha'])for r in index),acir=len({r['acir_sha']for r in index if r['acir_sha']})))


def files():
    _,samples,slots,buf=tables()
    return {'programs.csv':csv_data(samples),'coordinates.csv':csv_data(slots),'index.csv':buf,
            'masks.json':dump(catalog()),'summary.json':dump(stats())}


if __name__=='__main__':
    for filename,data in files().items():
        if sys.argv[1:]==['freeze']:
            (D/filename).open('xb').write(data)
        need((D/filename).read_bytes()==data,filename)
    print(stats())
