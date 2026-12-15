import unittest

class Distinct(unittest.TestCase):
    def test_locked(self):
        import distinct as d
        s=d.measure(d.read())
        self.assertEqual((s['classes'],s['inputs'],s['public']),(57,578,438))
    def test_split(self):
        import distinct as d
        index=d.read();index['a_I_2_mono_4']['H']='0'*64
        with self.assertRaises(ValueError):d.measure(index)
    def test_mixed(self):
        import distinct as d
        idx=d.read();idx['a_II_2_mono_1']=dict(idx['a_I_2_mono_1'])
        with self.assertRaises(ValueError):d.measure(idx)
