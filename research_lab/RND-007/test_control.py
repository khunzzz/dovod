import unittest,json,copy,importlib.util
from pathlib import Path
class Control(unittest.TestCase):
    def test_induction(self):
        self.assertIsNotNone(importlib.util.find_spec('control'))
        import control as c
        d=c.compute()
        self.assertEqual(d['all']['programs'],60)
        self.assertEqual(d['all']['ops'],418)
        self.assertEqual(d['all']['intermediates'],268)
        self.assertEqual(d['unique']['programs'],57)
        self.assertEqual(d['all']['archived_checked_internal'],0)
    def test_bad_sample(self):
        import control as c
        rows=c.points();rows['I_2_mono_1'][0]['A']+=1
        with self.assertRaises(ValueError):c.compute(rows)
    def test_absent(self):
        import control as c
        rows=c.points();rows['II_2_sym_1'].pop()
        with self.assertRaises(ValueError):c.compute(rows)
