import unittest
from linear import basis, census
class Linear(unittest.TestCase):
    def test_shared(self):self.assertEqual(basis([[1,1]],2,2),[[1,1]])
    def test_empty(self):self.assertEqual(basis([],2,3),[[1,0],[0,1]])
    def test_all(self):self.assertEqual(census()['relations'],256)
