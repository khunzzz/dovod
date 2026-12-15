import unittest
class Verify(unittest.TestCase):
    def test_spectrum(self):
        import audit as a
        self.assertEqual(a.spectrum('swap',8,8),{1:65536});self.assertEqual(a.spectrum('select',8,8),{16:4096});self.assertEqual(sum(a.spectrum('merge',8,8).values()),6561)
    def test_exhaustive(self):
        import audit as a
        for g in ['swap','merge','select']:self.assertEqual(a.direct(g),a.spectrum(g,8,8))
