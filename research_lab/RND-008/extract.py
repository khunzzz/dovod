"""Local Git and the archived positive controls only. No build or analyzer calls."""
import base64,gzip,json,hashlib,subprocess,sys,re,os
from pathlib import Path
D=Path(__file__).resolve().parent
R=D.parents[1]
HEAD='89f04d72cfa797fa25bc0e5a8565bbac09edf0a4'
TREE='fdf18e5b0211fa5c709ad2651745372760433642'
B='research_lab/RND-004/evidence/native'
DATE='2026-06-23T21:01:41+03:00'

def require(v):
    if not v:raise ValueError('unexpected source')
def sha(b):return hashlib.sha256(b).hexdigest()
def git(*a):return subprocess.check_output(['git','--no-optional-locks',*a],cwd=R,env=dict(os.environ,GIT_NO_LAZY_FETCH='1',GIT_ALLOW_PROTOCOL='',GIT_NO_REPLACE_OBJECTS='1'))
def g(*a):return git(*a).decode().strip()
def snapshot(r):
    files=set(g('ls-tree','-r','--name-only',r,'src').splitlines())
    blob={};src={}
    for p in sorted(files & {'src/targets.rs','src/translate.rs','src/translate/soundness_tests.rs','src/debug_info.rs','src/translate/determinism.rs','src/translate/memory.rs','src/scan.rs','src/translate/quadratic.rs'}):
        body=git('show',r+':'+p);src[p]=body.decode().splitlines();blob[p]=hashlib.sha1(b'blob %d\0'%len(body)+body).hexdigest()
    markers={}
    def hit(label,p,regex):
        matches=[n for n,l in enumerate(src.get(p,[]),1) if re.search(regex,l)]
        if matches:markers[label]=[p,matches[0]]
    trans='src/translate.rs';targs='src/targets.rs'
    for label,expr in [('assert',r'Opcode::AssertZero\(expression\) => \{'),('and',r'BlackBoxFuncCall::AND \{'),('xor',r'BlackBoxFuncCall::XOR \{'),('range',r'BlackBoxFuncCall::RANGE \{'),('memory',r'Opcode::MemoryOp .*=> match memory_constraint_group\('),('abstraction',r'=> match determinism_constraint_group\('),('call',r'let callee_proved = deterministic_calls.contains'),('initialization',r'Opcode::MemoryInit \{ block_id, init, \.\. \} => \{')]:hit(label,trans,expr)
    for label,expr in [('return_data','block_type: BlockType::ReturnData'),('internal','TargetMode::Intermediates \\| TargetMode::All'),('old_hints',r'if matches!\(mode, TargetMode::BrilligOutputs \| TargetMode::All\)'),('returns',r'if matches!\(mode, TargetMode::Returns \| TargetMode::All\)')]:hit(label,targs,expr)
    hit('abi','src/debug_info.rs',r'fn parameter_name\(')
    hit('quadratic','src/scan.rs',r'if args.quadratic_proof \{')
    hit('call_outputs','src/scan.rs',r'deterministic_calls.insert\(')
    hit('allowlist','src/translate/determinism.rs',r'fn is_functional_black_box\(')
    tc='src/translate/soundness_tests.rs' if 'src/translate/soundness_tests.rs' in files else trans
    for key in ['linear_assert_zero','nonlinear_assert_zero','range','bitwise_and','bitwise_xor','memory_read','memory_write']:
        hit('test_'+key,tc,r'^\s*fn '+key+r'_solution_set_matches_acir')
    return dict(rev=r,committed=g('show','-s','--format=%cI',r),blobs=blob,lines=markers)

def extract():
    require(g('rev-parse',HEAD+':'+B)==TREE)
    roots=g('rev-list','--first-parent','--reverse','--before='+DATE,HEAD).splitlines()
    extra=[g('rev-parse',r) for r in ['2aa73235337fceb971b36e98eb57be6274736c5d','07222aff86b29406176c76355f8ace46a817212a','7b03c75c0448a19fcaa9a336c3c403674b8103e0',HEAD]]
    hist=[snapshot(h) for h in roots+extra];records=[];reports=[]
    for name in g('ls-tree','--name-only',TREE).splitlines():
        if name=='environment.json':continue
        b=git('show',HEAD+':'+B+'/'+name);d=json.loads(b);k=d['id'];require(name==k+'.json' and d['status']=='ok' and set(d['variants'])==set('ABC'))
        require(d['observations'] and all(z['A']==z['B']==z['C']==z['ref'] for z in d['observations']))
        for v,a in d['variants'].items():
            raw=gzip.decompress(base64.b64decode(a['bytecode'],validate=True));require(sha(raw)==a['acir_sha256'] and sha(a['source'].encode())==a['nr_sha256'])
            require(raw.count(b'AssertZero')==a['ops'])
            records.append(dict(id=k,variant=v,holdout=d['holdout'],ops=a['ops'],text=a['acir'],raw_sha=sha(raw),source_sha=a['nr_sha256'],git_data_sha=sha(b),encoded=a['bytecode']))
    a=(D.parent/'RND-007/positive/series/raw.jsonl.gz').read_bytes();require(sha(a)=='94a37781f98f61fd11c7bec4795291c1062b6bf20b2cdbad1f37d10924685e9a')
    first=json.loads(gzip.decompress(a).splitlines()[0]);require(first['job']==[2,-2,1])
    for row in first['rows']:
        d=json.loads(row['out']);p,=d['programs'];c,=p['circuits'];require(row['rc']==0 and row['key']==p['name'] and d['fixed_mode']=='all-params' and d['target_mode']=='all')
        reports.append(dict(id=p['name'],fixed=c['fixed_witnesses'],out=c['return_values'],targets=[[t['witness_index'],t['category'],t['status']] for t in c['targets']]))
    return dict(base=HEAD,tree=TREE,cut=DATE,history=hist,before=roots,records=records,reports=reports,raw=sha(a))
if __name__=='__main__':
    data=extract();b=(json.dumps(data,sort_keys=True,indent=1)+'\n').encode();dest=D/'evidence.json'
    if sys.argv[1:]==['--freeze']:dest.open('xb').write(b)
    require(dest.read_bytes()==b);print('matched',sha(b),len(data['before']),len(data['records']),len(data['reports']))
