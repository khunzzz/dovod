import unittest
from pathlib import Path
import tempfile
import hashlib
import copy
import json


class Package(unittest.TestCase):
    def test_inventory(self):
        import verify
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            f=root/'x'
            f.write_bytes(b'abc')
            m=root/'SHA256SUMS'
            line=hashlib.sha256(b'abc').hexdigest()+'  x\n'
            m.write_text(line)
            self.assertEqual(verify.inventory(root),1)
            m.write_text(line+line)
            with self.assertRaisesRegex(ValueError,'manifest'):
                verify.inventory(root)
            m.write_text(line)
            f.write_bytes(b'bc')
            with self.assertRaisesRegex(ValueError,'x'):
                verify.inventory(root)
            f.unlink()
            f.symlink_to(m)
            with self.assertRaisesRegex(ValueError,'symlink'):
                verify.inventory(root)

    def test_corrupted_certificate(self):
        import evidence as e
        a=json.loads((e.D/'proof.json').read_bytes())
        e.verify(a)
        for f in ('degree','witness','difference','coefficients','separating_input'):
            b=copy.deepcopy(a)
            b['records'][0]['coordinates'][0][f]=[99]
            with self.assertRaisesRegex(ValueError,'certificate mismatch'):
                e.verify(b)
        for f in ('wire','mask','arity'):
            b=copy.deepcopy(a)
            b['records'][1][f]=None
            with self.assertRaisesRegex(ValueError,'certificate mismatch'):
                e.verify(b)
