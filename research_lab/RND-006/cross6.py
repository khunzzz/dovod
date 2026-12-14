"""Keyed comparison of the blind-to-aggregates reviewer against saved tables."""
import csv,json,math
from pathlib import Path
from collections import Counter
D=Path(__file__).resolve().parent
if not __debug__:raise RuntimeError('Assertions required')
def get(k):return json.loads((D/k).read_bytes())
def rows(k):
    with (D/'results'/f'{k}.csv').open() as f:return list(csv.DictReader(f))
def compare(r=None):
    if r is None:r=get('reviews/R3_check.json')
    assert r['admission']==get('results/admission.json')['status']=='invalid' and r['confirmatory_H1'] is None
    assert r['H1']['descriptive_only'] and r['H1']['bootstrap']['interval']==get('results/descriptive.json')['interval']
    by={'cold2':r['H1'],**r['H2']['other_cells']};pairs=rows('pairs');cells=rows('cells');g=rows('slices');w=get('results/disagreements.json')
    for t in get('results/conditions.json'):
        z=by[t['phase']+str(t['cpus'])]
        for k in ['median','series','delta_ns','wins','ties','one_direct','two_one']:assert t[k]==z[k],k
        assert t['leave_one_out']==z['leave_out'] and t['order']==[z['strata'][i]['p50'] for i in ('direct_first','two_first')]
    for a in pairs:
        k=a['phase']+a['cpus'];b,=[i for i in by[k]['pairs'] if (i['block'],i['series'])==(int(a['block']),int(a['series']))]
        for col in ('direct_ns','one_ns','two_ns','delta_ns','two_one','one_direct','direct_two'):assert float(a[col])==b['r' if col=='direct_two' else col]
    for a in cells:
        b=r['packet']['cells'][a['phase']+a['cpus']+'.'+a['mode']]
        assert float(a['wall_ns'])==b['wall_ns']['p50'] and float(a['p95_ns'])==b['wall_ns']['p95']
        assert math.isclose(float(a['throughput']),b['per_second'],rel_tol=1e-14)
        assert int(a['by_check'])==b['by_check_2s'] and int(a['by_verified'])==b['by_60s']
        for k,v in b['batch_ns'].items():assert float(a[k+'_ns'])==v['p50']
        for k in ('p50','p95'):assert float(a['check_'+k+'_ns'])==b['task_ns']['check'][k]
        assert float(a['cpu_partial_ns'])==b['partial_cpu_ns']['p50']
    for a in rows('scaling'):
        b=r['H3'][a['phase']];idx=0 if not a['series'] else int(a['series'])+1
        for k,l in [('ratio_ratio','r2/r1'),('two_1_2','two1/two2'),('direct_1_2','direct1/direct2')]:assert float(a[k])==b[l][idx]
    for a in g:
        b=r['H4']['groups']['.'.join(a[k] for k in ('p','n','law','status'))]
        for name in ('check','total'):
            y=b[name+'_ns'];assert float(a[name+'_median'])==y['median'] and int(a[name+'_above'])==y['gt1'] and int(a[name+'_below'])==y['lt1']
            assert [float(a[name+'_'+k]) for k in ('min','max')]==y['range']
    h=r['H5'];pairs5=rows('algorithm_pairs');assert len(pairs5)==216
    for k in ('all','line','square','sum','gb_first','split_first'):
        c=Counter(a['gb']+'/'+a['split'] for a in pairs5 if k in ('all',a['law'],a['first']+'_first'))
        assert c==Counter(h['gb_split'][k]),k
    assert len(w)==len(h['wrong'])
    for a in w:
        b,=[i for i in h['wrong'] if i['index']==a['index']]
        assert all(a[k]==b[k] for k in ('key','id','reported','count','witness')) and a['witness_residues']==b['residuals'] and a['expected']==b['actual']
    return len(pairs),len(cells),len(g),len(w)
if __name__=='__main__':print(compare())
