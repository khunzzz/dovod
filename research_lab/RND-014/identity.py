"""Second proof: grid unisolvence at small individual degrees. No Rust import."""
import itertools, csv, json
from series import D,P,keys,name,need
from replay import observations
HEADER='id,level,func,child,add,squares,lane,a,b,c,d'

def grid(i,k,w):
    p,q,r,s=w;count=0
    if i==0:
        for x,t,y,z in itertools.product(range(3),range(3),range(2),range(2)):
            rest=z-y-(p*t+q*x)*(t-x)-r*(z-t**2-k)-s*(y-x**2-k)
            need(rest%P==0,'base equation');count+=1
    else:
        for dx,du,dv,dy,a,b in itertools.product((0,1),repeat=6):
            rest=dy-p*b*a*dx-q*b*(du-a*dx)-r*(dv-b*du)-s*(dy-dv)
            need(rest%P==0,'composition equation');count+=1
    return count

def validate(lines):
    need(lines and lines[0]==HEADER,'header')
    expected=[(c,d,i) for c,d in keys() for i in range(d+1)]
    need(len(lines)==1+len(expected),'proof size')
    report=observations();checks=0;lanes=[0,0];rules=set()
    for row,(c,d,i) in zip(csv.reader(lines[1:]),expected,strict=True):
        need(len(row)==11 and row[0]==name(c,d),'order')
        level,func,child,add,squares,lane,*w=map(int,row[1:]);need((level,func,child,add,squares,lane)==(i,d-i,i-1,c+i,2**i,i%2),'binding')
        need(all(-128<=v<=127 for v in w))
        checks+=grid(i,add,w);lanes[lane]+=1;rules.add((c,i))
    return dict(accepted=len(report),distinct_acir=len({r['sha'] for r in report}),distinct_levels=len(rules),lanes=lanes,grid=checks,local_rules=sum(r['rules']for r in report),calls=sum(r['calls']for r in report),executions=sum(r['exec'] for r in report),largest_degree=max(r['formal_degree'] for r in report),cases=report)

if __name__=='__main__':print(json.dumps(validate((D/'proof.csv').read_text().splitlines()),indent=2,sort_keys=True))
