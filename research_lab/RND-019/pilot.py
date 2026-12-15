"""Retrospective group denominators only; never call an analysis tool."""
from joint import D,dump,sha,unique,need
from eligibility import REV,PINS
from collections import Counter
import csv,json,subprocess as sp,sys
labels='bb522c85c9135101f24b5f3f06c50e57dc7e1a2b30685036669b3112cc6d4287'
results=PINS['docs/research/results.json']
roles=['outputs','intermediates']
def extract():
    def fetch(k,pin):
        raw=sp.check_output(['git','show',REV+':docs/research/'+k],cwd=D);need(sha(raw)==pin,k);return raw
    a=unique(list(csv.DictReader(fetch('labels.tsv',labels).decode().splitlines(),delimiter='\t')),lambda s:s['case']);q=json.loads(fetch('results.json',results));b=unique(q['cases'],lambda s:s['case']);need(set(a)==set(b) and len(a)==9);rows=[]
    for k,x in sorted(a.items()):
        y=b[k];s=y['static'];need(y['satisfiable']==x['satisfiable'] and s['error'] is None and all(y['expected_'+j]==x[j]for j in roles+['classification']))
        entry=dict(key=sha(k.encode()),feasible=x['satisfiable'],report_fields=sorted(s),case_fields=sorted(y))
        for j in roles:entry[j]=dict(label=x[j],observed=s[j]['status'],checked=s[j]['checked'],total=s[j]['total'],unresolved=s[j]['unresolved'])
        rows.append(entry)
    return dict(revision=REV,labels=labels,results=results,fields=sorted(q),fixed=q['fixed_mode'],rows=rows)
def read():return json.loads((D/'pilot.json').read_bytes())
def count(doc):
    rows=doc['rows'];need(doc['fixed']=='all-params' and doc['revision']==REV and doc['labels']==labels and doc['results']==results and len(rows)==len({r['key']for r in rows})==9)
    out:dict[str,object]=dict(programs=len(rows),paired_accuracy=None)
    for j in roles:
        c=Counter()
        for r in rows:
            need(r['feasible']in ('yes','no') and not any('warning' in s or 'diagnostic' in s for s in r['report_fields']+r['case_fields']+doc['fields']))
            x=r[j];need(x['label']in ('deterministic','nondeterministic','not_applicable') and x['checked']==x['total'] and x['unresolved']==0)
            if x['label']=='not_applicable':need(x['total']==0);c['absent']+=1;continue
            need(x['total']==1)
            if r['feasible']=='no':c['infeasible']+=1;continue
            c['applicable_satisfiable']+=1;c[x['label']]+=1;c['match']+=int(x['label']==x['observed'])
        need(c['absent']+c['infeasible']+c['applicable_satisfiable']==9);out[j]={k:c[k] for k in ('absent','infeasible','applicable_satisfiable','deterministic','nondeterministic','match')}
    return out
if __name__=='__main__':
    if sys.argv[1:]==['freeze']:(D/'pilot.json').open('xb').write(dump(extract()));(D/'pilot_counts.json').open('xb').write(dump(count(read())))
    if sys.argv[1:]==['source']:need(dump(extract())==(D/'pilot.json').read_bytes())
    print(count(read()))
