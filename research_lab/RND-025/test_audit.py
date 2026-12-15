import unittest
class Audit(unittest.TestCase):
    def test_plan(self):
        import timed
        a=list(timed.schedule());self.assertEqual(len(a),352);self.assertEqual(a[:2],[(0,'A',1,1,1),(0,'A',1,1,2)]);self.assertEqual(a[8],(1,'B',2,1,1));self.assertEqual(sum(r[0]>=4 for r in a),320)
    def test_archive(self):
        import timed
        r=timed.expected();self.assertEqual(len(r),36);self.assertEqual(sum(len(x['checks'])for x in r),150)
        self.assertEqual(len({x['sha']for x in r}),36)
    def test_exact(self):
        import stats
        self.assertEqual(stats.median([1,4]),stats.Fraction(5,2))
        with self.assertRaises(ValueError):stats.parse([])
