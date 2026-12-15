import unittest
class Evidence(unittest.TestCase):
    def test_roster(self):
        import match
        d=match.roster();self.assertEqual(len(d),108);self.assertEqual(len({r['source'] for r in d}),108)
    def test_warnings(self):
        import match
        self.assertTrue(match.warned('warning: test\n',''));self.assertTrue(match.warned('','Warning: test\n'))
        self.assertFalse(match.warned('Compiled ACIR for main:\n',''))
    def test_shift(self):
        import match
        r=match.roster()[0];r['status'][0][1]+=10
        with self.assertRaises(ValueError):match.validate(r)
    def test_drop(self):
        import match
        r=match.roster()[-1];r['status'].pop()
        with self.assertRaises(ValueError):match.validate(r)
    def test_mode(self):
        import match
        r=match.roster()[1];r['fixed']='public'
        with self.assertRaises(ValueError):match.validate(r)
