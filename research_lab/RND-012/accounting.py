"""Recount complete records and distinguish the external interruption from tool statuses."""
import json,sys,hashlib,base64,csv,io,gzip
from collections import Counter
import study as s
import resume
D=s.D

def complete(actual,keys,lost):
    s.need(len(keys)==len(set(keys)) and lost in keys and set(keys)-{lost}==actual);return True
def trim(txt):return '\n'.join(t.strip() for t in txt.splitlines() if t.strip())
def actual():
    gap=resume.check();lost=gap['mode'],gap['id'];inp=s.read(D/'inputs.json','4aac5843d33b414fb7681de16b3c5e4bb8d1d0e272e415933880391eef1e4eb1');s.validate(inp)
    complete({(p.parent.name,p.stem) for p in s.S.glob('*/*.json')},resume.keys(),lost)
    return gap,inp

def out_csv(rows):
    o=io.StringIO();w=csv.DictWriter(o,fieldnames=list(rows[0]),lineterminator='\n');w.writeheader();w.writerows(rows);return o.getvalue().encode()

def recalc():
    gap,inputs=actual();entries=[];comparisons=[];counts={m:Counter() for m in 'HTR'};rawsets={m:set() for m in 'HTR'};aggregates={};combos={p:set() for p in ['HR','HT','TR']}
    for r in inputs:
        k=r['id'];n=len(r['points']);items={}
        for m in 'HTR':
            a=counts[m];a['planned_points']+=n;a['plans']+=1;isgap=(m,k)==(gap['mode'],gap['id']);x=gap if isgap else json.loads(resume.path((m,k)).read_bytes());s.need((x['mode'],x['id'])==(m,k));out=[]
            if isgap:
                s.need(x['source_sha']==r['src_sha'] and x['toml_sha']==s.sha(s.TOML.encode()) and x['external_rc']==124 and not x['stdout_available']);a['external_gap']+=1;a['external_missing_points']+=n;printed=None
            else:
                s.need(x['src_sha']==r['src_sha']);c=x['compile']
                if c['rc']!=0:
                    s.need(not x['points']);a['unavailable']+=n;a['compile_timeout' if c.get('timeout') else 'compile_error']+=1;continue
                printed=c['out'];a['built_with_log']+=1;s.need(len(x['points'])==n);a['compiler_stderr']+=bool(c['err']);a['warned']+=bool(s.re.search(r'\bwarnings?\b',c['err']+'\n'+printed,s.re.I))
                for i,(p,q) in enumerate(zip(r['points'],x['points'],strict=True)):
                    data=''.join(f'{key} = "{val}"\n' for key,val in p['input'].items());s.need(q['prover']==s.sha(data.encode()) and q['index']==i);st=s.assess(q,p['y']);a[st]+=1;a['execution_stderr']+=bool(q['err']);out.append(s.extract(q['out']) if st in ['match','different'] else None)
                a['complete_matching']+=out==[p['y'] for p in r['points']]
            ob=x['artifact'];s.need(ob['noir_version'].endswith('+'+s.VERS[m]['ref']));packed=base64.b64decode(ob['bytecode'],validate=True);b=gzip.decompress(packed);raw=s.sha(b);rawsets[m].add(raw);a['bytes_available']+=1;a['same_as_011']+=raw==r['reference']
            if isgap:s.need(raw==r['reference'])
            row=dict(id=k,group=r['group'],version=m,external_missing=int(isgap),n=n,observed=len(out),matched=sum(v==r['points'][i]['y'] for i,v in enumerate(out)),raw=raw,compressed=s.sha(packed),length=len(b),abi=s.sha(json.dumps(ob['abi'],sort_keys=True).encode()),printed=s.sha(printed.encode()) if printed else '',trim=s.sha(trim(printed).encode()) if printed else '',asserts=printed.count('\nASSERT ') if printed else '',calls=printed.count('\nCALL ') if printed else '')
            entries.append(row);items[m]=(row,out)
        for contrast in ['HR','HT','TR']:
            i,j=contrast
            if i not in items or j not in items:continue
            (u,v),(y,z)=items[i],items[j];valid=not (u['external_missing'] or y['external_missing']);combos[contrast].add((u['raw'],y['raw']));both=[(a,b) for a,b in zip(v,z) if a is not None and b is not None]
            comparisons.append(dict(id=k,group=r['group'],pair=contrast,complete=int(valid),**{field:int(u[field]==y[field]) for field in ('raw','compressed','abi')},**{field:int(y[field]==u[field]) if valid else '' for field in ('printed','trim','asserts','calls')},eligible=n,observed=len(both),same=sum(a==b for a,b in both)))
    for pair in combos:
        for group in ('all','A','inline','fold'):
            t=[r for r in comparisons if r['pair']==pair and group in ['all',r['group']]];main=[r for r in t if r['complete']];aggregates[pair+'_'+group]=dict(n=len(t),n_complete=len(main),**{field:sum(int(r[field]) for r in main) for field in ('raw','compressed','abi','printed','trim','asserts','calls')},**{field:sum(int(r[field]) for r in t) for field in ('eligible','observed','same')},all_raw_same=sum(int(r['raw']) for r in t))
    d=dict(versions=counts,unique={m:len(v) for m,v in rawsets.items()},distinct_pairs={m:len(v) for m,v in combos.items()},comparisons=aggregates)
    return {'summary.json':(json.dumps(d,indent=2,sort_keys=True)+'\n').encode(),'pairs.csv':out_csv(comparisons),'compiled.csv':out_csv(entries)}
if __name__=='__main__':
    for name,buf in recalc().items():
        f=D/name
        if sys.argv[1:]==['--freeze']:f.open('xb').write(buf)
        s.need(f.read_bytes()==buf)
    d=json.loads((D/'summary.json').read_bytes());print(d['versions'],d['unique'],d['distinct_pairs']);print({k:v for k,v in d['comparisons'].items() if k.endswith('_all')})
