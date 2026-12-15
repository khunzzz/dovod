from collections import Counter
from fractions import Fraction as F
from itertools import permutations
import unittest


class Order(unittest.TestCase):
    def test_exact(self):
        import ordering
        for n,arcs in [(2,[]),(3,[(0,1,3),(1,2,7)]),(5,[(0,1,3),(3,4,5)]),
                      (7,[(0,1,1),(1,2,2),(3,4,4),(4,5,8)])]:
            counts=Counter();saved=all_past=0
            for seq in permutations(range(n)):
                rank={k:i for i,k in enumerate(seq)}
                edges=[c for u,v,c in arcs if rank[v]-rank[u]==1]
                saved+=sum(edges);all_past+=sum(c for u,v,c in arcs if rank[v]>rank[u]);counts[len(edges)]+=1
            d=ordering.count(list(range(n)),arcs)
            self.assertEqual(d['counts'],[counts[j] for j in range(len(arcs)+1)])
            self.assertEqual(F(d['adjacent_expected']),F(saved,sum(counts.values())))
            self.assertEqual(F(d['all_past_expected']),F(all_past,sum(counts.values())))

    def test_domain(self):
        import ordering
        for arcs in ([(0,1,3),(0,2,5)],[(0,2,3),(1,2,5)],[(0,1,2),(1,0,2)],[(0,4,9)],[(0,1,0)]):
            with self.assertRaises(ValueError):ordering.count([0,1,2],arcs)

    def test_archive(self):
        import ordering
        x=ordering.study()
        self.assertEqual(x['maximum'],2460)
        self.assertEqual([g['edges']for g in x['groups']],[12,48])
