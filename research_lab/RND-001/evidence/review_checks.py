"""Check the two abstract examples used to resolve F1/F2. No project imports."""
import itertools, json
# (x,y,z,a), with observed Z=z; z and a internal.
def check(rows):
    n=len({x for x,y,z,a in rows})
    U=len({(x,y) for x,y,z,a in rows})==n
    T=len({(x,y,z) for x,y,z,a in rows})==n
    V=len(rows)==n
    assert not V or T
    assert not T or U
    return (U,T,V)
old={(0,0)}
wrong_extension={(0,0,0),(0,1,0)}
assert all(sum(x==p and y==q for x,y,z in wrong_extension)==1 for p,q in old)
assert {(x,y) for x,y,z in wrong_extension}!=old
assert len({y for x,y,z in wrong_extension})==2
res={}
for name,free_z in [('H3a',False),('H3b',True)]:
    left={(x,x,z,0) for x,z in itertools.product([0,1],repeat=2) if free_z or z==x}
    right={(x,y,z,a) for x,y,z,_ in left for a in [0,1]}
    assert {r[:3] for r in left}=={r[:3] for r in right}
    res[name]=[check(left),check(right)]
assert res['H3a']==[(True,True,True),(True,True,False)]
assert res['H3b']==[(True,False,False),(True,False,False)]
print(json.dumps(res,indent=2))
