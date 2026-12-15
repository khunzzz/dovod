"""Replay positive RND-007 observations, no access to network, compiler, repo or solver."""
from pathlib import Path
import hashlib,json,os,re,subprocess as sp,sys,zipfile
D=Path(__file__).resolve().parent
if not __debug__:raise RuntimeError('do not disable assertions')

def require(v,why):
    if not v:raise ValueError(why)

def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest()

def inventory():
    files={p.relative_to(D).as_posix():p for p in D.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p!=D/'SHA256SUMS'}
    lines=(D/'SHA256SUMS').read_text().splitlines();s={}
    for l in lines:
        h,k=l.split('  ',1);require(k not in s and re.fullmatch('[a-f0-9]{64}',h),k);s[k]=h
    require(set(s)==set(files),'inventory mismatch')
    for k,p in files.items():
        require(not p.is_symlink() and digest(p)==s[k],k)
        if p.suffix=='.md':
            t=p.read_text();require('\\operatorname{' not in t and '\\tag{' not in t,k+' unsupported macro')
            for rel in re.findall(r'\]\(([^)\n]+)\)',t):
                if rel.startswith(('http:','https:','#')):continue
                target=(p.parent/rel.split('#')[0]).resolve();require(target.is_relative_to(D) and target.exists(),k+' '+rel)
    print('Hashes, links and inventory:',len(s))

def sub(folder,*args):
    cp=sp.run([sys.executable,'-E','-s','-B',*args],cwd=folder,timeout=180,capture_output=True,text=True,env={k:v for k,v in os.environ.items() if k not in ['NARGO','PYTHONPATH','PYTHONOPTIMIZE','CARGO_HOME']})
    if cp.returncode:raise RuntimeError((cp.stdout+'\n'+cp.stderr)[-1800:])
    return cp.stdout

def main():
    inventory()
    for archive,pin in [('math-input.zip','facdd25cd4a9ab1cac7a018e917827b71e72cac7a22821d91c4b75b71e1be624'),('compiler-original.zip','1ee9938570a0c807d3f6ebdd304e1ae1f9e35344f67218869878fd5226881161')]:
        p=D/'review'/archive;require(digest(p)==pin,archive)
        with zipfile.ZipFile(p) as z:
            require(z.testzip() is None and len(z.namelist())==len(set(z.namelist())),archive)
            require(all(not Path(x).is_absolute() and '..' not in Path(x).parts for x in z.namelist()),archive)
            if archive.startswith('compiler'):
                require({x for x in z.namelist() if z.read(x)!=(D/'compiler'/x).read_bytes()}=={'series/REPORT.md','series/SHA256SUMS'},'compiler original')
    require(sub(D,'review/math/check.py')==(D/'review/math/output.txt').read_text(),'independent math')
    require('negative control rejected' in sub(D,'review/timing/recount.py','review/math-input.zip'),'independent timing')
    paired=sub(D,'review/paired/recount.py',str(D))
    require(paired.encode('utf-8')==(D/'review/paired/output.txt').read_bytes(),'paired review')
    require(re.findall(r'значения: (\d+) OK',paired)==['23','171'],'paired counts')
    print('Math, single-batch and paired review replay OK: 194 values across two summaries')
    for name in ['nodes','degree','uniform','control']:
        result=json.loads(sub(D,name+'.py'));require(result==json.loads((D/'results'/(name+'.json')).read_bytes()),name)
        print(name,'OK')
    sub(D,'speed.py','replay','results/timing');sub(D,'stream.py','replay','results/stream')
    sub(D/'compiler','verify.py');sub(D/'parameters','pairs.py','check','series')
    sub(D/'positive','closed.py','check','series')
    sub(D/'positive','waiting.py','check','wait_series')
    print(sub(D,'joint.py').strip())
    require(json.loads(sub(D/'positive','cost.py'))==json.loads((D/'positive/cost.json').read_bytes()),'time identity')
    hist=json.loads((D/'history/sample.json').read_bytes())
    require(hist['fixed']=='all-params' and len(hist['rows'])==6 and all(x['targets']==x['outputs']['verified']==1 and x['intermediates']['checked']==0 for x in hist['rows']),'sample')
    counts=json.loads((D/'history/corpus_counts.json').read_bytes())['files']
    require([counts[k]['modes'] for k in ('manifest.tsv','realistic_manifest.tsv','compiler_regression_manifest.tsv')]==[{'public/returns':40},{'public/returns':40},{'public/returns':1}],'historical modes')
    print('Four timing series, closed CLI comparison, compiler, archive and parameters OK')
    total=0
    for path,modules in [(D,['test_nodes','test_identity','test_control','test_degree','test_uniform','test_speed','test_stream','test_joint']),(D/'compiler',['test_replay','test_layout']),(D/'parameters',['test_pairs']),(D/'positive',['test_closed','test_cost','test_wait'])]:
        proc=sp.run([sys.executable,'-E','-s','-B','-m','unittest',*modules],cwd=path,capture_output=True,text=True,timeout=120)
        require(proc.returncode==0,proc.stderr[-900:]);n=re.search(r'Ran (\d+) tests',proc.stderr)
        if not n or 'skipped=' in proc.stderr:raise ValueError('test count')
        total+=int(n[1])
    print('Tests:',total)
    print('OFFLINE REPLAY OK. Recomputed recorded values, not wall times or compiler execution.')
if __name__=='__main__':main()
