import unittest,copy
class Constants(unittest.TestCase):
    def test_bound(self):
        import constants as c,results
        r=results.read()['standard','07_sample_comptime'];self.assertEqual(c.prove(r),[0]);x=copy.deepcopy(r);x['out']=x['out'].replace('ASSERT w0 = 0','ASSERT w0 = 1')
        with self.assertRaises(ValueError):c.prove(x)
    def test_shape(self):
        import constants as c,results
        r=results.read()['standard','11_sample_comptime'];r['artifact']['abi']['return_type']['abi_type']['length']+=1
        with self.assertRaises(ValueError):c.prove(r)
    def test_range(self):
        import constants as c
        self.assertEqual(c.array(15),bytes.fromhex('9f'));self.assertEqual(c.array(16),bytes.fromhex('dc0010'))
        with self.assertRaises(ValueError):c.wire([c.P])
    def test_width(self):
        import constants as c,results
        r=results.read()['standard','10_sample_comptime'];self.assertEqual(len(c.prove(r)),32)
