"""Independent reconstruction from archived printouts; only the sealed family."""
import csv,io,json,re,subprocess as sp,sys,os,tempfile,copy
from collections import Counter,defaultdict
from pathlib import Path
from inputs import records,refs,D,P,VERSION,need,sha,enc
ARGS=['scan','control.json','--fixed','all-params','--targets','all','--format','json','--no-solve','--no-refine']

def row(text):
    m=re.fullmatch(r'ASSERT w(\d+) = (.+)',text)
    if not m:raise ValueError(text)
    expr=m[2].replace(' - ',' + -');add=0;linear=[];square=[]
    for term in expr.split(' + '):
        a=re.fullmatch(r'w(\d+)\*w(\d+)',term);b=re.fullmatch(r'(-?)(?:(\d+)\*)?w(\d+)',term)
        if a:need(a[1]==a[2],term);square.append(int(a[1]))
        elif b:linear.append([(-1 if b[1]else 1)*int(b[2]or 1),int(b[3])])
        else:need(re.fullmatch('-?[0-9]+',term),term);add+=int(term)
    return dict(out=int(m[1]),add=add,linear=sorted(linear,key=lambda q:q[1]),square=square)
def ws(xs):return '['+', '.join('w'+str(v)for v in xs)+']'
def parse_ids(s):
    a=[int(v[1:])for v in s[1:-1].split(', ')];need(ws(a)==s);return a

def graph(rs,share=True):
    rules=[];progs=[];idx={}
    for r in rs:
        lines=r['print'].strip().split('\n');need(lines.pop(0)=='Compiled ACIR for main:');blocks='\n'.join(lines).split('\n\n');table=[None]*len(blocks);n=r['arity']
        for i in reversed(range(len(blocks))):
            lines=blocks[i].splitlines();names=ws(range(n));ret=ws(range(n,2*n));need(lines[:4]==[f'func {i}','private parameters: '+(names if i else '[]'),'public parameters: '+('[]'if i else names),'return values: '+ret],r['id']);steps=[];known=set(range(n))
            for text in lines[4:]:
                if text.startswith('ASSERT '):
                    s=row(text);args=[j for _,j in s['linear']]+s['square'];dst=[s['out']]
                else:
                    m=re.fullmatch(r'CALL func: (\d+), predicate: 1, inputs: (\[.+\]), outputs: (\[.+\])',text)
                    if not m:raise ValueError(text)
                    j=int(m[1]);need(i<j<len(blocks));args=parse_ids(m[2]);dst=parse_ids(m[3]);need(len(args)==n==len(dst));s=dict(rule=table[j],args=args,outs=dst)
                need(set(args)<=known and not known.intersection(dst)and len(set(dst))==len(dst),text);known.update(dst);steps.append(s)
            need(set(range(n,2*n))<=known);rule=dict(arity=n,steps=steps);key=enc(rule)
            if key not in idx or not share:idx[key]=len(rules);rules.append(rule)
            table[i]=idx[key]
        progs.append(dict(id=r['id'],sha=r['sha'],refs=table))
    return dict(version=VERSION,rules=rules,programs=progs)

def evaluate(rules,k,args):
    r=rules[k];n=r['arity'];need(len(args)==n);v=dict(enumerate(args))
    for s in r['steps']:
        if 'rule'in s:
            need(s['rule']<k);y=evaluate(rules,s['rule'],[v[i]for i in s['args']]);v.update(zip(s['outs'],y,strict=True))
        else:v[s['out']]=(s['add']+sum(c*v[j]for c,j in s['linear'])+sum(v[j]**2 for j in s['square']))%P
    return [v[i]for i in range(n,2*n)]

def read():return json.loads((D/'runs/graph.json').read_bytes())
def verify(x,rs):
    expect=graph(rs);need(enc(x)==enc(expect),'different dictionary or bindings');need(len(set(map(enc,x['rules'])))==len(x['rules']),'duplicate rule')
    for b,r in zip(x['programs'],rs,strict=True):
        for args,out in r['vm']:need(evaluate(x['rules'],b['refs'][0],args)==out,r['id'])

def run(exe,d):
    exe=exe.resolve(strict=True);h=sha(exe.read_bytes());d.mkdir();rs=records();base=json.loads((D/'previous.json').read_bytes());need(set(base['files'])=={r['id']for r in rs});blobs=[]
    with tempfile.TemporaryDirectory()as td:
        p=Path(td)
        def call(args):return sp.run([exe,*args],cwd=p,stdin=sp.DEVNULL,capture_output=True,timeout=50,env=dict(PATH=os.environ['PATH'],LC_ALL='C.UTF-8',HOME=td,TMPDIR=td))
        for j in (1,2,2,1):
            q=call(['proof-dag','--jobs',str(j)]);need(not q.returncode and not q.stderr,'dag');blobs.append(q.stdout)
        need(len(set(blobs))==1,'worker disagreement');(d/'graph.json').open('xb').write(blobs[0]);(d/'streams.json').open('xb').write(enc([dict(jobs=j,sha=sha(v))for j,v in zip([1,2,2,1],blobs,strict=True)]));neg=[]
        for args in [['--jobs','0'],['--jobs','3'],['control.json']]:
            q=call(['proof-dag',*args]);need(q.returncode>0 and not q.stdout and q.stderr);neg.append([args,q.returncode])
        (d/'negative.json').open('xb').write(enc(neg))
        for r in rs:
            k=r['id'];v=enc(r['artifact']);f=p/'control.json';f.write_bytes(v);q=call(ARGS);need(q.returncode==0 and not q.stderr and f.read_bytes()==v and sha(q.stdout)==base['files'][k],k);(d/(k+'.json')).open('xb').write(q.stdout)
    need(h==sha(exe.read_bytes()));return h

