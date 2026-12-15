import hashlib
from pathlib import Path
import tempfile
import unittest


class Seal(unittest.TestCase):
    def test_manifest(self):
        import verify
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            p=d/'sample'
            p.write_bytes(b'value')
            line=hashlib.sha256(p.read_bytes()).hexdigest()+'  sample\n'
            m=d/'SHA256SUMS'
            m.write_text(line)
            self.assertEqual(verify.inventory(d),1)
            m.write_text(line*2)
            with self.assertRaisesRegex(ValueError,'manifest'):
                verify.inventory(d)
            m.write_text(line)
            p.unlink()
            p.symlink_to(m)
            with self.assertRaisesRegex(ValueError,'symlink'):
                verify.inventory(d)

    def test_relink(self):
        import verify,json
        b=json.loads((verify.D/'rebuild.json').read_bytes())
        verify.control(b)
        b['replays'].reverse()
        with self.assertRaisesRegex(ValueError,'relink'):
            verify.control(b)

    def test_pair_identity(self):
        import verify
        with self.assertRaisesRegex(ValueError,'output drift'):
            verify.require_same({(0,'normal'):(b'a',b'')},{(0,'normal'):(b'b',b'')})
