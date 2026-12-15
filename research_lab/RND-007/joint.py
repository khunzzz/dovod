"""Join archived positive controls at program and coordinate levels. No analyzer execution."""
import base64,csv,gzip,hashlib,io,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
CC=ROOT/'compiler/series'
def require(ok):
    if not ok:raise ValueError('inconsistent positive control records')
def sha(b):return hashlib.sha256(b).hexdigest()
def load():
    raw=(ROOT/'positive/series/raw.jsonl.gz').read_bytes()
    require(sha(raw)=='94a37781f98f61fd11c7bec4795291c1062b6bf20b2cdbad1f37d10924685e9a')
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:initial=json.loads(next(f))
    require(initial['job']==[2,-2,1]);reports=[]
    for item in initial['rows']:
        v=json.loads(item['out']);require(item['rc']==0 and not item['err'] and v['artifact']==item['key']+'.json');reports.append(v)
    return json.loads((CC/'results.json').read_bytes())['rows'],json.loads((ROOT/'results/control.json').read_bytes())['rows'],reports

def reconcile(compiler,truth,reports):
    raw=(CC/'selection.json').read_bytes();require(sha(raw)=='94d0e5f926144a9d777f1b160fdce9db06f8530cc13c078b5d99e3264c195f5f')
    source=json.loads(raw)['cases'];nargo=json.loads((CC/'run.json').read_bytes())['sha256']
    require(nargo=='4cf503b44c53438b64cd64f23e3e2ad77869388bb1047c818c4c916b61827c05')
    def index(rows,f):
        a={f(r):r for r in rows};require(set(a)==set(source) and len(a)==len(rows)==60);return a
    cs=index(compiler,lambda r:r['id']);ts=index(truth,lambda r:r['id']);rs=index(reports,lambda r:r['programs'][0]['name'])
    records=[];targets=[];groups={}
    for k in sorted(source):
        c,t,v=cs[k],ts[k],rs[k];a=source[k]['A'];h=sha(gzip.decompress(base64.b64decode(a['bytecode'],validate=True)))
        require(h==c['ref']==t['acir']==a['acir_sha256'] and c['matched'] is True and c['holdout']==t['holdout']==source[k]['holdout'])
        require(c['ops']==t['ops']==a['ops'] and c['warning_count']==c['headers']==len(c['diagnostics'])==0)
        require(all(c['details'][name]['acir_sha256']==h and c['details'][name]['rc']==0 for name in ['compile','info']))
        require(v['target_mode']=='all' and v['fixed_mode']=='all-params' and v['artifact']==k+'.json');p,=v['programs'];r,=p['circuits']
        expected={i:('output' if op=='return' else 'intermediate') for op,i,_ in t['steps'] if op in ('return','define')}
        require(r['fixed_witnesses']==list(range(len(a['abi']['parameters']))) and len(r['targets'])==len(expected)==1+t['intermediates'])
        require(v['summary']['verified']==v['summary']['targets']==len(expected) and t['points']>0)
        require({q['witness_index']:q['category'] for q in r['targets']}==expected)
        group=groups.setdefault(h,(k,t['holdout']));require(group[1]==t['holdout']);rep=group[0]==k
        common=dict(id=k,holdout=int(t['holdout']),representative=int(rep),first_id=group[0],acir_sha256=h)
        for q in sorted(r['targets'],key=lambda x:x['witness_index']):
            require(q['status']=='verified' and q['decided_by']=='linear_propagation')
            targets.append(dict(**common,witness=q['witness_index'],role=expected[q['witness_index']],reference='unique_on_domain',status=q['status'],decided_by=q['decided_by']))
        records.append(dict(**common,source_sha256=a['nr_sha256'],nargo_sha256=nargo,ops=t['ops'],warning_count=c['warning_count'],points=t['points'],outputs=t['returns'],internal=t['intermediates'],verified=v['summary']['verified'],unanswered=len(expected)-v['summary']['verified']))
    return records,targets

def csvbytes(rows):
    buff=io.StringIO();w=csv.DictWriter(buff,fieldnames=list(rows[0]),lineterminator='\n');w.writeheader();w.writerows(rows);return buff.getvalue().encode()
if __name__=='__main__':
    programs,coords=reconcile(*load());require(sys.argv[1:] in ([],['--create']))
    for stem,a in [('programs',programs),('coordinates',coords)]:
        f=ROOT/'results'/(stem+'.csv');b=csvbytes(a)
        if sys.argv[1:]:f.open('xb').write(b)
        require(f.read_bytes()==b);print(stem,len(a),sum(q['representative'] for q in a),sha(b))
