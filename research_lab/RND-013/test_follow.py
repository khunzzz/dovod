import unittest
class Follow(unittest.TestCase):
    def test_domain(self):
        import follow
        r=follow.fetch();self.assertEqual(len(r['points']),14)
        self.assertEqual(len({p['input']['x'] for p in r['points']}),14)
        self.assertTrue(all(follow.oracle(p['input']['x'])==p['y'] for p in r['points']))
    def test_domain_not_any(self):
        import follow
        with self.assertRaises(ValueError):follow.oracle(2)
    def test_output(self):
        import follow
        self.assertEqual(follow.output('[controls] Circuit output: 0x00\n'),0)
        with self.assertRaises(ValueError):follow.output('done')
        with self.assertRaises(ValueError):follow.output('[controls] Circuit output: 0x01\n[controls] Circuit output: 0x01\n')
