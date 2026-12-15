import unittest
class Run(unittest.TestCase):
 def test_cases(self):
    import run as r
    self.assertEqual(len(set(r.cases())),32)
    self.assertEqual(r.value('HK',3,1,2,3),(10,3))
    self.assertEqual(r.value('KH',11,3,0,0),(0,r.P-32))
    self.assertEqual(r.source('HH',3,8).count('#[fold]'),9)
    with self.assertRaises(ValueError):r.source('HH',19,1)
    with self.assertRaises(ValueError):r.output('no answer')
    self.assertEqual(r.output('[positive] Circuit witness successfully solved\n[positive] Circuit output: (0x02, 0x12)\n'),(2,18))
