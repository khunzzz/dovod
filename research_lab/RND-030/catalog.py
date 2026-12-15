"""Build a closed input inventory; no outputs, map coefficients or inverse IDs."""
import base64
import csv
import gzip
import io
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import identity as m
from series import D, need, sha, dump, cases


def bind(row,case):
    digest=m.collect.check(row,case)
    obj=row['artifact']
    field={'kind':'field'}
    expected=dict(abi_version=1,error_types={},parameters=[dict(name=k,type=field,visibility='public')for k in 'xyz'],
                  return_type=dict(abi_type=dict(kind='tuple',fields=[field]*3),visibility='public'))
    need(obj['abi']==expected,'ABI')
    return dict(id=row['id'],sha=digest,bytecode=obj['bytecode'])


def inputs():
    refs=[bind(m.record(c),c) for c in cases()]
    need(len({r['sha']for r in refs})==len({r['id']for r in refs})==12,'inventory')
    return refs


def index(refs):
    data=(D/'Noir-index-027.csv').read_bytes()
    need(sha(data)=='8d6f2f03e8f716424e5bbdf7d466007cb1ae7bcb893bd8ba8d4615cfbc2112d1','prior')
    reader=csv.DictReader(io.StringIO(data.decode()))
    rows=list(reader)
    need(len(rows)==259,'old rows')
    for c,ref in zip(cases(),refs,strict=True):
        src=m.record(c)['src'].encode()
        raw=gzip.decompress(base64.b64decode(ref['bytecode'],validate=True))
        addr='RND-030.zip!RND-030/data/'+ref['id']+'.json#'
        need(all(r['source_sha']!=sha(src) and r['acir_sha']!=ref['sha'] and r['id']!=ref['id'] for r in rows),'overlap')
        rows.append(dict(id=ref['id'],origin='own',source_sha=sha(src),source_bytes=str(len(src)),path=addr+'src',
                         acir_sha=sha(raw),acir_bytes=str(len(raw)),acir_state='standard',standard_outcome='built',artifact_path=addr+'artifact'))
    buf=io.StringIO()
    writer=csv.DictWriter(buf,fieldnames=list(rows[0]),lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    result=buf.getvalue().encode()
    need(result.startswith(data),'prior changed')
    return result


def files():
    refs=inputs()
    return {'triples.json':dump(refs),'index.csv':index(refs)}


if __name__=='__main__':
    for filename,data in files().items():
        if sys.argv[1:]==['freeze']:
            (D/filename).open('xb').write(data)
        need((D/filename).read_bytes()==data,filename)
        print(filename,len(data),sha(data))
