"""Count the entire admissible input sets for the 60 locked arithmetic examples."""
from pathlib import Path
from collections import Counter,defaultdict
import json,sys,hashlib,math
from follow import sha,P,need,ID,pinned,output
from pairs import git
D=Path(__file__).resolve().parent
TREE='fdf18e5b0211fa5c709ad2651745372760433642'
MANIFEST='33061bbb14e35bb809579dbb7dcce0303a19961ba10714e3648ba4ca0a29801c'

def power(s,n):
    value=s
    for bit in bin(n)[3:]:
        value=f'({value} * {value})'
        if bit=='1':value=f'({value} * {s})'
    return value

def source(g,t,kind,j):
    need(g in ('I','II') and kind in ('mono','sym') and j in [1,2,4,8,16] and t in ([2,5,7] if g=='I' else [2,4,8]))
    x=power('x',t);head='fn main(x: pub Field'+(', z: Field' if g=='II' else '')+') -> pub Field {\n'
    if g=='I':head+='    let z = '+x+';\n'
    head+='    assert(z*z == x);\n'
    if g=='II':head+='    assert('+x+' * z == z);\n'
    expr=power('z',2*j) if kind=='mono' else power('(z + 1)',2*j)+' + '+power('(z - 1)',2*j)
    return head+'    '+expr+'\n}\n'

def expected(kind,j,z):
    if kind=='mono':return pow(z*z%P,j,P)
    return sum(2*math.comb(2*j,2*k)*pow(z,2*k,P) for k in range(j+1))%P

def collect():
    base=D.parent/'RND-012';manifest=pinned(base/'SHA256SUMS',MANIFEST);pins={s.split()[1]:s.split()[0] for s in manifest.decode().splitlines()}
    def file(k):return json.loads(pinned(base/k,pins[k]))
    rows=[];supp=json.loads('['+','.join((D/'control/repeat.jsonl').read_text().splitlines())+']')[3:]
    for r in file('inputs.json'):
        if r['group']!='A':continue
        k=r['id'];ref=git('show',TREE+':'+k[2:]+'.json');native=json.loads(ref);need(native['status']=='ok' and native['id']==k[2:] and native['variants']['A']['source']==r['source'] and native['variants']['A']['acir_sha256']==r['reference']);logs={};hashes={}
        for mode in 'HTR':
            name=f'series/{mode}/{k}.json'
            if mode=='R' and k==ID:
                need(name not in pins);logs['separate']=[dict(q['run'],unchanged=q['unchanged'],prover=q['prover']) for q in supp];hashes['separate']=sha((D/'control/repeat.jsonl').read_bytes());continue
            item=file(name);need(item['src_sha']==r['src_sha'] and item['id']==k and item['mode']==mode and item['compile']['rc']==0);logs[mode]=item['points'];hashes[mode]=pins[name]
        items=[];need(all(len(v)==len(r['points']) for v in logs.values()))
        for ix,(pt,abc) in enumerate(zip(r['points'],native['observations'],strict=True)):
            xy=pt['input'];need(abc['x']==xy['x'] and abc['z']==xy.get('z',abc['z']) and abc['ref']==pt['y']);h=sha(''.join(f'{key} = "{val}"\n' for key,val in xy.items()).encode());o=dict(abc)
            for mode,v in logs.items():
                record=v[ix];need(record['rc']==0 and record['prover']==h and record['unchanged']);o[mode]=output(record['out'])
            items.append(o)
        rows.append(dict(id=k,source=r['source'],native=sha(ref),logs=hashes,items=items))
    return rows

def load():return json.loads((D/'points.json').read_bytes())
def derive(rows):
    need(len(rows)==len({r['id'] for r in rows})==60);tot=Counter();groups=defaultdict(Counter)
    for r in rows:
        label,g,t,k,j=r['id'].split('_');t=int(t);j=int(j);need(label=='a' and r['source']==source(g,t,k,j));n=2*t-(1 if g=='I' else 0);need(math.gcd(n,P-1)==n);pub=defaultdict(set);roots=set();mode='separate' if r['id']==ID else 'R';need(set(r['logs'])=={'H','T',mode});qs=r['items'];need(len(qs)==n+1)
        for o in qs:
            x,z=o['x'],o['z'];need(0<=x<P and 0<=z<P and z*z%P==x);v=x if g=='I' else z
            need((pow(x,t,P)==z if g=='I' else pow(x,t,P)*z%P==z) and pow(v,n+1,P)==v);need(v not in roots);roots.add(v)
            y=expected(k,j,z);need(set(o)=={'x','z','ref','A','B','C','H','T',mode} and all(o[b]==y for b in ['ref','A','B','C','H','T',mode]));pub[x].add(y)
        need(len(roots)==n+1 and len(pub)==(n+1 if g=='I' else n//2+1) and all(len(v)==1 for v in pub.values()));part=groups[f'{g}_{t}'];part.update(programs=1,full=len(roots),public=len(pub),distinct_output_values=len({next(iter(v)) for v in pub.values()}));tot.update(programs=1,points=len(qs),public=len(pub),ABC=3*len(qs),H=len(qs),T=len(qs),R_original=len(qs) if mode=='R' else 0,repeat=len(qs) if mode=='separate' else 0)
    need(len(groups)==6 and all(t['programs']==10 for t in groups.values()));return dict(tot,groups=dict(groups))
if __name__=='__main__':
    mode=sys.argv[1];need(mode in ('freeze','source','check'))
    if mode=='freeze':(D/'points.json').open('x').write(json.dumps(collect(),sort_keys=True,indent=1)+'\n')
    if mode=='source':need(collect()==load())
    d=derive(load());b=(json.dumps(d,sort_keys=True,indent=2)+'\n').encode();p=D/'coverage.json'
    if mode=='freeze':p.open('xb').write(b)
    need(b==p.read_bytes());print(d)
