"""Exact pair coverage, collapsed by identical partitions. Counts by subset size."""
from itertools import combinations
from collections import Counter
from math import comb,prod
from graph import partition,need,P

def distinguish(data,values):
    ts=[d for _,_,d in data];all_x=sorted(set().union(*ts))
    need(partition(ts,values)==partition(ts,all_x),'incomplete cover')

def order(x):
    if x==0:return 0
    return next(i for i in range(1,14) if pow(x,i,P)==1)

def design(data):
    keys=[r['id']for r,b,t in data];ts=[t for _,_,t in data];xs=sorted(set().union(*ts));groups={};pairs=list(combinations(range(len(ts)),2));classes=partition(ts,xs)
    for x in xs:groups.setdefault(tuple(partition(ts,[x])),[]).append(x)
    parts=sorted(groups.values(),key=lambda a:order(a[0]));orders=[order(a[0]) for a in parts]
    need(len(orders)==len(set(orders)) and all(len(set(map(order,a)))==1 for a in parts),'order mismatch')
    need(len(parts)<=10)
    masks={}
    for i,j in pairs:
        bits=tuple(u for u,a in enumerate(parts)if ts[i].get(a[0])!=ts[j].get(a[0]));need(bool(bits)==(classes[i]!=classes[j]));masks.setdefault(bits,[]).append([keys[i],keys[j]])
    histogram=Counter();allsets=Counter();sol=[]
    for n in range(len(parts)+1):
        for choice in combinations(range(len(parts)),n):
            counts=Counter({0:1})
            for u in choice:
                w=Counter();q=len(parts[u]);
                for k,v in counts.items():
                    for j in range(1,q+1):w[j+k]+=v*comb(q,j)
                counts=w
            allsets.update(counts)
            hit=all(set(choice).intersection(mask) for mask in masks if mask)
            need(hit==(partition(ts,[parts[i][0]for i in choice])==classes),'mask disagreement')
            if hit:histogram.update(counts);sol.append([orders[i]for i in choice])
    need(all(allsets[i]==comb(len(xs),i) for i in range(len(xs)+1)))
    must=[u for u in range(len(parts))if (u,) in masks];need(sol and sol[0]==[orders[u]for u in must]);chosen=[parts[i][0]for i in must];distinguish(data,chosen)
    lower=[dict(order=orders[u],members=len(parts[u]),pair=masks[(u,)][0],pairs=len(masks[(u,)]),without=len(set(partition(ts,[x for x in chosen if order(x)!=orders[u]]))))for u in must]
    need(len(chosen)==min(histogram) and histogram[len(chosen)]==prod(len(parts[u])for u in must))
    return dict(classes=len(set(classes)),multiplicities=dict(sorted(Counter(Counter(classes).values()).items())),pairs=len(pairs),equal_pairs=len(masks.get((),[])),union=len(xs),points=parts,orders=orders,minimum=min(histogram),minimum_count=histogram[min(histogram)],witness=chosen,essential=lower,cover_patterns=sol,counts=dict(sorted(histogram.items())),sum_sets=sum(allsets.values()),class_id=dict(zip(keys,classes,strict=True)),defined=sum(x in t for x in chosen for t in ts),full=sum(len(t)for t in ts),same_wire=sum(data[i][1]==data[j][1] for i,j in pairs),groups=[v for k,v in masks.items() if not k])
