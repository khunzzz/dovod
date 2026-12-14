"""Replay stored algebra and counts offline. Does not execute compiled programs."""
import gzip,base64,sys,json,csv,io,hashlib,statistics,collections,itertools,math
from pathlib import Path
import study as s
from run_study import count,digest,NARGO,VM,VERSION
if not __debug__:raise RuntimeError('Use Python without -O')
D=Path(__file__).resolve().parent

def load(root=D/'evidence/native'):
    env=json.loads((root/'environment.json').read_bytes());assert env['mission']==digest((D/'MISSION.md').read_bytes()) and (env['compiler'],env['vm'],env['version'])==(NARGO,VM,VERSION)
    rows=[json.loads(f.read_bytes()) for f in sorted(root.glob('I*.json'))];return rows

def identity(row):
    # Expand both products directly as sums of monomials x^i z^j over F_p.
    terms=collections.Counter()
    for i,v in enumerate(row['f']):terms[0,i]+=v
    for i,v in enumerate(row['h']):terms[i,0]-=v
    for name,poly in [('A','M'),('Q','P')]:
        for i,j,a in row[name]:
            assert i>=0 and j>=0
            for k,b in enumerate(row[poly]):terms[i,j+k]-=a*b
            if name=='Q':terms[i+1,j]+=a
    assert all(t%s.p==0 for t in terms.values())

def validate(rows):
    keys=list(s.design());assert len(rows)==len(keys)==60
    actual={r['id']:r for r in rows};assert len(actual)==60
    for key in keys:
        row=s.prepare(*key);sources=row.pop('sources');assert row['id'] in actual
        t=actual[row['id']];assert t['status']=='ok' and all(row[k]==t[k] for k in row);identity(t)
        assert t['h']==t['ordinary'];obs=t['observations'];n=len(t['M'])-1
        assert len(obs)==len({a['z'] for a in obs})==n
        assert len({a['x'] for a in obs})==len(t['B'])-1
        for a in obs:
            x,z=a['x'],a['z'];assert 0<=z<s.p and z*z%s.p==x
            assert pow(z,n,s.p)==z
            assert (pow(x,key[1],s.p)==z if key[0]=='I' else pow(x,key[1],s.p)*z%s.p==z)
            y=s.direct(*key[2:],z);assert all(a[k]==y for k in ('ref','A','B','C')) and y==s.evaluate(t['h'],x)
        vs=t['variants'];assert sorted(vs)==list('ABC')
        for k,v in vs.items():
            assert v['source']==sources[k] and digest(sources[k].encode())==v['nr_sha256']
            assert count(v['info'])==v['ops']==sum(x.startswith('ASSERT ') for x in v['acir'].splitlines())
            assert v['abi']==vs['A']['abi']
            try:raw=gzip.decompress(base64.b64decode(v['bytecode'],validate=True))
            except Exception as e:raise ValueError('bad bytecode encoding') from e
            assert v['size']==len(raw) and digest(raw)==v['acir_sha256']
        if row['h']==row['even']:assert vs['B']['acir_sha256']==vs['C']['acir_sha256']

def aggregate(rows):
    def seq(k,measure='ops'):return [t['variants'][k][measure] for t in rows]
    r=dict(n=len(rows),executions=3*sum(len(t['observations']) for t in rows),ops={k:sum(seq(k)) for k in 'ABC'},raw_bytes={k:sum(seq(k,'size')) for k in 'ABC'},identical_B_C=sum(t['even']==t['h'] for t in rows))
    for k in 'AB':
        delta=[a-c for a,c in zip(seq(k),seq('C'))];r[k+'_to_C']=dict(lower=sum(x>0 for x in delta),equal=delta.count(0),higher=sum(x<0 for x in delta),median_saving=statistics.median(delta),min_saving=min(delta),max_saving=max(delta),sum_saving=sum(delta),percent_of_total_saved=round(100*sum(delta)/sum(seq(k)),2))
    return r

def table(rows):
    groups={'all':rows,'holdout':[t for t in rows if t['holdout']],'development':[t for t in rows if not t['holdout']]}
    for f in ('group','family','j'):
        for v in sorted({r[f] for r in rows}):groups[str(v)]=[t for t in rows if t[f]==v]
    return {name:aggregate(group) for name,group in groups.items()}

def summary(rows):
    f=io.StringIO();w=csv.writer(f,lineterminator='\n');w.writerow(['id','group','a','family','j','holdout','points','cost','h_degree','A','B','C','A_minus_C','B_minus_C','bytes_A','bytes_B','bytes_C'])
    for r in rows:
        vs=r['variants'];a,b,c=[vs[k]['ops'] for k in 'ABC'];w.writerow([r[k] for k in ('id','group','a','family','j','holdout')]+[len(r['observations']),r['cost'],len(r['h'])-1,a,b,c,a-c,b-c]+[vs[k]['size'] for k in 'ABC'])
    return {'results.csv':f.getvalue(),'summary.json':json.dumps(table(rows),indent=2,sort_keys=True)+'\n'}
if __name__=='__main__':
    rows=load();validate(rows);out=summary(rows)
    for k,t in out.items():
        target=D/'evidence'/k
        if sys.argv[1:]==['--init']:
            with target.open('x',encoding='utf8') as f:f.write(t)
        else:assert target.read_text()==t,k
    if (D/'SHA256SUMS').is_file():
        for line in (D/'SHA256SUMS').read_text().splitlines():
            h,name=line.split('  ',1);assert digest((D/name).read_bytes())==h,name
    for group in ('all','I','II','holdout','mono','sym'):print(group,table(rows)[group])
