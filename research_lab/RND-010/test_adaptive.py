import unittest
class Adaptive(unittest.TestCase):
    def test_disambiguation(self):
        import adaptive as a
        for p in [5,7,11,13,17]:
            for coeff,count in [((0,1,0,0),4),((1,0,2,0),3),((1,0,2,1),4)]:
                self.assertEqual(a.restore(lambda x:a.value(coeff,x,p),p),(coeff,count))
    def test_degenerate(self):
        import adaptive as a
        with self.assertRaises(ValueError):a.restore(lambda x:1,3)
    def test_exhaust(self):
        import adaptive as a
        d=a.exhaust(5);self.assertEqual(d['union'],225);self.assertEqual(d['early'],25)
