"""Triangular comparisons in frozen scalar controls. No compiler invocation."""
from collections import defaultdict
import csv
import io
import json
import re
from journal import need,sha,unpack

GAP='a_I_7_mono_16'
MODES='HTR'


def output(q,pt):
    need(q['rc']==0 and not q['err'] and q['unchanged'] is True,'execution')
    args=''.join(f'{k} = "{v}"\n' for k,v in pt['input'].items()).encode()
    need(q['prover']==sha(args),'input argument digest')
    values=re.findall(r'^\[controls\] Circuit output: (0x[0-9a-fA-F]+|[0-9]+)$',q['out'],re.M)
    need(len(values)==1 and int(values[0],0)==pt['y'],'observation')
    return int(values[0],0)


def check_format(blobs,rows):
    # Invert the known format edit on the archived R bytes. No ACIR execution.
    b=blobs['R'];n=b[2]-144
    markers=list(re.finditer(rb'\x96(?:\xa4main|\xa1[fg])',b))
    need(b[:2]==b'\x03\x92' and len(markers)==n and 1<=n<=3 and
         markers[0].start()==3 and markers[0].group()==b'\x96\xa4main','frozen marker set')
    need(len({r['fingerprint'] for r in rows.values()})==1 and
         all(int(r['functions'])==n for r in rows.values()) and not rows['R']['indices'],'field metadata')
    for mode in 'HT':
        idx=list(map(int,rows[mode]['indices'].split(';')))
        need(len(idx)==n and all(0<=i<128 and (i==0)==(mode=='H') for i in idx),'index encoding')
        segments=[];offset=0
        for marker,i in zip(markers,idx,strict=True):
            segments.extend([b[offset:marker.start()],b'\x97',marker.group()[1:],bytes([i])])
            offset=marker.end()
        need(b''.join(segments)+b[offset:]==blobs[mode],'format reconstruction')
    return n


def repeat(a,src,gap,compiler,prints):
    v,c,art,*runs=map(json.loads,a.blob('RND-013/control/repeat.jsonl').splitlines())
    need(v['src']==src['src_sha'] and v['binary']==compiler['sha256'] and v['toml']==gap['toml_sha'] and
         v['version']['out']==compiler['version'] and v['version']['rc']==0,'control producer')
    need(c['compile']['rc']==0 and not c['compile']['err'] and c['compile']['out'] in prints and
         art['artifact']==gap['artifact'],'control artifact')
    for q,p in zip(runs,src['points'],strict=True):
        need(p['input']=={'x':q['x']},'control order')
        output(dict(q['run'],prover=q['prover'],unchanged=q['unchanged']),p)
    return len(runs)


def rebuild(a):
    sources=a.get('RND-012/inputs.json');vers=a.get('RND-012/versions.json')
    plan=a.get('RND-012/series/plan.json')
    for key in ('inputs.json','versions.json'):
        need(sha(a.blob('RND-012/'+key))==plan['pins'][key],'protocol')
    need(len({s['id'] for s in sources})==len(sources)==len({s['src_sha'] for s in sources})==108,'sources')
    checks={}
    for r in csv.DictReader(io.StringIO(a.blob('RND-012/wire.csv').decode())):
        k=r['id'],r['mode'];need(k not in checks,'duplicate entry');checks[k]=r
    observed={m:{} for m in MODES};part={m:defaultdict(set) for m in MODES}
    records=[];args={};functions=0;separate=0;raw_all=set()
    for s in sources:
        i=s['id'];need(sha(s['source'].encode())==s['src_sha'],'source')
        domain={tuple(sorted(pt['input'].items())):pt['y'] for pt in s['points']}
        need(len(domain)==len(s['points'])>0,'domain')
        blobs={};prints=set();abi=[];meta={};row=dict(id=i,points=len(domain),gap=int(i==GAP))
        for m in MODES:
            meta[m]=checks.pop((i,m));lost=(i,m)==(GAP,'R')
            need(int(meta[m]['gap'])==int(lost),'lost marker')
            q=a.get('RND-012/interrupted.json' if lost else f'RND-012/series/{m}/{i}.json')
            need((q['mode'],q['id'])==(m,i),'record key')
            obj=q['artifact'];ver=obj['noir_version']
            need(ver.endswith('+'+vers[m]['ref']) and 'noirc version = '+ver in
                 vers[m]['binaries']['nargo']['version'].splitlines(),'producer')
            b=unpack(obj);blobs[m]=b;row[m]=sha(b);raw_all.add(b)
            part[m][b].add(i);shape=dict(obj['abi'])
            need(shape.pop('abi_version',None)==(1 if m=='R' else None),'abi version');abi.append(shape)
            if lost:
                need(not q['complete'] and q['external_rc']==124 and not q['stdout_available'] and
                     q['source_sha']==s['src_sha'] and q['toml_sha']==sha(plan['toml'].encode()) and 'points' not in q,'partial')
                separate=repeat(a,s,q,vers[m]['binaries']['nargo'],prints)
            else:
                c=q['compile'];need(q['src_sha']==s['src_sha'] and c['rc']==0 and not c['err'] and c['out'],'build')
                prints.add(c['out'])
                for j,(pt,obs) in enumerate(zip(s['points'],q['points'],strict=True)):
                    need(obs['index']==j,'sequence');output(obs,pt)
                observed[m][i]=domain
        need(len(prints)==1 and abi[0]==abi[1]==abi[2] and row['R']==s['reference'],'print, ABI or reference')
        functions+=check_format(blobs,meta)
        need(args.setdefault(blobs['R'],domain)==domain,'duplicate domain')
        records.append(row)
    need(not checks,'unused wire rows')
    classes={m:{frozenset(ids) for ids in part[m].values()} for m in MODES}
    need(classes['H']==classes['T']==classes['R'],'different partitions')
    common=set.intersection(*(set(d) for d in observed.values()))
    need(len(common)==107 and GAP not in common,'joint support')
    n={m:sum(map(len,d.values())) for m,d in observed.items()}
    unique={m:sum(len(args[b]) for b,ids in part['R'].items() if ids & observed[m].keys()) for m in MODES}
    triples=sum(len(observed['H'][i]) for i in common)
    stats=dict(by_source=n,observed=sum(n.values()),unique=unique,distinct={m:len(part[m]) for m in MODES},
               raw_union=len(raw_all),classes=len(args),complete_classes=sum(bool(ids & common) for ids in classes['R']),
               complete_sources=len(common),triples=triples,separate=separate,functions_per_version=functions,
               unique_triples=sum(len(args[b]) for b,ids in part['R'].items() if ids & common),
               pairwise={m:sum(len(observed[m[0]][i]) for i in observed[m[0]].keys()&observed[m[1]].keys())
                         for m in ['HT','HR','TR']},duplicates=sorted(sorted(c) for c in classes['R'] if len(c)>1))
    return stats,records


def history(a):
    rows=a.get('RND-013/fields.json');errors={}
    need(len(rows)==len({r['id'] for r in rows})==81,'historical inventory')
    for r in rows:
        left,right=r['may'],r['now'];need(r['dec']==right,'snapshot')
        u,v=left['parts'],right['parts'];need(u.keys()==v.keys() and left['sha']!=right['sha'],'fields')
        diff={k:u[k][1]-v[k][1] for k in u if u[k]!=v[k]}
        need((not diff)==r['direct'] and left['size']-right['size']==1+sum(diff.values()),'offset')
        if diff:errors[r['id']]=diff
    return dict(equal=len(rows)-len(errors),exceptions=errors)
