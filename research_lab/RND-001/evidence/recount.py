"""Recount stored results only. Does not load or run any project executable."""
from pathlib import Path
import csv, json, collections, statistics
D=Path(__file__).resolve().parents[3]/'docs/research'
L=list(csv.DictReader((D/'labels.tsv').open(encoding='utf-8'),delimiter='\t'))
J=json.loads((D/'results.json').read_text(encoding='utf-8'))
labels={t['case']:t for t in L}
rows={t['case']:t for t in J['cases']}
assert len(labels)==len(L)==len(rows)==len(J['cases']) and labels.keys()==rows.keys()
groups=['outputs','intermediates']
positive='output_nondeterminism'
for k,t in labels.items():
    row=rows[k]
    for f in groups+['classification','satisfiable','correct']:
        assert t[f]==row[('expected_' if f in groups+['classification'] else '')+f],(k,f)
    assert (t['outputs']!='not_applicable')==(t['dynamic_property']=='outputs')==('dynamic' in row)==('combined' in row)
    assert row['static']['error'] is None
    if 'dynamic' in row:
        comb=row['combined']
        assert all(r['error'] is None for r in (row['dynamic'],comb['dynamic'],comb['static']))
        assert comb['classification']==(positive if comb['dynamic'][positive] else comb['static']['classification'])
output=[k for k in labels if 'dynamic' in rows[k]]
solvable=[k for k in output if labels[k]['satisfiable']=='yes']
started=[k for k in output if rows[k]['dynamic']['executed']>0]
def metric(keys,m):
    c=dict.fromkeys(('tp','fp','fn','tn'),0)
    for k in keys:
        y=labels[k]['classification']==positive
        r=rows[k][m] if m!='half_static' else rows[k]['combined']['static']
        hit=r[positive] if m=='dynamic' else r['classification']==positive
        c[('t' if hit==y else 'f')+('p' if hit else 'n')]+=1
    result: dict[str, int | float | None] = dict(c)
    for key,other in [('precision','fp'),('recall','fn')]:
        den=c['tp']+c[other];result[key]=c['tp']/den if den else None
    return result
matches=[(labels[k][g],rows[k]['static'][g]['status']) for k in rows for g in groups]
sc=sum(labels[k]['classification']==r['static']['classification'] for k,r in rows.items())
cc=sum(labels[k]['classification']==rows[k]['combined']['classification'] for k in output)
computed={'static_group_status_accuracy':sum(a==b for a,b in matches)/len(matches),'static_classification_accuracy':sc/len(rows),'combined_classification_accuracy_on_output_models':cc/len(output),'static_output_detection':metric(rows,'static')}
for m in ['static','dynamic','combined']:computed[m+'_output_detection_on_output_models']=metric(output,m)
assert computed==J['metrics']
times=[r['static']['elapsed_secs'] for r in rows.values()]
res={'all_metrics_match':True,'n':len(rows),'static_matches':sc,'combined_matches':cc,'group_matches':sum(a==b for a,b in matches),'group_counts':collections.Counter(a for a,b in matches),'static_seconds_min_med_max':[min(times),statistics.median(times),max(times)],'static_classes':collections.Counter(t['classification'] for t in L),'changed_by_second_stage':[k for k in output if rows[k]['combined']['classification']!=rows[k]['combined']['static']['classification']],'no_execution':sorted(set(output)-set(started)),'not_applicable':sorted(set(labels)-set(output)),'subsets':{},'scale_summaries':J['scale_chain'],'other_models':[(r['case'],r['targets'],r['classification'],r['elapsed_secs']) for r in J['realistic_sample']]}
for s,keys in [('has_output',output),('has_output_sat',solvable),('dynamic_executed',started)]:
    res['subsets'][s]={'n':len(keys),'results':{m:metric(keys,m) for m in ['static','dynamic','half_static','combined']}}
res['illustrative_only_Clopper_Pearson_all_success_lower_95']={n:0.025**(1/n) for n in (2,9)}
print(json.dumps(res,indent=2,ensure_ascii=False))
