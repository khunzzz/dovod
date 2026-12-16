import unittest
import extension
class Extra(unittest.TestCase):
    def test_support(self):self.assertEqual(extension.support(7,9,True),[1799,0])
    def test_constant(self):self.assertEqual(extension.profile(3,(2,2,2)),[0,1,2])
    def test_parabola(self):self.assertEqual(extension.profile(3,(0,1,1)),[0,2,3])