def stats(rules):
    ops=[s for r in rules for s in r['steps']];return dict(rules=len(rules),calls=sum('rule'in s for s in ops),rows=sum('out'in s for s in ops),slots=sum(len(s['outs'])if 'rule'in s else 1 for s in ops))

def outputs():
    rs=records();need(enc(refs(rs[36:]))==(D/'deep.json').read_bytes());x=read();verify(x,rs);d=D/'runs';base=json.loads((D/'previous.json').read_bytes());need(base['binary']=='81aaab87c9cd84e6310edfc91a0fccc52de160b0d9dde65c818543bc1487d3ba');keys={t['id']for t in rs};need(set(base['files'])==keys and {p.name for p in d.iterdir()}=={k+'.json'for k in keys}|{'streams.json','graph.json','negative.json'})
    need(json.loads((d/'streams.json').read_bytes())==[dict(jobs=j,sha=sha((d/'graph.json').read_bytes()))for j in [1,2,2,1]]);need(json.loads((d/'negative.json').read_bytes())==[[['--jobs','0'],2],[['--jobs','3'],2],[['control.json'],2]])
    flat=graph(rs,False);other=graph(rs[::-1]);need(len(other['rules'])==len(x['rules']));coord=[];use=Counter();role=Counter();roots=Counter();group=defaultdict(Counter);sets=defaultdict(set)
    for r,b,unshared in zip(rs,x['programs'],flat['programs'],strict=True):
        k=r['id'];n=r['arity'];raw=(d/(k+'.json')).read_bytes();need(sha(raw)==base['files'][k]);z=json.loads(raw);need(z['schema_version']==3 and z['fixed_mode']=='all-params'and z['target_mode']=='all'and z['noir_version']==VERSION and z['artifact']=='control.json');p,=z['programs'];circs=p['circuits'];need(len(circs)==len(b['refs']));statuses=Counter();g=group[r['origin']];g['programs']+=1;g['vm']+=len(r['vm']);g['defs']+=len(circs)
        for i,(c,num) in enumerate(zip(circs,b['refs'],strict=True)):
            use[num]+=1;sets[r['origin']].add(num);rule=x['rules'][num];need(c['index']==i and c['fixed_witnesses']==list(range(n))and c['return_values']==list(range(n,2*n)),k);expected={w:j for j,s in enumerate(rule['steps'])for w in (s['outs']if 'rule'in s else [s['out']])}
            for t in c['targets']:
                w=t['witness_index'];cat='output'if w<2*n else 'intermediate';need(w in expected and t['category']==cat and t['status'] in ('unknown','verified'),k);j=expected.pop(w);status=t['status'];role[status]+=1;statuses[status]+=1;g[status]+=1
                if i==0 and cat=='output':roots[status]+=1;g['roots']+=1
                coord.append([k,r['sha'],i,w,cat,num,j,status])
            need(not expected,k)
        need(z['summary']['targets']==sum(statuses.values())and all(z['summary'][key]==statuses[key]for key in ['verified','unknown']),k)
        for args,out in r['vm']:need(evaluate(flat['rules'],unshared['refs'][0],args)==out,k)
    need(set(use)==set(range(len(x['rules'])))and len(coord)==stats(flat['rules'])['slots']);count=Counter(use.values());summary=dict(static=role,main=roots,programs=len(rs),groups=group,local_rules={k:len(v)for k,v in sets.items()},vm=sum(len(r['vm'])for r in rs),values=sum(len(r['vm'])*r['arity']for r in rs),shared=stats(x['rules']),flat=stats(flat['rules']),cost_by_worker=[stats(x['rules'][k::2]) for k in range(2)],bytes=[len(enc(flat)),len(enc(x))],uses=count)
    f=io.StringIO();w=csv.writer(f,lineterminator='\n');w.writerow(['id','acir_sha','function','witness','role','rule','step','static_status']);w.writerows(coord)
    return {'summary.json':enc(summary),'bindings.csv':f.getvalue().encode(),'flat.json':enc(flat)}
if __name__=='__main__':
    if len(sys.argv)>1:print(run(Path(sys.argv[1]),D/'runs'))
    for k,b in outputs().items():
        if len(sys.argv)>1:(D/k).open('xb').write(b)
        need((D/k).read_bytes()==b,k)
    print((D/'summary.json').read_text())