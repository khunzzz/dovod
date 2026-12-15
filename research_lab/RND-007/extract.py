"""Extract only the frozen positive A/B claims. No analyser imports or execution."""
import json,hashlib,subprocess
from collections import Counter
from pathlib import Path
D=Path(__file__).resolve().parent
ROOT=D.parents[1]
ORIGIN='89f04d72cfa797fa25bc0e5a8565bbac09edf0a4'
PATH='experiments/positive_quadratic/results/'

def check(x):
    if not x:raise ValueError('evidence mismatch')

def bundle():
    hashes={}
    def read(k):
        f=ROOT/PATH/k;b=f.read_bytes()
        check(b==subprocess.check_output(['git','show',ORIGIN+':'+PATH+k],cwd=ROOT))
        hashes[k]=hashlib.sha256(b).hexdigest();return b
    plan=json.loads(read('plan.json'));orig=read('raw.jsonl');other=read('ablation.jsonl')
    keys={f'{g}_{a}':1 if g=='A' else 1+a*a for g in 'AB' for a in [1,2,3,5,7,11]}
    main=list(map(json.loads,orig.splitlines()));sub=list(map(json.loads,other.splitlines()))
    check([x[:4] for x in main]==plan['scheduled'] and len(main)==1950 and len(sub)==582)
    check(len({tuple(r[:4]) for r in main})==len(main))
    check(len({tuple(r[:3]) for r in sub})==len(sub))
    check({tuple(r[:3]) for r in sub}=={(i,k,m) for i in range(4) for k in plan['inputs'] for m in ['proof','off']}|{(-1,k,m) for k in ['A_1','B_1','II_2_mono_1'] for m in ['proof','off']})
    items={};claims=[];totals=Counter()
    for k in sorted(keys):
        f='inputs/'+k+'.json';data=json.loads(read(f));check(plan['inputs'][k]==hashes[f]);items[k]=dict(id=k,scale=keys[k],bytecode=data['bytecode'],out=3)
    for label,rows in [('raw',main),('ablation',sub)]:
        for n,r in enumerate(rows,1):
            if label=='raw':phase,block,key,mode,dt,p=r;rc=p['rc'];report=json.loads(p['stdout'])
            else:block,key,mode,dt,rc,text,_=r;phase='warmup' if block<0 else 'normal';report=json.loads(text)
            check(rc==0 and dt>0 and report['artifact']=='inputs/'+key+'.json' and report['fixed_mode']=='all-params' and report['target_mode']=='returns')
            prog,=report['programs'];c,=prog['circuits'];target,=c['targets']
            expected=key in keys and mode=='proof'
            check(('quadratic_proof' in target)==expected==(target['decided_by']=='quadratic_proof'))
            if not expected:continue
            check(report['schema_version']==4 and target['status']=='verified' and c['fixed_witnesses']==[0] and c['return_values']==[3] and c['private_parameters']==[] and c['public_parameters']==[0] and target['witness_index']==3 and target['category']=='output')
            proof=target['quadratic_proof'];check(items[key].setdefault('proof',proof)==proof)
            claims.append([label,n,phase,block,key,proof]);totals[label]+=1
    check(totals=={'raw':158,'ablation':50} and all('proof' in i for i in items.values()))
    return {'commit':ORIGIN,'source':PATH,'sha256':hashes,'items':list(items.values()),'claims':claims}
if __name__=='__main__':
    result=bundle();out=D/'inputs/bundle.json';data=json.dumps(result,ensure_ascii=False,separators=(',',':'))+'\n'
    if out.exists():check(out.read_bytes()==data.encode())
    else:out.write_text(data)
    print('Git evidence:',len(result['items']),len(result['claims']),hashlib.sha256(out.read_bytes()).hexdigest())
