import unittest
class Algebra(unittest.TestCase):
    def test_local(self):
        from identity import grid
        self.assertEqual(grid(0,3,[1,1,1,-1]),36)
        self.assertEqual(grid(1,4,[1,1,1,1]),64)
        for i in range(2):
            for j in range(4):
                w=[1,1,1,1 if i else -1];w[j]=0
                with self.assertRaises(ValueError):grid(i,3+i,w)
    def test_csv(self):
        from identity import validate
        from pathlib import Path
        s=(Path(__file__).resolve().parent/'proof.csv').read_text().splitlines()
        self.assertEqual(validate(s)['accepted'],12)
        for t in (s[:-1],s[:2]+s[1:],[s[0],s[2],s[1]]+s[3:]):
            with self.assertRaises(ValueError):validate(t)
