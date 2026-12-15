import unittest
from fractions import Fraction as F
class Entropy(unittest.TestCase):
    def test_pair(self):
        import metrics as m
        self.assertEqual(m.compute({1:2,2:1}),(F(1,2),F(3,8)))
        with self.assertRaises(ValueError):m.compute({3:1})
    def test_equal_information(self):
        import metrics as m
        z=m.analyze();self.assertEqual(z['word_merge_8_8']['conditional_bits'],'4');self.assertEqual(z['word_select_8_8']['conditional_bits'],'4');self.assertNotEqual(z['word_merge_8_8']['match_probability'],z['word_select_8_8']['match_probability'])
    def test_outside(self):
        import metrics as m
        from pathlib import Path
        import os
        if 'WORD_CLI'not in os.environ:self.skipTest('live')
        m.refusal(Path(os.environ['WORD_CLI']))
