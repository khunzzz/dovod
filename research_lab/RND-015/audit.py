"""Replay the certificate independently, using exact coefficient identities."""
from run import D,P,PTS,cases,key,need,sha,output
from wire import bundle
import json,itertools,collections

def inverse(k):
    w,a,d=k;return (w[::-1].translate(str.maketrans('HK','KH')),14-a,d)

def receipts(lines=None):
    raw=bundle();need(raw==(D/'input.csv').read_bytes(),'projection')
    if lines is None:lines=(D/'proof.csv').read_text().splitlines()
    inp=raw.decode().splitlines();need(len(inp)==len(lines),'length');allrows={}
    for s,t in zip(inp,lines,strict=True):
        name,index,op,*args=s.split(',');v=t.split(',');need(v[:2]==[name,index] and len(v)>=4,'binding');n=int(index)
        num=list(map(int,args));params=list(map(int,v[3:]));rows=allrows.setdefault(name,[]);need(n==len(rows))
        if op=='C':
            need(v[2]=='M' and num==params[::-1] and min(params)>n,'matrix order')
            rows.append(('M',*params))
        else:
            need(op=='P' and v[2]=='L' and len(params)==10 and len(num)==10)
            for k in range(2):
                add,x,y,xx,yy=num[k*5:k*5+5];u,a,b,c,d=params[k*5:k*5+5]
                need((u,a,c,b,d)==(add,x,y,xx,yy),'coefficients')
            _,a,b,c,d,_,e,f,g,h=params
            need([a*g-c*e,b*g-c*f,a*h-d*e,b*h-d*f]==[1,0,0,0],'determinant')
            rows.append(('L',*params))
    need(list(allrows)==[key(*k)for k in cases()]);return allrows

def matmul(a,b,p):
    x,y,z,w=a;e,f,g,h=b
    return ((x*e+y*g)%p,(x*f+y*h)%p,(z*e+w*g)%p,(z*f+w*h)%p)

def leaves(rows):
    out=[];stack=[0]
    while stack:
        row=rows[stack.pop()]
        if row[0]=='M':stack.extend(row[1:])
        else:out.append(row[1:])
    return out

def apply(row,t,p):
    x,y=t;k,a,b,c,d,l,e,f,g,h=row
    return ((k+x*(a+b*x)+y*(c+d*y))%p,(l+x*(e+f*x)+y*(g+h*y))%p)

def transfer(row,u,v,p):
    _,a,b,c,d,_,e,f,g,h=row;s=(u[0]+v[0])%p;t=(u[1]+v[1])%p
    return ((a+b*s)%p,(c+d*t)%p,(e+f*s)%p,(g+h*t)%p)

def close(u,v,seq,p):
    a,b=u,v;m=(1,0,0,1)
    for r in seq:
        m=matmul(transfer(r,a,b,p),m,p);a=apply(r,a,p);b=apply(r,b,p)
    x,y=v[0]-u[0],v[1]-u[1];i,j,k,l=m
    need((i*l-j*k)%p==1 and ((b[0]-a[0])%p,(b[1]-a[1])%p)==((i*x+j*y)%p,(k*x+l*y)%p),'transfer')
    return a,b,m

def vm(k):
    f=D/'data'/key(*k)/'runs.jsonl';rows=f.read_text().splitlines();need(len(rows)==len(PTS));res=[]
    for point,line in zip(PTS,rows,strict=True):
        r=json.loads(line);x,y=point;need(r['prover']==f'x = "{x}"\ny = "{y}"\n');q=r['process'];txt=q.pop('out')
        need(q==dict(args=['-a','target/positive.json','-p','Prover.toml'],name='noir-execute',rc=0,err=''))
        res.append(output(txt))
    return res

def reference(k,t,p):
    w,a,d=k;x,y=t;b=14-a
    if w=='HK':return ((x+(b-a)*2**(d-1))%p,y)
    if w=='KH':return (x,(y+(b-a)*2**(d-1))%p)
    if w=='KK':x,y=y,x
    for i in range(1<<d):x,y=y,(y*y+(b if i%2 else a)-x)%p
    return (y,x) if w=='KK' else (x,y)

def summary():
    data=receipts();observed={k:vm(k) for k in cases()};seq={k:leaves(data[key(*k)]) for k in cases()};small={};numeric=[]
    for k,L in seq.items():
        need(len(L)==2**k[2]);v=inverse(k);need(inverse(v)==k and v!=k)
        for left,right in zip(L,seq[v][::-1],strict=True):
            n=left[0]+left[5]
            h=(0,0,0,1,0,n,-1,0,0,1)
            g=(n,0,1,-1,0,0,1,0,0,0)
            need((left,right) in ((h,g),(g,h)),'inverse leaf and constant')
        for t,answer in zip(PTS,observed[k],strict=True):
            need(reference(k,t,P)==answer and reference(v,answer,P)==t)
        for i,j in itertools.product(range(len(PTS)),repeat=2):
            a,b,m=close(PTS[i],PTS[j],L,P);need(a==observed[k][i] and b==observed[k][j]);numeric.append(m)
    for p in [2,3,5,7]:
        space=list(itertools.product(range(p),repeat=2));functions=set();total=0
        states=[(x,y)for x in space for y in space]
        tables={}
        for k,L in seq.items():
            # Build one transfer table per DAG node, not per expanded occurrence.
            ts={};rows=data[key(*k)]
            for ix in reversed(range(len(rows))):
                row=rows[ix];layer={}
                for x,y in states:
                    if row[0]=='L':
                        q=row[1:];a=apply(q,x,p);b=apply(q,y,p);m=transfer(q,x,y,p)
                    else:
                        u,v,s=ts[row[2]][x,y];a,b,r=ts[row[1]][u,v];m=matmul(r,s,p)
                    i,j,g,h=m;dx=y[0]-x[0];dy=y[1]-x[1]
                    need((i*h-j*g)%p==1 and ((i*dx+j*dy)%p,(g*dx+h*dy)%p)==((b[0]-a[0])%p,(b[1]-a[1])%p))
                    layer[x,y]=(a,b,m)
                ts[ix]=layer
            table={x:ts[0][x,x][0]for x in space};need(len(set(table.values()))==p*p)
            for x in space:need(table[x]==reference(k,x,p))
            functions.add(tuple(table.values()));tables[k]=table;total+=len(ts[0])
        for k,tab in tables.items():need(all(tables[inverse(k)][b]==a for a,b in tab.items()))
        small[p]=dict(points=sum(len(z)for z in tables.values()),ordered_pairs=total,maps=len(functions))
    distinct=[len({vs[i]for vs in observed.values()})for i in range(len(PTS))];need(min(distinct)==len(data))
    counts=collections.Counter(row[0]for rs in data.values()for row in rs)
    return dict(programs=len(data),unique_bytes=len({sha((D/'data'/k/'wire.bin').read_bytes())for k in data}),functions=sum(counts.values()),base=counts['L'],compose=counts['M'],calls=2*counts['M'],outputs=sum(2*len(v)for v in observed.values()),runs=sum(map(len,observed.values())),distinct_at_point=distinct,bn_pairs=len(numeric),inverse_pairs=len({tuple(sorted((k,inverse(k))))for k in seq}),small=small,small_pairs=sum(r['ordered_pairs']for r in small.values()),small_points=sum(r['points']for r in small.values()))
if __name__=='__main__':print(json.dumps(summary(),sort_keys=True,indent=2))
