import unittest
import proof
class Synthesis(unittest.TestCase):
    def test_full(self):
        import synthesis as s
        a=s.experiment();self.assertEqual(a['5']['proved'],48);self.assertEqual(a['5']['distinct_proved'],45)
        self.assertEqual(a['5']['coordinates'],132)
    def test_short(self):
        import synthesis as s
        a=s.experiment();self.assertEqual(a['4']['proved'],36);self.assertEqual(a['3']['proved'],36)
        self.assertEqual(a['2']['proved'],0)
    def test_nodes(self):
        import synthesis as s
        self.assertEqual(s.lagrange([3,4,5],[9,16,25]),[0,0,1]);self.assertTrue(set(s.NODES).isdisjoint(proof.XS))
        with self.assertRaises(ValueError):s.lagrange([3,3],[1,2])
    def test_forbid_unregistered(self):
        import synthesis as s
        with self.assertRaises(ValueError):s.build('unregistered',s.NODES)
    def test_omitted(self):
        import synthesis as s
        x=proof.locked()['parallel_2_fold']['compile']['out']
        with self.assertRaises(ValueError):s.build(x.replace(' + 1',' + 14'),s.NODES)
