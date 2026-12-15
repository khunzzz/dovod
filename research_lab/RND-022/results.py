from batch22 import D,inputs,old,raw,sha,need,dump,MODES,NARGO,V,PIN,TOML
from collections import Counter,defaultdict
import io,json,csv,sys

def state(rc,a):
    if rc is None:return 'timeout'
    if rc<0:return 'signal'
    if rc>0:return 'rejected'
    return 'missing' if a is None else 'built'

def read():
    rows,src=inputs();p=D/'runs';want=dict(archive=PIN,nargo=NARGO,version=V,timeout=30,manifest=TOML,modes=MODES,inputs={k:sha(t) for k,t in src.items()},plan=sha((D/'PLAN.md').read_bytes()))
    need((p/'protocol.json').read_bytes()==dump(want),'protocol')
    files={(m,k):p/m/(k+'.json')for k in src for m in MODES}
    need(set(files.values())|{p/'protocol.json'}=={f for f in p.rglob('*')if f.is_file()},'inventory')
    return {key:json.loads(f.read_bytes())for key,f in files.items()}

def csvbytes(rows):
    out=io.StringIO();w=csv.DictWriter(out,fieldnames=list(rows[0]),lineterminator='\n');w.writeheader();w.writerows(rows);return out.getvalue().encode()

def make(data):
    rows,src=inputs();a=old();need(set(data)=={(m,k) for k in src for m in MODES},'missing key');pairs=[];base={r['acir_sha']for r in rows if r['acir_sha']};prior={r['acir_sha']for r in rows if r['acir_sha']and r['id']not in src};native=defaultdict(list);std=set()
    for r in rows:
        k=r['id'];r['path']='RND-017.zip!RND-017/'+r['path']
        if k not in src:
            r['artifact_path']='RND-017.zip!RND-017/'+r['artifact_path'];continue
        rec=dict(id=k,origin=r['origin'],source_sha=r['source_sha'],previous=r['acir_state']);ok={}
        for m,args in MODES.items():
            z=data[m,k];art=z['artifact'];status=state(z['rc'],art)
            need((z['mode'],z['args'],z['id'],z['source'])==(m,args,k,sha(src[k])),k);need(status in ('built','rejected')and (z['rc'],art is None) in ((1,True),(0,False)),(m,k,status))
            if status=='built':ok[m]=art
            rec[m]=status;rec[m+'_sha']=sha(raw(art)) if art else '';rec[m+'_constant']=int('warning: Return variable contains a constant value'in z['err'].splitlines());rec[m+'_warn']=sum(l.startswith('warning:')for l in z['err'].splitlines())
        rec['suggested_enums']=int('-Zenums'in data['standard',k]['err']);rec['same_bytes']=rec['same_abi']=''
        if len(ok)==2:
            x,y=ok.values();rec['same_bytes']=int(raw(x)==raw(y));rec['same_abi']=int(x['abi']==y['abi'])
        if r['acir_sha']:
            for mode,folder in [('standard','data/'+k[:2])]+([('enums','extra')]if k=='32_sample'else []):
                hist=json.loads(a[folder+'/compile.json']);z=data[mode,k];need(all(hist[n]==z[n]for n in ('rc','args','out','err')),k)
                if hist['rc']==0:need(z['artifact']==json.loads(a[folder+'/artifact.json'])and raw(z['artifact'])==a[folder+'/raw.bin']and rec[mode+'_sha']==r['acir_sha'],k)
        chosen=next(iter(ok),'');rec['chosen']=chosen;rec['parameters']='';r['standard_outcome']=rec['standard']
        if chosen:
            obj=ok[chosen];blob=raw(obj);h=sha(blob);native[h].append(k);rec['parameters']=len(obj['abi']['parameters']);r.update(acir_sha=h,acir_bytes=str(len(blob)),acir_state='standard'if chosen=='standard'else 'control_enums',artifact_path='runs/'+chosen+'/'+k+'.json#artifact')
            if chosen=='standard':std.add(h)
        else:r['acir_state']='no_build'
        pairs.append(rec)
    def counts(group):
        q=[p for p in pairs if not group or p['origin']==group];yes=[p for p in q if p['chosen']];both=[p for p in q if p['same_bytes']!=''];no=[p for p in q if not p['chosen']]
        return dict(texts=len(q),standard=sum(p['standard']=='built'for p in q),enums=sum(p['enums']=='built'for p in q),both=len(both),same_acir=sum(p['same_bytes']for p in both),same_abi=sum(p['same_abi']for p in both),only_enums=sum(p['chosen']=='enums'for p in q),neither=len(no),suggested=sum(p['suggested_enums']for p in q),still_rejected_with_hint=sum(p['suggested_enums']for p in no),no_args=sum(p['parameters']==0 for p in yes),with_args=sum(p['parameters']>0 for p in yes),constant_warning=sum(p[p['chosen']+'_constant']for p in yes),distinct=len({p[p['chosen']+'_sha']for p in yes}))
    stat=dict(groups={g or 'all':counts(g)for g in ('sample','sample_comptime','')},trials=len(data),duplicates=[ks for ks in native.values()if len(ks)>1],distinct_standard=len(std),overlap_authored=len(prior&native.keys()),new_distinct=len(native.keys()-base),previous_without=sum(p['previous']=='not_measured'for p in pairs),new_sources=sum(bool(p['chosen'])and p['previous']=='not_measured'for p in pairs),index=dict(texts=len(rows),with_artifact=sum(bool(r['acir_sha'])for r in rows),distinct=len(prior|native.keys()),standard_only=len(prior|std)))
    need({r['acir_sha']for r in rows if r['acir_sha']}==prior|native.keys(),'union')
    return {'index.csv':csvbytes(rows),'pairs.csv':csvbytes(pairs),'summary.json':dump(stat)}
if __name__=='__main__':
    for k,b in make(read()).items():
        if sys.argv[1:]==['freeze']:(D/k).open('xb').write(b)
        need((D/k).read_bytes()==b,k);print(k,sha(b))
    print(json.loads(b))
