import unittest
from pathlib import Path
import tempfile
import shutil


class Producer(unittest.TestCase):
    def test_parent_source(self):
        import join,verify
        self.assertEqual(verify.provenance(join.Archive()),2)
        with tempfile.TemporaryDirectory() as t:
            d=Path(t)/'RND-028'
            d.mkdir()
            for name in ('audit.py','inputs.py'):
                shutil.copyfile(join.D.parent/'RND-028'/name,d/name)
            a=d/'audit.py'
            original=a.read_bytes()
            self.assertIn(b'--no-refine',original)
            a.write_bytes(original.replace(b'--no-refine',b'--different'))
            with self.assertRaisesRegex(ValueError,'audit.py'):
                verify.provenance(join.Archive(d.parent))
            a.write_bytes(original)
            (d/'inputs.py').write_bytes(b'')
            with self.assertRaisesRegex(ValueError,'inputs.py'):
                verify.provenance(join.Archive(d.parent))
