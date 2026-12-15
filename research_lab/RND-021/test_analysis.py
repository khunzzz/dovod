import unittest
class Analysis(unittest.TestCase):
    def test_one(self):
        import check as c
        self.assertEqual(c.values('twice_11_fold',133)[0][1],133**4+22*133**2+133)
        self.assertEqual(c.digits(133**4+22*133**2+133,133),[0,1,22,0,1])
        self.assertEqual(c.digits(0,2),[0])
    def test_boundary(self):
        import check as c
        self.assertEqual(c.limit('twice_11_fold'),134)
        self.assertEqual(c.limit('one_1_fold'),3)
    def test_rows(self):
        import check as c
        d=c.read_bits((c.D/'observations.csv').read_text());self.assertEqual(len(d),24)
        with self.assertRaises(ValueError):c.read_bits((c.D/'observations.csv').read_text()[:-4])
