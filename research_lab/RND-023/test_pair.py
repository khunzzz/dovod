import unittest
class Pair(unittest.TestCase):
    def test_inputs(self):
        import pair
        a=pair.fixed();self.assertEqual(len(a),24);self.assertEqual(len({r['sha']for r in a.values()}),22)
        self.assertEqual(sum(len(q['outputs'])for q in a.values()),117)
        self.assertEqual(sum(len(q['internal'])for q in a.values()),1)
        self.assertEqual(a['13_sample']['internal'],[12]);self.assertEqual(a['13_sample']['outputs'],list(range(5,12)))
    def test_selection(self):
        import pair
        a=pair.fixed();self.assertNotIn('01_sample',a);self.assertEqual(a['32_sample']['mode'],'enums')
        self.assertTrue(all(s['warning'] for s in a.values()))
