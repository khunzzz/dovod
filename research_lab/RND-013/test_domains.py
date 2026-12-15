import unittest
class Coverage(unittest.TestCase):
    def test_coverage(self):
        import domains as d
        v=d.derive(d.load());self.assertEqual(v['programs'],60);self.assertEqual(v['points'],590);self.assertEqual(v['repeat'],14);self.assertEqual(v['ABC'],1770)
    def test_gap(self):
        import domains as d
        x=d.load();x[0]['items'].pop()
        with self.assertRaises(ValueError):d.derive(x)
    def test_repeat(self):
        import domains as d
        x=d.load();x[0]['items'][0]=x[0]['items'][1]
        with self.assertRaises(ValueError):d.derive(x)
    def test_wrong_equation(self):
        import domains as d
        x=d.load();x[0]['source']=x[0]['source'].replace('==','!=',1)
        with self.assertRaises(ValueError):d.derive(x)
    def test_wrong_response(self):
        import domains as d
        x=d.load();x[0]['items'][0]['T']+=1
        with self.assertRaises(ValueError):d.derive(x)
