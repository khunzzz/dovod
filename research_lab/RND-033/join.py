"""Read only the fixed positive evidence sets listed in PLAN.md, never invoke a toolchain."""
import base64
import csv
from collections import Counter
import gzip
import hashlib
import io
import json
from pathlib import Path
import re

D=Path(__file__).resolve().parent
VER='1.0.0-rc.4+9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
WARNING='warning: Return variable contains a constant value'
SCAN=['--fixed','all-params','--targets','all','--format','json','--no-solve','--no-refine']
COUNTS={23:24,26:12,27:15,28:80,32:30}


def need(ok,key):
    if not ok:raise ValueError(key)


def sha(data):return hashlib.sha256(data).hexdigest()


def encode(value):return (json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))+'\n').encode()


class Archive:
    def __init__(self,root=D.parent):
        self.root=root.resolve()
        self.inputs={}
    def read(self,path):
        need(re.fullmatch(r'RND-\d{3}/[a-zA-Z0-9_./-]+',path) and '..' not in path,'location')
        p=self.root/path
        need(p.resolve()==p and p.is_file(),path)
        data=p.read_bytes()
        h=sha(data)
        need(self.inputs.setdefault(path,h)==h,'changed '+path)
        return data
    def obj(self,path):return json.loads(self.read(path))
    def csv(self,path):return list(csv.DictReader(io.StringIO(self.read(path).decode())))


def keyed(rows,field='id'):
    out={r[field]:r for r in rows}
    need(len(out)==len(rows)>0 and all(out),'keys '+field)
    return out


def warning(r,mode):
    need(mode in ('standard','enums'),'compiler mode')
    args=['compile','--force','--print-acir']+(['-Zenums'] if mode=='enums' else [])
    need(r['rc']==0 and r['args']==args and r['out'] and type(r['err']) is str,'compiler log')
    lines=[s for s in r['err'].splitlines() if s.startswith('warning:')]
    return WARNING in lines,len(lines)-lines.count(WARNING)


def profile(q):
    need((q['schema_version'],q['noir_version'],q['fixed_mode'],q['target_mode'])==(3,VER,'all-params','all'),'version/mode')
    program,=q['programs']
    out=[]
    for i,c in enumerate(program['circuits']):
        fixed=sorted(c['private_parameters']+c['public_parameters'])
        ret=c['return_values']
        need(i==c['index'] and (i!=0 or c['name']=='main') and c['fixed_witnesses']==fixed,'interface')
        need(ret and len(ret)==len(set(ret)) and not set(ret)&set(fixed),'outputs')
        seen=set()
        for t in c['targets']:
            w=t['witness_index']
            need(w not in fixed and w not in seen and t['witness']=='w'+str(w),'duplicate or fixed')
            seen.add(w)
            role='output' if w in ret else 'intermediate'
            origins: list[dict]=[dict(kind='return_value',return_index=ret.index(w))] if w in ret else [dict(kind='intermediate')]
            # A role is counted once, even if a second provenance annotation is present.
            if role=='intermediate' and len(t['origins'])==2:
                origins.append(dict(kind='brillig_simple_output',opcode_index=3,function_id=0,function_name='directive_invert'))
            need(t['category']==role and t['origins']==origins,'position')
            need(t['status'] in ('verified','unknown'),'unexpected status')
            out.append((i,w,role,t['status']))
        need(set(ret)<=seen and sorted(seen|set(fixed))==list(range(c['witness_wires'])),'missing witness')
    counts=Counter(x[3] for x in out)
    need(out and q['summary']==dict(targets=len(out),verified=counts['verified'],unknown=counts['unknown'],unsafe=0,unsupported=0,error=0),'summary')
    return sorted(out)


def linkage(a):
    rows={}
    for b in a.csv('RND-028/bindings.csv'):
        key=(b['id'],int(b['function']),int(b['witness']))
        need(key not in rows,'repeated binding')
        rows[key]=(b['acir_sha'],b['role'],b['static_status'],int(b['rule']),int(b['step']))
    return rows


def bind(rows,graph,k,ref,slots):
    links={}
    for i,num in enumerate(ref['refs']):
        need(0<=num<len(graph['rules']),'rule')
        for j,s in enumerate(graph['rules'][num]['steps']):
            for w in s['outs'] if 'rule' in s else [s['out']]:
                need((i,w) not in links,'double assignment')
                links[i,w]=(num,j)
    for i,w,role,status in slots:
        need((i,w) in links and rows.pop((k,i,w),None)==(ref['sha'],role,status,*links.pop((i,w))),'graph binding')
    need(not links,'extra graph step')


