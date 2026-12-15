import unittest
class Split(unittest.TestCase):
    def test_frozen(self):
        import transfer as t
        a=t.experiment();self.assertEqual(a['fixed']['complete'],71);self.assertEqual(a['fixed']['before'],a['fixed']['after']);self.assertEqual(sum(x['test']for x in a['omit'].values()),80)
    def test_cuts(self):
        import transfer as t
        self.assertEqual(t.thresholds([0,0,2,1],3)['50'],2);self.assertEqual(t.thresholds([0,0,2,1],3)['100'],3)
    def test_nested(self):
        import transfer as t
        v=t.experiment();self.assertEqual(v['fixed']['test'],v['fixed']['complete']);self.assertEqual(v['smallest']['complete'],75)
