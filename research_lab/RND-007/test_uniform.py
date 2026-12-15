import importlib.util,unittest
class General(unittest.TestCase):
    def test_rank(self):
        self.assertIsNotNone(importlib.util.find_spec('uniform'))
        import uniform as u
        self.assertEqual(u.rank([[0,0],[0,0]],3),0)
        self.assertEqual(u.rank([[1,0,1],[2,0,2],[1,1,0]],3),2)
    def test_obstruction(self):
        self.assertIsNotNone(importlib.util.find_spec('uniform'))
        import uniform as u
        self.assertEqual(u.small()['universal_5'],0)
    def test_matching(self):
        self.assertIsNotNone(importlib.util.find_spec('uniform'))
        import uniform as u
        self.assertEqual(u.check(3,2,'line')['s'],1)
        self.assertEqual(u.check(3,2,'squares')['s'],2)
        self.assertEqual(u.check(3,2,'axis')['s'],1)
        self.assertEqual(u.check(3,2,'empty')['s'],0)
