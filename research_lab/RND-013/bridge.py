"""Recover the size columns of table 4; do not read, run or transform archived sources."""
import csv,hashlib,gzip,base64,json,io,sys
from pathlib import Path
from collections import Counter,defaultdict
from pairs import git,fields,need,sha,PIN
D=Path(__file__).resolve().parent
TABLE='a54c2098237c644b6d6951e7e3ea10bd5e227d6a8d22374a3e1158ab7a58cd95'
def count(data):
    if 144<=data[0]<=159:return data[0]-144
    need(data[0] in (220,221));return int.from_bytes(data[1:3 if data[0]==220 else 5],'big')
def archive():return json.loads((D/'sizes.json').read_bytes())

def collect():
    old=(D.parent/'RND-011/inventory.json').read_bytes();need(sha(old)==PIN);inventory=json.loads(old);out={};
    for era,prefix in [('may','corpus/'),('now','experiments/datasets/corpus/')]:
        rev=inventory[era]['revision'];data=[q for q in inventory[era]['rows'] if q['group']=='pair'];lookup={q['file']:q for q in data};need(len(lookup)==40)
        raw=git('show',rev+':'+prefix+'realistic_manifest.tsv');need(sha(raw)==inventory[era]['tsv']['realistic_manifest.tsv'])
        for item in csv.DictReader(raw.decode().splitlines(),delimiter='\t'):
            b=git('show',rev+':'+item['artifact']+'.json');q=lookup.pop(sha(b));raw=gzip.decompress(base64.b64decode(json.loads(b)['bytecode'],validate=True));need(sha(raw)==q['raw']);ops=fields(raw,era)[1]
            g=item['tier']+'_'+{'vulnerable':'1','fixed':'2'}[item['variant']];record=out.setdefault(q['key'],dict(key=q['key'],family=q['family'],group=g));need(record['group']==g and record['family']==q['family']);record[era]=count(ops);record[era+'_hash']=sha(ops)
        need(not lookup)
    return sorted(out.values(),key=lambda r:r['key'])

def measure(rows):
    b=(D/'table4.csv').read_bytes();need(sha(b)==TABLE);table=list(csv.DictReader(b.decode().splitlines()));groups=defaultdict(list);pairs=defaultdict(dict);parts={r['id']:r for r in json.loads((D/'fields.json').read_bytes()) if r['group']=='pair'}
    need(len(rows)==len({r['key'] for r in rows})==40 and {r['key'] for r in rows}==parts.keys())
    for row in rows:
        rec=parts[row['key']];need(row['may']==row['now'] and all(row[m+'_hash']==rec[m]['parts']['ops'][0] for m in ['may','now']));tier,variant=row['group'].split('_');need(tier==rec['tier']);groups[row['group']].append(row['may']);pairs[row['family']][variant]=row['may']
    need(len(pairs)==20 and all(set(x)=={'1','2'} for x in pairs.values()) and len(table)==len(groups)==6);z={}
    for rec in table:
        k=rec['group'];x=groups[k];n=int(rec['rows']);need(n==len(x) and sum(x)==n*int(rec['avg_constraints']) and max(x)==int(rec['max_constraints']));z[k]=dict(n=n,minimum=min(x),maximum=max(x),average=sum(x)/n,total=sum(x))
    total=sum(r['now'] for r in rows);return dict(rows=len(rows),cases=len(pairs),total=total,average=total/len(rows),groups=z,deltas=dict(Counter(str(v['2']-v['1']) for v in pairs.values())))
if __name__=='__main__':
    mode=sys.argv[1];need(mode in ['freeze','source','check'])
    if mode=='freeze':
        b=(D.parent/'RND-008/stage2-table4.csv').read_bytes();need(sha(b)==TABLE);(D/'table4.csv').open('xb').write(b);(D/'sizes.json').open('x').write(json.dumps(collect(),sort_keys=True,indent=1)+'\n')
    if mode=='source':need(archive()==collect())
    z=measure(archive());f=D/'table4_check.json';b=(json.dumps(z,sort_keys=True,indent=2)+'\n').encode()
    if mode=='freeze':f.open('xb').write(b)
    need(f.read_bytes()==b);print(z)
