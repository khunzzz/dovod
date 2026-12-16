"""Standalone verifier for the closed catalogue. No imports from the producer."""
import json
from pathlib import Path


def roster():
    return [(p,k) for p in (2,3,5,7,11,13) for k in range(1,p)] + [(p,p-1) for p in (17,31,61,127)]


def check(p,k,doc):
    if (p,k) not in roster() or type(doc)!=list or len(doc)!=3:
        raise ValueError('outside catalogue')
    a,b,rows=doc
    if type(a)!=int or type(b)!=int or [a,b]!=[p,k] or type(rows)!=list or len(rows)!=p:
        raise ValueError('header')
    # D(j) = max(D(j-1)+1, positive residue of jk); earliest tie wins.
    residue=winner=height=0
    degrees=[]
    for j,row in enumerate(rows):
        if j:
            residue+=k
            if residue>=p: residue-=p-1
            height+=1
            if residue>height: winner,height=j,residue
        if type(row)!=list or any(type(v)!=int for v in row) or row!=[j,winner,height]:
            raise ValueError('degree or index')
        degrees.append(height)
    return degrees


def check_all(data):
    if type(data)!=list or len(data)!=len(roster()): raise ValueError('manifest')
    return [check(p,k,d) for (p,k),d in zip(roster(),data,strict=True)]


if __name__=='__main__':
    path=Path(__file__).resolve().parent/'RND-045'/'certificates.json'
    verified=check_all(json.loads(path.read_bytes()))
    print('Accepted:',len(verified),'profiles;',sum(map(len,verified)),'degrees')
