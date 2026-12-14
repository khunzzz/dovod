"""Independent finite sanity check. No project import. Python 3 stdlib."""
import itertools as it, collections, json
B = (0, 1)
triples = list(it.product(B, repeat=3))  # x private, w internal, y output; public input constant
S = {(x,x) for x in B}
counts = collections.Counter()
for mask in range(1 << len(triples)):
    C = {t for j,t in enumerate(triples) if mask & (1 << j)}
    R = {(x,y) for x,w,y in C}
    def fd(a,b):
        return all(a(t)!=a(u) or b(t)==b(u) for t,u in it.product(C,repeat=2))
    D = fd(lambda t:t[0],lambda t:t[2])
    F = fd(lambda t:t[0],lambda t:t[1:])
    P = fd(lambda t:(),lambda t:t[2])
    U = fd(lambda t:t[2],lambda t:t[0])
    assert not F or D
    assert not P or D
    assert not R <= S or D
    assert D == all(len({y for z,y in R if x==z})<=1 for x in B)
    assert F == (D and fd(lambda t:t[0],lambda t:t[1]))
    assert fd(lambda t:t[0],lambda t:())
    # Expand each internal state with either a total function or an independent bit.
    for free in B:
        E = {(x,w,y,b) for x,w,y in C for b in B if free or b==(x^w)}
        assert {(x,y) for x,w,y,b in E} == R
        unique = all(sum(z==x for z,*_ in E)<=1 for x in B)
        assert unique == (not C if free else F)
    counts['relations'] += 1
    counts['full' if F else 'output_only' if D else 'output_ambiguous'] += 1
    for name,test in [('empty',not C),('output_unique_but_not_public_unique',D and not P),('output_unique_but_not_inverse_unique',D and not U),('inverse_unique_but_not_output_unique',U and not D),('functional_but_not_sound_for_identity',D and not R<=S),('exact_identity_but_internal_ambiguous',R==S and not F)]:
        counts[name] += test
print(json.dumps(counts, indent=2, sort_keys=True))
