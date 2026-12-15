from pathlib import Path
import sys,hashlib,unittest,re,json,base64,gzip,csv,collections
D=Path(__file__).resolve().parent

def require(b,k):
    if not b:raise ValueError(k)

def manifest(d):
    expected={}
    for line in (d/'SHA256SUMS').read_text().splitlines():
        h,k=line.split('  ',1);require(re.fullmatch('[0-9a-f]{64}',h)and k not in expected,k);expected[k]=h
    names=set()
    for p in d.rglob('*'):
        require(not p.is_symlink(),p)
        if p.is_file() and p!=d/'SHA256SUMS':names.add(p.relative_to(d).as_posix())
    require(names and names==set(expected),sorted(names^set(expected)))
    for k,h in expected.items():require(hashlib.sha256((d/k).read_bytes()).hexdigest()==h,k)
    return len(names)

def by_bytes():
    # No imports from the producer or hash-based grouping implementation here.
    root=D/'official';files=sorted((root/'raw').glob('*.txt'));require(len(files)==64,'print count')
    prints={};bins={};entries={};h=lambda s:hashlib.sha256(s).hexdigest()
    journal=[json.loads(v)for v in (root/'attempts.jsonl').read_bytes().splitlines()]
    for ix,(p,log) in enumerate(zip(files,journal,strict=True)):
        n,producer=p.stem.split('_',1);blob=p.read_bytes();err=p.with_suffix('.err').read_bytes();slot=ix%4
        require(int(n)==ix+1 and producer==('sample' if slot in (0,3) else 'sample_comptime'),p)
        require(log['rc']==0 and log['position']==int(n) and not err and log['stdout']==h(blob) and b'fn main(' in blob,p)
        prints[p.stem]=blob;entries[p.stem]=(blob,None)
    package=json.loads((D/'archive.json').read_bytes());sources={}
    for item in package['rows']:
        k=item['id'];s=item['source'].encode();b=gzip.decompress(base64.b64decode(item['compressed'],validate=True));require(k not in entries,k)
        entries[k]=(s,b);sources[k]=s;bins[k]=b
    rows=list(csv.DictReader((D/'index.csv').read_text().splitlines()));require(len(entries)==len(rows)==len({q['id']for q in rows}),'key census')
    for r in rows:
        source,acir=entries[r['id']];require(h(source)==r['source_sha'] and len(source)==int(r['source_bytes']),r['id'])
        require((h(acir)==r['acir_sha'] and len(acir)==int(r['acir_bytes'])) if acir is not None else (r['acir_sha']==r['acir_bytes']=='' and r['acir_state']=='not_measured'),r['id'])
    stats=json.loads((D/'summary.json').read_bytes());hist=collections.Counter(collections.Counter(bins.values()).values());require({str(k):v for k,v in hist.items()}==stats['acir_group_sizes'],'distribution')
    counts=(len(prints),len(sources),len(set(prints.values())|set(sources.values())),len(set(bins.values())))
    require(counts==(stats['unmeasured'],stats['source_to_acir'],stats['texts']['unique'],stats['acir_by_series']['unique']),'totals')
    require(not set(prints.values())&set(sources.values()),'series overlap');return counts

def main():
    n=manifest(D);sys.path.insert(0,str(D));import report,linked,census
    require(sys.argv[1:] in ([],['--rust']),'usage: python3 -IB verify.py [--rust]')
    require((D/'links.json').read_bytes()==census.encode(linked.merged()),'links.json')
    log=json.loads((D/'official/log_index.json').read_bytes());meta=json.loads((D/'official/build.json').read_bytes())
    for idx,(k,m) in enumerate(zip(census.PRINT,log,strict=True)):
        b=(D/'official'/(k+'.log')).read_bytes()
        require(m['producer']==k and m['executable_sha']==meta['binary'][k] and m['example_sha']==meta['examples'][k] and m['raw']==meta['build_log_sha'][idx] and b.count(b'<NOIR>')==m['redactions'] and hashlib.sha256(b).hexdigest()==m['redacted'] and b'Finished `dev`' in b,k)
    linked.run('--rust' in sys.argv)
    for p,data in report.report().items():require((D/p).read_bytes()==data,p)
    for m in D.glob('*.md'):
        for u in re.findall(r'\]\(([^)]+)\)',m.read_text()):
            if not u.startswith('https://'):require((D/u).is_file(),u)
    out=by_bytes();suite=unittest.defaultTestLoader.discover(str(D));res=unittest.TextTestRunner().run(suite)
    require(res.wasSuccessful() and not res.skipped and res.testsRun==12,'tests');require(n==manifest(D),'modified')
    view={kind:collections.Counter(census.shape(f.read_bytes()) for f in (D/'official/raw').glob('*_'+kind+'.txt')) for kind in census.PRINT}
    require(json.loads((D/'shape.json').read_bytes())==view,'signature count')
    print(n,'entries; printed, owned, distinct text, distinct ACIR:',out)
if __name__=='__main__':main()
