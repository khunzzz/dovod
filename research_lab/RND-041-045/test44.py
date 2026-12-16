import unittest
from polynomial import power,spectrum
class Degree(unittest.TestCase):
    def test_reduction(self): self.assertEqual(power(5,4,2),{(2,0):1,(1,4):3,(0,4):1})
    def test_dimension(self): self.assertEqual(spectrum(5,4)['dimensions'],[1,1,1,1,2,3,4,5,5])
    def test_linear(self): self.assertEqual(spectrum(3,1)['degrees'],[0,1,2])
