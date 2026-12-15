import unittest
class Study(unittest.TestCase):
    def test_cases(self):
        import study as s
        self.assertEqual(len({s.source(*t)for t in s.cases()}),15)
        self.assertEqual(s.mask('even',8),84)
        self.assertEqual(s.mask('near',8),82)
        self.assertEqual(s.mask('edge',8),14)
        with self.assertRaises(ValueError):s.source('edge',10)
    def test_counts(self):
        import independent as i
        self.assertEqual(i.blocks(8,84),[2]*4)
        self.assertEqual(i.counts(8,84),(7**4,44**4))
        self.assertEqual(i.counts(8,0),i.counts(8,1))
        self.assertEqual(i.counts(8,14)[0],27*63)
    def test_carry(self):
        import independent as i
        self.assertEqual(i.evaluate(8,84,255,1),(256,84))
        self.assertEqual(i.evaluate(8,84,255,255),(510,0))
