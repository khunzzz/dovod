import unittest,json
from pathlib import Path
D=Path(__file__).resolve().parent
class Linked(unittest.TestCase):
    def test_join(self):
        import linked
        cases=linked.evidence();a=json.loads((D/'archive.json').read_bytes())['rows'];r=linked.join(cases,a)
        self.assertEqual((r['sources'],r['rules'],r['calls']),(44,268,384))
        with self.assertRaises(ValueError):linked.join(cases+cases[:1],a)
        with self.assertRaises(ValueError):linked.join(cases[:-1],a)
        cases[0]['sha']=cases[-1]['sha']
        with self.assertRaises(ValueError):linked.join(cases,a)
    def test_inputs_not_only_hash(self):
        import linked
        cases=linked.evidence();a=json.loads((D/'archive.json').read_bytes())['rows'];cases[-1]['text']=cases[0]['text']
        with self.assertRaises(ValueError):linked.join(cases,a)
