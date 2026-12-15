"""Read-only inventory of archived text. No compiler, evaluation, or target execution."""
from pathlib import Path
from collections import Counter,defaultdict
import hashlib,json,re
D=Path(__file__).resolve().parent
PRINT=('sample','sample_comptime')
PLAN='d612f70e07412891b01715c99f1847eb25961ef6fe2d42ebbd68082d29a3e14e'
REV='9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
TREE='57383c0a0fe1af539b118f32b1fc0787cfa6c43e'
LOCK='2dfe7ffd55d7092fe6b0bdc834d131cb263e28a8720f017001b2988a07b19c5f'
SRC={'sample':'726b368b97565fb72dfdce8e2a3c250e4675c5aef04dd8003387e4ae0235ed5f','sample_comptime':'c08ab2566d19f7be331d6415593b31651e52fb2a9db1105f89bb6d0ccc1af0c4'}
def sha(b):return hashlib.sha256(b).hexdigest()
def need(b,tag='invalid record'):
    if not b:raise ValueError(tag)
def encode(d):return (json.dumps(d,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()
def schedule():return [(i,a) for i in range(1,33) for a in (PRINT if i%2 else PRINT[::-1])]
def status(code,data):
    if code is None:return 'timeout'
    if code:return 'error'
    if not data.strip():return 'empty'
    try:txt=data.decode('utf8')
    except UnicodeDecodeError:return 'encoding'
    if '\0' in txt:return 'nul'
    if not re.search(r'\bfn\s+main\b',txt):return 'no_main'
    return 'text'
def shape(data):
    """Post hoc text indicator, not a parser or ABI decision."""
    found=list(re.finditer(rb'\bfn\s+main\s*\(',data))
    if len(found)!=1:return 'uncertain'
    rest=data[found[0].end():].lstrip()
    if not rest or b')' not in rest:return 'uncertain'
    return 'empty' if rest.startswith(b')') else 'nonempty'

def partition(entries):
    counts=Counter();seen=defaultdict(set);sources=defaultdict(set)
    for origin,h in entries:
        counts[origin]+=1;seen[h].add(origin);sources[origin].add(h)
    n=sum(counts.values())
    return dict(total=n,unique=len(seen),duplicates=n-len(seen),shared=sum(len(s)>1 for s in seen.values()),by_origin={k:dict(records=counts[k],unique=len(v)) for k,v in sources.items()})

def check(root):
    meta=json.loads((root/'build.json').read_bytes())
    need(meta['revision']==REV and meta['tree']==TREE and meta['lock']==LOCK and meta['examples']==SRC and meta['clean'] is True,'upstream')
    need(meta['schedule']==[list(t)for t in schedule()] and meta['plan']==PLAN==sha((D/'PLAN.md').read_bytes()),'plan')
    need(set(meta['binary'])==set(PRINT) and all(re.fullmatch('[0-9a-f]{64}',v)for v in meta['binary'].values()),'binaries')
    lines=(root/'attempts.jsonl').read_bytes().splitlines();need(len(lines)==len(schedule()),'attempts')
    names=set();records=[];stats=defaultdict(Counter)
    for i,((block,producer),line) in enumerate(zip(schedule(),lines,strict=True),1):
        t=json.loads(line);file=f'{i:02d}_{producer}';names.update([file+'.txt',file+'.err']);out=(root/'raw'/(file+'.txt')).read_bytes();err=(root/'raw'/(file+'.err')).read_bytes();rc=t['rc']
        need(type(rc) is int or rc is None,'return code');code=status(rc,out)
        need(t==dict(block=block,position=i,producer=producer,rc=rc,status=code,binary=meta['binary'][producer],stdout=sha(out),stderr=sha(err),length=len(out),error_bytes=len(err)),file)
        stats[producer][code]+=1;stats[producer]['stderr_present']+=int(bool(err))
        if code=='text':records.append(dict(id=file,origin=producer,source_sha=sha(out),source_bytes=len(out),path='official/raw/'+file+'.txt',acir_sha=None,acir_bytes=None,acir_state='not_measured'))
    need({f.name for f in (root/'raw').iterdir()}==names,'files')
    return records,dict(planned=len(lines),outcomes=stats,accepted=partition((r['origin'],r['source_sha'])for r in records),bytes=sum(int(str(r['source_bytes']))for r in records))
