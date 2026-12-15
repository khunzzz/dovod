import unittest
class Study(unittest.TestCase):
    def test_points(self):
        import study as s
        rows=s.inputs();self.assertEqual(len(rows),108);self.assertEqual(sum(len(r['points']) for r in rows),830)
        self.assertEqual(sum('z' in p['input'] for r in rows for p in r['points']),310)
    def test_value(self):
        import study as s
        self.assertEqual(s.extract('[controls] Circuit output: 0x20\n'),32)
        for txt in ('0x20','[controls] Circuit output: 3\n[controls] Circuit output: 4\n'):
            with self.assertRaises(ValueError):s.extract(txt)
    def test_missing(self):
        import study as s
        with self.assertRaises(ValueError):s.validate(s.inputs()[:-1])
    def test_wrong(self):
        import study as s
        rows=s.inputs();rows[1]['points'][0]['y']+=1
        with self.assertRaises(ValueError):s.validate(rows)
    def test_unmatched(self):
        import study as s
        self.assertEqual(s.assess({'rc':None,'timeout':True},42),'timeout')
        self.assertEqual(s.assess({'rc':1,'out':''},42),'error')
        self.assertEqual(s.assess({'rc':0,'out':'[controls] Circuit output: 0x20\n','unchanged':True},42),'different')
