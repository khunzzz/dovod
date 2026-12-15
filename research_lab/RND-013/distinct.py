"""Count unique (decompressed representation, input) pairs on owned controls."""
from collections import defaultdict, Counter
import json, gzip, base64, sys, re
from domains import D, load, pinned, sha, need, MANIFEST, ID

ROSTER = '4d8e8f3429adadf43b7bccefc89b1cd06fc00fd1ce215738f5414b312e1ff602'

def collect():
    root = D.parent / 'RND-012'
    pins = {s.split()[1]:s.split()[0] for s in pinned(root/'SHA256SUMS', MANIFEST).decode().splitlines()}
    roster = json.loads(pinned(D.parent/'RND-011/roster.json', ROSTER))
    roster = {r['id']: r for r in roster if r['group']=='A'}
    index = {}
    for row in load():
        k = row['id']
        meta = roster.pop(k)
        need(row['source']==meta['source'])
        entry = {}
        for m in 'HTR':
            gap = k == ID and m == 'R'
            name = 'interrupted.json' if gap else f'series/{m}/{k}.json'
            log = json.loads(pinned(root/name,pins[name]))
            need(log['mode']==m and log['id']==k)
            if not gap: need(row['logs'][m]==pins[name])
            raw = gzip.decompress(base64.b64decode(log['artifact']['bytecode'],validate=True))
            entry[m] = sha(raw)
        need(entry['R']==meta['acir'])
        index[k]=entry
    need(not roster)
    return index

def read():return json.loads((D/'fingerprints.json').read_bytes())

def measure(index):
    by_id = {r['id']:r['items'] for r in load()}
    need(len(index)==60 and by_id.keys()==index.keys())
    partitions=[]
    for m in 'HTR':
        buckets=defaultdict(list)
        for k,row in index.items():
            need(set(row)==set('HTR') and re.fullmatch('[0-9a-f]{64}',row[m]))
            buckets[row[m]].append(k)
        partitions.append(sorted(sorted(ids) for ids in buckets.values()))
    need(partitions[0]==partitions[1]==partitions[2])
    full=public=double=0
    for group in partitions[0]:
        seen = set()
        for k in group:
            pts=by_id[k]
            seen.add((k.split('_')[1],tuple(sorted((p['x'],p['z'],p['ref']) for p in pts))))
        need(len(seen)==1)
        _, values=seen.pop()
        counts=Counter(x for x,z,y in values)
        need(set(counts.values())<={1,2})
        full+=len(values);public+=len(counts);double+=sum(n==2 for n in counts.values())
    return dict(classes=len(partitions[0]),inputs=full,public=public,double=double,
                repeats=[ids for ids in partitions[0] if len(ids)>1])

if __name__=='__main__':
    mode,=sys.argv[1:];need(mode in ('freeze','source','check'))
    def encode(v):return (json.dumps(v,indent=2,sort_keys=True)+'\n').encode()
    if mode=='freeze':
        index=collect();out=measure(index)
        (D/'fingerprints.json').open('xb').write(encode(index))
        (D/'distinct.json').open('xb').write(encode(out))
    if mode=='source':need(collect()==read())
    out=measure(read());need((D/'distinct.json').read_bytes()==encode(out));print(out)
