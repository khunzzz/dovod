"""Count exact maps on the complete composition table, not just example points."""
import itertools
from collections import Counter
import identity as m
from series import cases, dump, need, NOIR, POINTS


def maps():
    return [m.from_print(m.record(c)['build']['out']) for c in cases()]


def matrix():
    basis=maps()
    return [[m.compose(outer,inner)==m.X for inner in basis] for outer in basis]


def expected():
    rows=m.audit()['records']
    match=matrix()
    table=[]
    for i,row in enumerate(rows):
        targets=[j for j in range(len(rows)) if match[i][j] and match[j][i]]
        need(targets and targets==[j for j,r in enumerate(rows) if r['forward']==row['inverse']], 'two-sided match')
        table.append(targets)
    return dict(version=NOIR, records=rows, inverse_matches=table)


def verify(packet):
    need(dump(packet)==dump(expected()),'certificate mismatch')


def classes():
    fs=maps()
    objects=[m.compose(f,g) for f in fs for g in fs]
    def key(f):
        return dump(m.encode(f))
    def degree(f):
        return max(sum(e) for p in f for e in p)
    def counts(items):
        return [len({m.evaluate(f,t) for f in items}) for t in POINTS]
    def equal(items):
        return sum(n*(n-1)//2 for n in Counter(map(key,items)).values())
    values=counts(fs)
    more=counts(objects)
    # The two sets of cardinalities must agree at a separating point.
    need(max(values)==len(set(map(key,fs))) and max(more)==len(set(map(key,objects))),'separation')
    for i,f in enumerate(fs):
        for j,g in enumerate(fs):
            for pt in POINTS:
                need(m.evaluate(objects[i*len(fs)+j],pt)==m.s.chain(*cases()[i],m.s.chain(*cases()[j],pt)), 'composition order')
    return dict(equal_functions=equal(fs),point_separates=values.count(max(values)),
                degree_bound=max(map(degree,fs))**2, degree_histogram=dict(Counter(map(degree,objects))),
                ordered=len(objects),identity=sum(f==m.X for f in objects),
                functions=len(set(map(key,objects))),equal_pairs=equal(objects),
                counts_by_point=more, composition_separates=more.count(max(more)),
                pair_labels=list(itertools.product(range(len(fs)),repeat=2)))
