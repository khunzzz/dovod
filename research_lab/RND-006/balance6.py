"""Post-measurement descriptive accounting, not a new decision rule."""
from statistics import mean,median as med
from itertools import product
from pathlib import Path
import json,csv
import summary6 as s

def recount():
    b=s.packets();p=[];ef=[];lat=[];st=[];lookup={(r['phase'],r['cpus'],r['series'],r['block'],r['mode']):r for r in b['batches']}
    jobs={r['index']:r['jobs'] for i in range(3) for r in s.rows(f'series-{i}/rows.jsonl')}
    for r in b['pairs']:
        ph,n,j,k=(r[t] for t in ('phase','cpus','series','block'))
        x,y=[lookup[ph,n,j,k,m] for m in ('direct','two')]
        u=x['check_union_ns']-y['check_union_ns'];e=y['wall_ns']-y['check_union_ns']-(x['wall_ns']-x['check_union_ns'])
        o=y['check_overlap_ns'];i=y['check_work_ns']-x['check_work_ns'];assert x['check_overlap_ns']==0 and o-i==u and u-e==r['delta_ns']
        p.append(dict(phase=ph,cpus=n,series=j,block=k,overlap=o,inflation=i,union_gain=u,extra=e,delta=r['delta_ns'],cpu_ratio=y['cpu_partial_ns']/y['wall_ns'],gap=y['finish_gap_ns']))
        for a,c in zip(jobs[x['index']],jobs[y['index']],strict=True):
            assert a['key']==c['key'];lat.append(dict(phase=ph,cpus=n,series=j,block=k,key=a['key'],check_ratio=a['check_ns']/c['check_ns'],cpu_ratio=a['cpu_ns']/c['cpu_ns'],service_ratio=(a['end']-a['start'])/(c['end']-c['start'])))
    for ph,n in product(('cold','warm'),(1,2)):
        v=[r for r in p if r['phase']==ph and r['cpus']==n];l=[r for r in lat if r['phase']==ph and r['cpus']==n]
        z=dict(phase=ph,cpus=n,count=len(v),calls=len(l),cpu_ratio=med(r['cpu_ratio'] for r in v),gap=med(r['gap'] for r in v))
        for t in ('overlap','inflation','union_gain','extra','delta'):z[t]=mean(r[t] for r in v)
        for t in ('check_ratio','service_ratio'):z[t]=med(r[t] for r in l);z[t+'_wins']=sum(r[t]>1 for r in l)
        ef.append(z)
    ts=s.load(s.D/'data/tasks.json')['structure'];truth=s.load(s.D/'data/truth.json');m=s.structure(ts,truth)['matches']
    for law,sz in product(('line','square','sum'),(5,6)):
        v=[r for r in m if r['law']==law and r['n']==sz]
        z=dict(law=law,n=sz,pairs=len(v),path_first=sum(r['path_first'] for r in v))
        for t in ('check','total'):
            a=[r[t+'_ratio'] for r in v];z[t]=med(a);z[t+'_min']=min(a);z[t+'_max']=max(a);z[t+'_above']=sum(x>1 for x in a)
        st.append(z)
    return dict(pairs=p,effects=ef,latency=lat,structure=st)

def export(folder):
    folder.mkdir(exist_ok=False)
    for k,v in recount().items():
        with (folder/(k+'.csv')).open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=v[0].keys(),lineterminator='\n');w.writeheader();w.writerows(v)
if __name__=='__main__':
    import sys
    export(Path(sys.argv[1]))
