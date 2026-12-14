import unittest, itertools, json, subprocess, sys
from pathlib import Path
D=Path(__file__).resolve().parents[1]
class Probe(unittest.TestCase):
    def test_actual_ff(self):
        self.assertTrue((D/'smoke.py').is_file(),'missing cvc5 FF probe')
        d=json.loads(subprocess.check_output([sys.executable,'-B','smoke.py'],cwd=D,timeout=25))
        for r in d['runs']:
            roots=[x for x in range(5) if x*x%5==r['a']]
            self.assertEqual(r['answer'],'sat' if roots else 'unsat')
            self.assertEqual(r['roots'],roots)
        self.assertEqual({(r['mode'],r['a']) for r in d['runs']},set(itertools.product(('gb','split'),(2,4))))
        self.assertIn('1.3.1',d['version'])
