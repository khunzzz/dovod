"""Minimal local provenance audit; only paths inside one pinned Git revision."""
import csv,json,subprocess as sp,sys
from collections import Counter
from joint import D,need,sha,unique,dump
REV='07222aff86b29406176c76355f8ace46a817212a'
PINS={'docs/research/results.json':'e129b38dd4bf2f55a37c4cf6dcc7079c251a98b35e14960e7bd6d888e6d637d9','corpus/realistic_manifest.tsv':'893ac2ced9eba318d5bdcc13a174c2c3e88dbae5713a52e721ac63c593b99b39','corpus/realistic_provenance.tsv':'a0f1139044ce13242c873bab3e7e2b7864aee4415c660042c013c9180723af90'}
def extract():
    raw={k:sp.check_output(['git','show',REV+':'+k],cwd=D)for k in PINS};need({k:sha(b)for k,b in raw.items()}==PINS)
    v=json.loads(raw['docs/research/results.json']);h=lambda k:sha(k.encode())
    def load(part):
        rows=list(csv.DictReader(raw['corpus/realistic_'+part+'.tsv'].decode().splitlines(),delimiter='\t'))
        need(len(rows)==40);return unique(rows,lambda r:r['case']+'_'+r['variant'])
    names=load('manifest');src=load('provenance');need(set(src)==set(names));rows=[]
    for k,a in names.items():
        b=src[k];need(all(b[field]==value for field,value in a.items()),'manifest vs provenance')
    sample=unique(v['realistic_sample'],lambda r:r['case']);need(set(sample)<=set(names));need(v['fixed_mode']=='all-params')
    for key,r in sorted(sample.items()):
        a=names[key];b=src[key];need(a['artifact'].split('/')[-1]==key and b['project']);need(r['error'] is None)
        rows.append(dict(name_sha=h(key),pair_sha=h(a['case']),tier=a['tier'],manifest_fixed=a['fixed'],manifest_targets=a['targets'],reported_fixed=v['fixed_mode'],observed_targets=r['targets'],outputs=r['outputs']['total'],internal=r['intermediates']['total'],result_schema=sorted(r),project_label_present=True))
    return dict(revision=REV,pins=PINS,units=rows,manifest_keys=sorted(h(k)for k in names),provenance_keys=sorted(h(k)for k in src),provenance_schema=sorted(next(iter(src.values()))),report_schema=sorted(v))
def collect():return json.loads((D/'origin.json').read_bytes())
def recount(doc):
    a=doc['units'];ks=doc['manifest_keys'];need(doc['revision']==REV and doc['pins']==PINS and len(ks)==len(set(ks))==40 and ks==doc['provenance_keys'])
    need(len(a)==6 and len({r['name_sha']for r in a})==6 and all(r['name_sha']in ks and r['project_label_present'] is True for r in a));need(sorted(Counter(r['pair_sha']for r in a).values())==[2,2,2]);need(all((r['manifest_fixed'],r['manifest_targets'],r['reported_fixed'])==('public','returns','all-params')for r in a))
    need(all((r['outputs'],r['internal'],r['observed_targets'])==(1,0,1)for r in a));need(not any(set(r['result_schema'])&{'acir_sha256','source_sha','project_revision','commit','bytecode','artifact_sha256'} for r in a))
    return dict(matched_names=len(a),paired_keys=len({r['pair_sha']for r in a}),manifest_mode_match=sum(r['manifest_fixed']==r['reported_fixed']for r in a),with_project_label=sum(r['project_label_present']for r in a),observed_targets=sum(r['observed_targets'] for r in a),confirmed_projects=None,eligible_for_pool=False)
if __name__=='__main__':
    if sys.argv[1:]==['freeze']:(D/'origin.json').open('xb').write(dump(extract()))
    if sys.argv[1:]==['source']:need(dump(extract())==(D/'origin.json').read_bytes())
    print(recount(collect()))
