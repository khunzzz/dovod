import unittest
class Series(unittest.TestCase):
    def test_generation(self):
        import series as s
        self.assertEqual(len(s.keys()),12)
        self.assertEqual(len(set(s.keys())),12)
        self.assertEqual(s.source(3,1),'#[fold]\nfn f0(x: Field) -> Field { x*x + 3 }\nfn main(x: pub Field) -> pub Field { f0(f0(x)) + 4 }\n')
        with self.assertRaises(ValueError):s.source(19,2)
        self.assertEqual(s.value(3,1,1),23)
        self.assertEqual(s.value(3,1,s.P-1),23)
