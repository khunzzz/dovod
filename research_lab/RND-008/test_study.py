import unittest,copy,json
from pathlib import Path
class Study(unittest.TestCase):
    def test_contract(self):
        import study as s
        v=s.audit(s.load());self.assertEqual(v['all']['A']['new'],328)
        self.assertEqual(v['unique']['A']['new'],322)
        self.assertEqual(v['all']['A']['ops'],418)
        self.assertEqual(v['all']['A']['old'],60)
        self.assertEqual(v['all']['A']['new']-v['all']['A']['old'],268)
    def test_repeated(self):
        import study as s
        a=s.load();a['records'][-1]=a['records'][0]
        with self.assertRaises(ValueError):s.audit(a)
    def test_missing(self):
        import study as s
        a=s.load();a['records'].pop()
        with self.assertRaises(ValueError):s.audit(a)
    def test_wrong_role(self):
        import study as s
        a=s.load();a['reports'][0]['targets'][0][1]='bad'
        with self.assertRaises(ValueError):s.audit(a)
    def test_changed_witness(self):
        import study as s
        a=s.load();a['reports'][0]['targets'][0][0]+=100
        with self.assertRaises(ValueError):s.audit(a)
    def test_unknown(self):
        import study as s
        a=s.load();a['records'][0]['text']=a['records'][0]['text'].replace('ASSERT','OTHER',1)
        with self.assertRaises(ValueError):s.audit(a)
    def test_history(self):
        import study as s
        d=s.load();self.assertFalse(any('initialization' in x['lines'] for x in d['history'][:4]))
        self.assertTrue(all('initialization' in x['lines'] for x in d['history'][4:]))
        d=s.history(d);self.assertEqual(len(d['selectors']),1)
        self.assertIn('ea6e7f8', [x[:7] for x in d['compatible']])
        self.assertNotIn('e93563d',[x[:7] for x in d['compatible']])
