import unittest
from pairs import folded, both
class Pairs(unittest.TestCase):
    def test_remainder(self):
        self.assertEqual(folded(7,9,False,255,0),(7,14))
    def test_literal(self):
        self.assertEqual(folded(89,197,True,1,1),(0,197))
    def test_complete_pair(self):
        self.assertEqual(both(38,9,False)[0],65536)
