"""Only the 24 specified pairs of archive 040. No external inputs."""
import csv, hashlib, itertools, json
import archive40 as old


def folded(mask, offset, literal, x, y):
    # Evaluate caller and helper with byte truth tables, not the inline formula.
    value = BIT[x, y]
    z = value % 8 if mask == 7 else MASK[mask, value]
    return z, offset if literal else BIT[z, offset]


BIT = {(i,j):sum((a!=b)<<n for n,(a,b) in enumerate(zip(f'{i:08b}'[::-1], f'{j:08b}'[::-1])))
       for i in range(256) for j in range(256)}
MASK = {(m,i):sum(2**j for j in range(8) if i//2**j%2 and m//2**j%2)
        for m in (38,89,213) for i in range(256)}


def both(m,k,l):
    data = bytearray()
    for a,b in itertools.product(range(256),repeat=2):
        pair = folded(m,k,l,a,b)
        if pair != old.expected(m,k,l,a,b):
            raise ValueError((m,k,l,a,b))
        data.extend(pair)
    return len(data)//2,hashlib.sha256(data).hexdigest()


def run():
    raw=old.pair(old.load('forward'),old.load('reverse'))
    scores=list(csv.DictReader((old.HERE/'scores.csv').read_text().splitlines()))
    if len(scores)!=len(raw): raise ValueError('length')
    records={}
    for r,s in zip(raw,scores,strict=True):
        facts=old.inspect(r)
        if {k:str(v) for k,v in facts.items()}!=s: raise ValueError('join')
        records[tuple(r['key'])]=facts
    out=[]
    for m,k,l,f in old.grid():
        if f: continue
        a,b=[records[m,k,l,g] for g in (False,True)]
        if b['local_output']!='V': raise ValueError('callee')
        n,h=both(m,k,l)
        out.append(dict(key=[m,k,l],inline=a['main_output'],call=b['main_output'],
                        inline_acir=a['acir_sha'],call_acir=b['acir_sha'],
                        helper=b['local_output'],table_sha=h,points=n,
                        proof=['mix:range-xor', 'rem8' if m==7 else 'and',
                               'w2:copy-call','w3:literal' if l else 'w3:xor-call']))
    return dict(pairs=len(out),functions=len({r['table_sha'] for r in out}),
                points=sum(r['points'] for r in out),
                historical={key:sum(r[key].count('V') for r in out) for key in ('inline','call','helper')},
                identities=sum(len(r['proof'][2:]) for r in out),rows=out)
