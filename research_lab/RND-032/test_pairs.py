import itertools
import unittest


class Pairs(unittest.TestCase):
    def test_small_fields(self):
        from pairs import census
        for p in (3,5,7,11,13):
            for n in range(p+1):
                polys=[(3,1,0),(2,0,0)]+[(s,-s,1)for s in range(n)]+[(0,-2*s,2)for s in range(n)]
                # Independent enumeration: evaluate instead of factoring the difference.
                columns=[[ (c+b*x+a*x*x)%p for x in range(p)] for c,b,a in polys]
                varying=[row for row in columns if len(set(row))>1]
                totals=[sum(row[x]==row[y] for row in varying) for x,y in itertools.combinations(range(p),2)]
                result=census(polys,p)
                self.assertEqual(result['good'],totals.count(0))
                self.assertEqual(result['misses'],sum(totals))
                self.assertEqual(result['peak'],max(totals))
                self.assertEqual(result['distinct'],n)

    def test_field(self):
        import pairs
        a=pairs.audit()
        self.assertEqual(a['groups'],{'1':24})
        self.assertEqual(a['distinct'],1)
        self.assertEqual(a['peak'],24)
        self.assertEqual(a['sample_good'],8)
        self.assertEqual(a['sample_peak'],24)
        self.assertEqual(a['sample_histogram'],{'0':8,'24':2})