def match(a,reg,series,tag,mode):
    k=tag
    if series==28:
        if tag.startswith('012_b_'):k=tag[6:]
        if tag.startswith(('014_','015_')):k=tag[4:]
    if series==23:
        r=a.obj(f'RND-022/runs/{mode}/{k}.json')
        src=a.read(f'RND-016/official/raw/{k}.txt')
        need(r['source']==sha(src) and r['mode']==mode and r['id']==k,k)
        obj=r['artifact'];build=r
    elif tag.startswith(('014_','015_')):
        base=('RND-014/data/log/' if tag.startswith('014_') else 'RND-015/data/')+k+'/'
        src=a.read(base+'main.nr');obj=a.obj(base+'object.json');build=a.obj(base+'build.json')
    elif tag.startswith('012_b_'):
        r=a.obj('RND-009/series/'+k+'.json');need(r['id']==k,k)
        src=r['source'].encode();obj=dict(noir_version=r['version'],bytecode=r['bytecode'],abi=r['abi']);build=r['compile']
    else:
        n=24 if series==28 else series
        r=a.obj(f'RND-{n:03}/data/{k}.json');need(r['id']==k,k)
        src=r['src' if n==24 else 'source'].encode();obj=r['artifact'];build=r['compile']
    wire=gzip.decompress(base64.b64decode(obj['bytecode'],validate=True));h=sha(wire)
    need(obj['noir_version']==VER and (sha(src),len(src),h,len(wire))==(reg['source_sha'],int(reg['source_bytes']),reg['acir_sha'],int(reg['acir_bytes'])),tag+' index')
    warned,other=warning(build,mode)
    if series==28:
        data=a.read(f'RND-028/runs/{k}.json');q=json.loads(data)
        need(sha(data)==a.obj('RND-028/previous.json')['files'][k] and q['artifact']=='control.json','raw report')
    else:
        v=r if series==32 else a.obj(f'RND-{series:03}/runs/{k}.json')
        run=v['scan'] if series==32 else v if series==23 else v['plain']
        file='case.json' if series==27 else 'control.json'
        need(run['args']==['scan',file,*SCAN] and run['rc']==0 and run['err']=='',k+' process')
        need(v['id']==k and v[{23:'sha',26:'sha',27:'acir_sha',32:'wire'}[series]]==h,'identity')
        payload=obj if series in (26,27) else dict(noir_version=VER,bytecode=obj['bytecode'])
        need(sha(encode(payload))==v['scan_input' if series==32 else 'input_sha'],k+' CLI input')
        q=json.loads(run['out']);need(q['artifact']==file,'CLI name')
    extras=[(c['index'],t['witness_index'])for c in q['programs'][0]['circuits']for t in c['targets']if len(t['origins'])>1]
    if k=='13_sample':
        need(extras==[(0,12)] and build['out'].splitlines()[8]=='BRILLIG CALL func: 0, predicate: 1, inputs: [w4], outputs: [w12]' and 'unconstrained func 0: directive_invert' in build['out'].splitlines(),'dual origin')
    else:need(not extras,'unexpected provenance')
    if series==23:binary=v['binary']
    elif series==32:binary=a.obj('RND-032/design.json')['cli']
    else:binary=a.obj(f'RND-{series:03}/build.json')['binary']
    need(re.fullmatch('[0-9a-f]{64}',binary),k+' binary')
    return dict(id=tag,local=k,series=series,wire=h,source=sha(src),origin=reg['origin'],mode=mode,
                binary=binary,warned=warned,other=other,profile=profile(q))


def collect(a):
    reg=keyed(a.csv('RND-032/index.csv'))
    src=keyed(a.csv('RND-023/programs.csv'))
    selections=keyed(a.csv('RND-022/pairs.csv'))
    graph=a.obj('RND-028/runs/graph.json');need(graph['version']==VER,'DAG version')
    refs=keyed(graph['programs']);links=linkage(a)
    roster={23:sorted(src),26:sorted(keyed(a.obj('RND-026/word_catalog.json'))),
            27:sorted(keyed(a.obj('RND-027/carry_catalog.json'))),32:sorted(keyed(a.csv('RND-032/programs.csv')))}
    by_wire={}
    for tag,row in reg.items():by_wire.setdefault(row['acir_sha'],[]).append(tag)
    roster[28]=[]
    for k,v in refs.items():
        tag,=by_wire[v['sha']]
        need(tag in (k,'012_b_'+k,'014_'+k,'015_'+k),'DAG alias')
        roster[28].append(tag)
    records=[]
    for n,total in COUNTS.items():
        need(len(roster[n])==total,n)
        for k in sorted(roster[n]):
            mode=src[k]['mode'] if n==23 else 'standard'
            r=match(a,reg[k],n,k,mode)
            if n==23:
                need(selections[k]['chosen']==mode and selections[k][mode+'_sha']==r['wire']==src[k]['sha'] and int(src[k]['warned'])==r['warned'],'selected build')
            if n==28:bind(links,graph,r['local'],refs[r['local']],r['profile'])
            records.append(r)
    need(not links and len(keyed(records))==len(keyed(records,'source'))==sum(COUNTS.values()),'incomplete join')
    return records
