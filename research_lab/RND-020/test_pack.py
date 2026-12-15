import unittest,copy
class Records(unittest.TestCase):
    def test_set(self):
        import records as r
        items=r.items();self.assertEqual(len(items),24)
        self.assertEqual(len({a['sha']for a in items}),24)
        self.assertEqual(sum(len(p)-1 for a in items for p in a['coefficients']),102)
        self.assertNotIn(b'unknown',r.dump(items));self.assertNotIn(b'verified',r.dump(items))
    def test_wrong(self):
        import records as r
        for k in ['sha','bytecode','coefficients']:
            a=r.items();a[0][k]=a[-1][k]
            with self.assertRaises(ValueError):r.check(a)
