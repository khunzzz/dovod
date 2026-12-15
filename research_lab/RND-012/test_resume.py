import unittest
class Prefix(unittest.TestCase):
    def test_valid(self):
        import resume
        a=resume.keys();self.assertEqual(len(a),324);self.assertEqual(a[155],('R','a_I_7_mono_16'))
        self.assertEqual(resume.prefix(a[:155]),155)
    def test_hole(self):
        import resume
        a=resume.keys()
        for bad in [a[:2]+a[3:6],a[:2]+a[:2]]:
            with self.assertRaises(ValueError):resume.prefix(bad)
