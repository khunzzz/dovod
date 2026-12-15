import unittest
from fractions import Fraction as F


class Decomposition(unittest.TestCase):
    def test_between(self):
        import split
        r=split.decompose({'a':[(1,1)],'b':[(0,3)]})
        self.assertEqual(r['within'],'0')
        self.assertEqual(r['between'],'-1/4')

    def test_within(self):
        import split
        r=split.decompose({'a':[(1,1),(0,3)]})
        self.assertEqual(r['within'],'-1/4')
        self.assertEqual(r['between'],'0')

    def test_both(self):
        import split
        r=split.decompose({'a':[(0,1),(3,3)],'b':[(0,2),(1,1),(4,4)]})
        self.assertEqual(F(r['micro']),F(8,11))
        self.assertEqual(F(r['macro']),F(3,5))
        self.assertEqual(F(r['within'])+F(r['between']),F(8,11)-F(3,5))
        with self.assertRaises(ValueError):split.decompose({'a':[]})

    def test_aggregation(self):
        import split,join
        x=split.check(join.collect(join.Archive()))
        self.assertEqual(x['full']['main_output']['micro'],'261/373')
        self.assertEqual(x['full']['all']['micro'],'257/813')
        self.assertEqual(x['full']['main_output']['within'],'0')
        self.assertEqual(x['omit28']['all']['micro'],'1')
        self.assertEqual(len(x),8)
