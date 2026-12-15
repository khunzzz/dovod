import unittest
class Exact(unittest.TestCase):
    def test_no_archives(self):
        import exact
        z=exact.analytic()
        self.assertEqual(z['common']+z['same']+z['domain'],1770)
        self.assertEqual(z['same'],14)
        self.assertEqual(z['domain'],408)
        self.assertEqual(z['classes'],51)
    def test_same_domain_only(self):
        import exact
        self.assertNotEqual(exact.canon(4,False,2),exact.canon(4,False,4))
        self.assertEqual(exact.canon(2,False,2),exact.canon(2,False,4))
        self.assertNotEqual(exact.canon(2,False,2)[0],1)
    def test_case_count(self):
        import exact
        self.assertIsNone(exact.check())
