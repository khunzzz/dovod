import unittest
class Path(unittest.TestCase):
 def test_delta(self):
    from pathdet import delta
    self.assertEqual(delta(('HH',3,1),(2,1),(0,0)),0)
    self.assertEqual(delta(('KK',3,1),(0,0),(1,2)),0)
    self.assertEqual(delta(('HH',3,1),(0,1),(1,2)),-5)
    with self.assertRaises(ValueError):delta(('KK',3,1),(0,0),(1,0))
