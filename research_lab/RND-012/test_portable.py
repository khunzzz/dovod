"""Portable counterparts of the three tests requiring prior campaign directories."""
from pathlib import Path
import unittest,json,hashlib
import study
D=Path(__file__).resolve().parent

def get():
    data=(D/'inputs.json').read_bytes()
    if hashlib.sha256(data).hexdigest()!='4aac5843d33b414fb7681de16b3c5e4bb8d1d0e272e415933880391eef1e4eb1':raise ValueError('inputs')
    return json.loads(data)
class Inputs(unittest.TestCase):
    def test_inputs(self):
        rows=get();study.validate(rows);self.assertEqual(len(rows),108);self.assertEqual(sum(len(r['points']) for r in rows),830)
        self.assertEqual(sum('z' in p['input'] for r in rows for p in r['points']),310)
    def test_missing(self):
        with self.assertRaises(ValueError):study.validate(get()[:-1])
    def test_changed(self):
        rows=get();rows[1]['points'][0]['y']+=1
        with self.assertRaises(ValueError):study.validate(rows)
