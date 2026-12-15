import unittest
class Compare(unittest.TestCase):
    def test_summaries(self):
        import sensitivity as s
        d=s.analyze();self.assertEqual(d['distinct']['count'],102);self.assertEqual(d['source']['count'],108)
        self.assertEqual(d['stable']['raw_intersection'],0)
        self.assertEqual(d['distinct']['total'],451)
    def test_missing(self):
        import sensitivity as s
        r=s.inputs();r.pop()
        with self.assertRaises(ValueError):s.analyze(r)
    def test_conflict(self):
        import sensitivity as s
        r=s.inputs();r[0]['status'][0][3]='unknown'
        with self.assertRaises(ValueError):s.analyze(r)
