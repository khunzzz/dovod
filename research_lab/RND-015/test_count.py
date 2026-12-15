import unittest
class Count(unittest.TestCase):
    def test_zeros(self):
        import count
        for p in (2,3,5,7):
            for w in ('HH','KK','KH','HK'):
                self.assertEqual(count.census(w,3,p)['zeros'],p*p*(p-1) if w[0]==w[1] else 0)
