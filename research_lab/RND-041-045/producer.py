"""Expand using binomial coefficients before extracting the maxima."""
from copy import deepcopy
import json
from polynomial import power, PRIMES
from checker import check, check_all


def encode(doc):
    return json.dumps(doc,separators=(',',':')).encode()


def produce(p,k):
    cert=[]; full=[]
    for j in range(p):
        terms=[[a,b,c] for (a,b),c in power(p,k,j).items() if c]
        full.append(terms)
        a,b,_=max(terms,key=lambda t:t[0]+t[1])
        cert.append([j,j-a,a+b])
    return [p,k,cert],[p,k,full]


def mutations(cert):
    p,k,rows=cert
    changed={'field':[p+1,k,rows],'power':[p,k+1,rows],'missing':[p,k,rows[:-1]],
             'empty':[p,k,[]],'reversed':[p,k,rows[::-1]],'extra':[p,k,rows+rows[:1]],
             'duplicate':[p,k,[rows[1]]+rows[1:]]}
    for i,name in enumerate(('id','index','height')):
        changed[name]=deepcopy(cert)
        changed[name][2][p//2][i]+=1
    return changed


def run():
    docs=[];stats=[]
    for p,k in [(p,k) for p in PRIMES for k in range(1,p)]+[(q,q-1) for q in (17,31,61,127)]:
        doc,full=produce(p,k)
        ds=check(p,k,doc)
        rejected=[]
        for name,bad in mutations(doc).items():
            try: check(p,k,bad)
            except ValueError: rejected.append(name)
            else: raise ValueError(('accepted mutation',name,p,k))
        stats.append(dict(p=p,k=k,expanded=len(encode(full)),indexed=len(encode(doc)),
                          degrees_only=len(encode([p,k,ds])),terms=sum(map(len,full[2])),
                          rows=len(ds),rejected=rejected))
        docs.append(doc)
    check_all(docs)
    return docs,dict(rows=stats,profiles=len(stats),checks=sum(r['rows'] for r in stats),
                     mutations=sum(len(r['rejected']) for r in stats),
                     indexed_smaller=sum(r['indexed']<r['expanded'] for r in stats),
                     list_smaller=sum(r['degrees_only']<r['indexed'] for r in stats))
