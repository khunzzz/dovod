"""Post hoc path diagnostic. All inputs are mathematical, not new VM observations."""
from run import P,need,value,cases,key
from audit import receipts,close,leaves
import json

def delta(k,s,t):
    x,y=s;u,v=t;need((u-x)*(v-y)%P!=0,'distinct axes for quotient')
    a,b,c=[value(*k,*q)for q in (s,(u,y),t)]
    z=((b[0]-a[0])*(c[1]-b[1])-(b[1]-a[1])*(c[0]-b[0]))*pow((u-x)*(v-y),-1,P)%P
    return z if z<P//2 else z-P

def analyse():
    data=receipts();report=[]
    for label,s,t in [('unit',(0,0),(1,1)),('adjacent',(0,1),(1,2)),('extra_H',(2,1),(0,0)),('extra_K',(0,0),(1,2))]:
        values={}
        for k in cases():
            tag=key(*k);v=delta(k,s,t);a,b,(i,j,g,h)=close(s,t,leaves(data[tag]),P)
            need((i*h-j*g)%P==1 and a==value(*k,*s) and b==value(*k,*t))
            values[tag]=v
        report.append(dict(label=label,start=s,end=t,equals_one=sum(x==1 for x in values.values()),zero=sum(x==0 for x in values.values()),determinants=values))
    return report
if __name__=='__main__':print(json.dumps(analyse(),sort_keys=True,indent=2))
