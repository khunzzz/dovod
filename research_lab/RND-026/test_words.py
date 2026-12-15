import unittest
class Series(unittest.TestCase):
    def test_closed(self):
        import words as w
        self.assertEqual(len(set(w.source(*t)for t in w.cases())),12)
        self.assertEqual(w.mask(8),85)
        self.assertEqual(w.answer('swap',8,8,255,0),(170,85))
        self.assertEqual(w.answer('merge',8,8,255,0),(170,0))
        self.assertEqual(w.answer('select',8,8,255,0),(255,85))
        with self.assertRaises(ValueError):w.source('select',8,16)
        with self.assertRaises(ValueError):w.answer('swap',8,32,256,0)
