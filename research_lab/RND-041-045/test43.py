import unittest
from compose import trial, shared
class Composition(unittest.TestCase):
    def test_affine(self):self.assertEqual(trial(7,2)['summary'],[2,5])
    def test_split(self):self.assertEqual(shared(3),[1,3])
