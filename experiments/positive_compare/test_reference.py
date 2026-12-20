"""Cross-check the reference corpus and case ordering."""
import hashlib
import json
import os
import subprocess
from pathlib import Path
import unittest

import reference


class Reference(unittest.TestCase):
    def test_examples(self):
        cases = list(reference.examples())
        self.assertEqual(len({name for name, _, _ in cases}), 50)
        specs = {name: s for name, _, s in cases}
        folder = Path(__file__).resolve().parents[2] / 'examples/certificates/specs'
        for name in ['div_u8', 'div_u128', 'nested_u128']:
            self.assertEqual(json.loads((folder / f'{name}.json').read_text()), specs[name])
        for spec in specs.values():
            self.assertEqual(len(spec['cases']), 1 << len(spec['selectors']))
        self.assertEqual(sum(len(s['cases']) for s in specs.values()), 75)

    def test_operands_and_results(self):
        for name, _, spec in reference.examples():
            for mask, case in enumerate(spec['cases']):
                x, y, z = 213, 11, 5
                values = {'x': x, 'y': y, 'z': z}
                values.update({f'x{i}': 213 if i == 0 else 2 for i in range(17)})
                for n, d, q, r in case['divisions']:
                    values[q], values[r] = divmod(values[n], values[d])
                outputs = [values[a] for a, _ in case['outputs']]
                kind = name.split('_')[0]
                if kind.startswith('cascade'):
                    n = 213
                    for i in range(int(kind[7:])):
                        n = n % 2 if i % 2 else n // 2
                    self.assertEqual(outputs, [n])
                else:
                    expected = {'div': [x//y], 'rem': [x%y], 'both': [x//y, x%y],
                                'chain': [(x//y)//z], 'branch': [x//y if mask else z],
                                'select': [x//y if mask else x//z],
                                'nested': [[x//z, z, x//z, x//y][mask]]}
                    self.assertEqual(outputs, expected[kind])

    @unittest.skipUnless(os.environ.get('DOVOD'), 'set DOVOD for live equivalence replay')
    def test_equivalent_branch_order(self):
        folder = Path(__file__).resolve().parents[2] / 'examples/certificates'
        spec = folder/'specs/nested_u128.json'
        reference_spec = json.loads(spec.read_text())
        previous = None
        for name in ['nested_u128', 'reordered_u128']:
            artifact = folder/f'{name}.json'
            cmd = [os.environ['DOVOD'], 'proof', 'reference', artifact, '--spec', spec]
            proof = subprocess.check_output(cmd, timeout=30)
            verify = [*cmd, '--verify', '-']
            r = json.loads(subprocess.check_output(verify, input=proof, timeout=30))
            self.assertEqual(r['status'], 'verified')
            self.assertEqual(r['statement']['spec'], reference_spec)
            self.assertEqual(r['statement']['artifact_sha256'], hashlib.sha256(artifact.read_bytes()).hexdigest())
            self.assertEqual(r['domain_size'], str(4 * 2**384 - 3 * 2**256))
            if previous:
                stale = subprocess.run(verify, input=previous, capture_output=True, timeout=30)
                self.assertEqual(stale.returncode, 1)
                self.assertEqual(stale.stdout, b'')
                self.assertIn(b'reference statement mismatch', stale.stderr)
            previous = proof

    @unittest.skipUnless(os.environ.get('DOVOD'), 'set DOVOD for live reference replay')
    def test_multiple_outputs(self):
        folder = Path(__file__).resolve().parents[2] / 'examples/certificates'
        spec = folder/'specs/unit_counts.json'
        artifact = folder/'unit_counts.json'
        cmd = [os.environ['DOVOD'], 'proof', 'reference', artifact, '--spec', spec]
        proof = subprocess.check_output(cmd, timeout=30)
        receipt = json.loads(subprocess.check_output([*cmd, '--verify', '-'], input=proof, timeout=30))
        self.assertEqual(receipt['status'], 'verified')
        self.assertEqual(receipt['outputs'], 3)
        self.assertEqual(receipt['domain_size'], str(2**64 * (2**64 - 1)**2))
        case = receipt['statement']['spec']['cases'][0]
        self.assertEqual(case['outputs'], [['boxes', 3], ['spare', 4], ['loose', 5]])
        values = {'total': 107, 'units_per_pack': 5, 'packs_per_box': 4}
        for n, d, q, r in case['divisions']:
            values[q], values[r] = divmod(values[n], values[d])
        self.assertEqual([values[name] for name, _ in case['outputs']], [5, 1, 2])
