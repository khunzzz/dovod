"""Reconcile recorded main outputs without pooling cases or witnesses."""
import csv,io,json,sys
from pathlib import Path
D=Path(__file__).resolve().parent

def need(b):
    if not b:raise ValueError('inconsistent pair')

def build():
    p=json.loads((D/'proofs.json').read_bytes())['programs'];s=json.loads((D/'synthesis.json').read_bytes());tr=json.loads((D/'series/summary.json').read_bytes())['rows'];t={r['id']:r for r in tr}
    need(len(tr)==len(t)==48 and set(t)==set(p));rows=[]
    known={tuple(p[k]['interpolated']) for k,row in t.items() if row['c'] not in (7,11)}
    for name in sorted({k.rsplit('_',1)[0] for k in p}):
        a=name+'_inline';b=name+'_fold';f=tuple(p[b]['interpolated']);need(tuple(p[a]['interpolated'])==f)
        for k in (a,b):
            need(t[k]['sha']==p[k]['sha'] and p[k]['static_main']==t[k]['status'] and p[k]['coefficients'][0][1]==list(f))
        split='training' if t[b]['c'] not in (7,11) else ('overlap' if f in known else 'unseen')
        accepted=[n for n in range(1,6) if b not in s[str(n)]['rejected']]
        need(accepted==[n for n in range(1,6) if a not in s[str(n)]['rejected']]==list(range(len(f),6)))
        rows.append(dict(name=name,split=split,coefficients=';'.join(map(str,f)),degree=len(f)-1,inline_main=t[a]['status'],fold_main=t[b]['status'],min_nodes=accepted[0],fold_calls=t[b]['calls'],abstracted=sum(map(len,t[b]['notes'])),unavailable=sum(map(len,t[b]['untranslated'])),inline_sha=t[a]['sha'],fold_sha=t[b]['sha']))
    need(len({(r['inline_sha'],r['fold_sha']) for r in rows})==len(rows)==24)
    return rows
if __name__=='__main__':
    rows=build();s=io.StringIO();w=csv.DictWriter(s,fieldnames=list(rows[0]),lineterminator='\n');w.writeheader();w.writerows(rows);b=s.getvalue().encode();f=D/'pairs.csv'
    if sys.argv[1:]==['--freeze']:f.open('xb').write(b)
    need(f.read_bytes()==b);print('pairs',len(rows),'unseen',sum(r['split']=='unseen' for r in rows))
