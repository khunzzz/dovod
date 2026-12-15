"""Verification of archived claims; fixed-coefficient and variable-coefficient evaluation spaces."""
import base64,copy,gzip,hashlib,itertools,json,sys
from collections import Counter
from pathlib import Path
import identity as q
from identity import require
D=Path(__file__).parent
POINTS=tuple(tuple(map(int,s)) for s in '0010 0020 0001 0011 0200 0210 1000 1010'.split())
BUNDLE='dd96223ac8b55556f7ac83b46c5e16626248aee2ce794110a88f39a8fa8623f3'

def load():
    b=(D/'inputs/bundle.json').read_bytes();require(hashlib.sha256(b).hexdigest()==BUNDLE);return json.loads(b)

def matrix(p,a,g,m):
    rows=[]
    for x,t,u,y in POINTS[:m]:
        s=u-x-a*t;root=t*t-(t if g=='A' else x*x)
        out=y-u*u+2*a*x*t+(a*a*t if g=='A' else 0)
        rows.append([v%p for v in (root,out,s,x*s,t*s,u*s,y*s,x*x)[:m]])
    return rows

def det(mat,p):
    b=[row[:] for row in mat];n=len(b);z=1
    for i in range(n):
        j=next((k for k in range(i,n) if b[k][i]%p),None)
        if j is None:return 0
        if i!=j:b[i],b[j]=b[j],b[i];z=-z
        z=z*b[i][i]%p;inv=pow(b[i][i],-1,p)
        for j in range(i+1,n):
            c=b[j][i]*inv%p
            b[j]=[(x-c*y)%p for x,y in zip(b[j],b[i])]
    return z%p

def math_checks():
    counts=Counter();records=[];vectors=Counter()
    for p in (2,3,5,7,11,13,17,19,23,q.P):
        for g,m in itertools.product('AB',(7,8)):
            residues=set()
            for a in (range(p) if p<100 else (1,2,3,5,7,11)):
                mat=matrix(p,a,g,m);z=det(mat,p);residues.add(z)
                require((z==0)==(p==2));counts['singular' if z==0 else 'full_rank']+=1
                if p==3:
                    for w in itertools.product(range(p),repeat=m):
                        zero=all(sum(c*v for c,v in zip(row,w))%p==0 for row in mat)
                        require(zero==(not any(w)));vectors[m]+=1
            require(len(residues)==1);records.append([str(p),g,m,residues.pop()])
    return dict(checks=dict(counts),residues=records,vectors={str(k):v for k,v in vectors.items()})

def audit(doc):
    items={d['id']:d for d in doc['items']};checks=Counter();rows=[];proofs=set();seen=set();seen_keys=set();c=Counter()
    require(len(items)==len(doc['items'])==12 and len(doc['claims'])==208)
    for label,n,phase,block,k,p in doc['claims']:
        require((label,n) not in seen and (label,phase,block,k) not in seen_keys)
        seen.add((label,n));seen_keys.add((label,phase,block,k));c[label]+=1
        item=items[k];require(item['proof']==p)
        # Verify the actual report's factors, not a newly generated derivation.
        args=q.prepare(dict(item,proof=p))
        require(q.coeff(*args) and q.interp(*args) and q.interp(*args,nodes=POINTS))
        proofs.add(json.dumps(p,sort_keys=True))
    require(c=={'raw':158,'ablation':50})
    for k,item in items.items():
        g,a=k.split('_');a=int(a);require(g in 'AB' and item['scale']==(1 if g=='A' else 1+a*a))
        eq,parts,out,scale=q.prepare(item)
        order=[0,1,2] if g=='A' else [2,1,0]
        # Confirm the promised polynomial structure on the full degree-2 grid, not on 8 nodes.
        for x,t,u,y in q.NODES:
            r=q.sample(eq,(x,t,u,y));expected=[t*t-(t if g=='A' else x*x),u-x-a*t,y-u*u+2*a*x*t+(a*a*t if g=='A' else 0)]
            require([r[j] for j in order]==[v%q.P for v in expected]);checks['domain_nodes']+=1
        for i in range(len(parts)):
            changed=copy.deepcopy(item);f=changed['proof'][i];f['coefficient']=str(int(f['coefficient'])+1)
            b=q.prepare(changed);require(not q.coeff(*b) and not q.interp(*b) and not q.interp(*b,nodes=POINTS[:7]));checks['wrong_coefficient']+=1
        for i in range(len(parts)):
            sub=parts[:i]+parts[i+1:];require(not q.coeff(eq,sub,out,scale) and not q.interp(eq,sub,out,scale,nodes=POINTS[:7]));checks['deleted_factor']+=1
        for i in range(3):
            changed=copy.deepcopy(item);changed['out']=i
            try:q.prepare(changed)
            except ValueError:checks['wrong_output']+=1
            else:raise ValueError('unexpected output')
        src=gzip.decompress(base64.b64decode(item['bytecode']));require(q.verify(item,'grid'))
        for t in [src[:-1],src[:-5],src[:32]]:
            try:q.decode(t)
            except ValueError:checks['truncated']+=1
            else:raise ValueError('truncation')
        # Exchange affine and quadratic rows: row *identity* must follow the permutation.
        e=[eq[1],eq[0],eq[2]];f=[dict(t,opcode=[1,0,2][t['opcode']]) for t in item['proof']];m=q.factors(e,f)
        require(q.coeff(e,m,out,scale) and q.interp(e,m,out,scale));checks['permuted_good']+=1
        try:q.factors(e,item['proof'])
        except ValueError:checks['permuted_rejected']+=1
        else:raise ValueError('stale row binding')
        for alt in [0,scale+1]:
            require(not q.coeff(eq,parts,out,alt) and not q.interp(eq,parts,out,alt) and not q.interp(eq,parts,out,alt,nodes=POINTS));checks['wrong_scale']+=1
        # Changing the decoded constant is invisible to the old name-based oracle.
        modified=copy.deepcopy(eq);modified[1][-1]=(1,())
        require(not q.coeff(modified,parts,out,scale) and not q.interp(modified,parts,out,scale));checks['changed_row']+=1
        rows.append(dict(id=k,raw_sha=hashlib.sha256(src).hexdigest(),scale=scale,operators=len(eq),factors=len(parts),proven=True))
    require(len({r['raw_sha'] for r in rows})==len(rows))
    return dict(claims=len(seen),by_source=dict(c),unique_cases=len(items),distinct_factor_lists=len(proofs),checks=dict(checks),cases=rows)

if __name__=='__main__':
    x=audit(load());x['math']=math_checks();print(json.dumps(x,sort_keys=True,indent=2))
