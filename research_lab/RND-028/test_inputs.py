import unittest
class Inputs(unittest.TestCase):
    def test_roster(self):
        import inputs as a
        r=a.records();self.assertEqual(len(r),80);self.assertEqual(len(set(t['sha']for t in r)),80)
        self.assertEqual(sum(len(t['vm'])for t in r),412)
    def test_key(self):
        import inputs as a
        r=a.records();x=next(t for t in r if t['id']=='c3d8');self.assertEqual(x['vm'][0][0],[0]);self.assertIn('ASSERT w1 = w3 + 11',x['print'])
