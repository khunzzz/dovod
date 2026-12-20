"""Independent checks for the arithmetic source harness."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import source


class Source(unittest.TestCase):
    def test_minors(self):
        for n in (2, 8, 33, 48):
            _, text = source.lagrange(n)
            terms = text.split('{\n    ')[1].split('\n}')[0].split(' +\n    ')
            self.assertEqual(len(terms), n*(n-1)//2)
            self.assertEqual(set(terms), {
                f'(x[{i}]*y[{j}] - x[{j}]*y[{i}]) * (x[{i}]*y[{j}] - x[{j}]*y[{i}])'
                for j in range(1, n) for i in range(j)
            })
            inputs, outputs = source.layout(f'lagrange_{n}')
            self.assertEqual(outputs, 1)
            self.assertEqual([(a['witness'], a['index'], a['name']) for a in inputs],
                             [(i, i % n, 'xy'[i//n]) for i in range(2*n)])

    @unittest.skipUnless(os.getenv('DOVOD') and os.getenv('NARGO'), 'needs DOVOD and NARGO')
    def test_lagrange_with_distinct_forms(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)/'gram'
            gram, formula = source.lagrange(33)
            self.nargo = Path(os.environ['NARGO']).resolve()
            a = source.compile_case(self, d, gram)
            ref = d/'minors.nr'
            ref.write_text(formula + '\n')
            result = source.check(os.environ['DOVOD'], a, ref, source.layout('lagrange_33'))
            self.assertEqual(result['definitions'], 3)
            self.assertEqual(result['outputs'], 1)

            # Deleting the last minor changes the formula, even if the
            # certificate is rebound to the new reference bytes.
            cmd = [os.environ['DOVOD'], 'proof', 'source', a, ref]
            proof = json.loads(subprocess.check_output(cmd, timeout=30))
            ref.write_text(formula.rsplit(' +\n    ', 1)[0] + '\n}\n')
            proof['statement']['source_sha256'] = hashlib.sha256(ref.read_bytes()).hexdigest()
            rejected = subprocess.run([*cmd, '--verify', '-'], input=json.dumps(proof),
                                      capture_output=True, timeout=30, text=True)
            self.assertEqual(rejected.returncode, 1)
            self.assertFalse(rejected.stdout)
            self.assertIn('source identity unproved for w66', rejected.stderr)
