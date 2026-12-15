import itertools
import unittest


class Cubes(unittest.TestCase):
    def test_fixed(self):
        import series as s
        self.assertEqual(len(s.cases()),12)
        self.assertEqual(len({s.source(*case) for case in s.cases()}),12)
        self.assertEqual(len(set(s.POINTS)),10)
        for c in s.cases():
            self.assertEqual(s.source(*c).count('#[fold]'),2)
        with self.assertRaises(ValueError):
            s.source('TT',11,11)

    def test_formulas(self):
        import series as s
        for w,a,b in s.cases():
            for point in itertools.product((0, 1, 2, 17, s.P-1),repeat=3):
                result = s.chain(w,a,b,point)
                self.assertEqual(result,s.closed(w,a,b,point))
                self.assertEqual(s.back(w,a,b,result),point)
                if w in ('TU','UT') and a == b:
                    self.assertEqual(point,result)

    def test_numbers(self):
        import series as s
        self.assertEqual(s.chain('TU',3,11,(9,8,7)),(1,8,7))
        self.assertEqual(s.chain('UT',3,11,(9,8,7)),(9,8,15))
