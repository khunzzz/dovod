import unittest,importlib.util,tempfile
from pathlib import Path
class Setup(unittest.TestCase):
    def test_pinned_release(self):
        self.assertIsNotNone(importlib.util.find_spec('prepare6'),'missing isolated runtime reproducer')
        import prepare6 as p
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'tools'
            with self.assertRaises(ValueError):p.extract('shared.zip',b'wrong',out)
            self.assertFalse(out.exists())
            for name in ('shared.zip','cvc5.zip'):
                p.extract(name,(p.D/'tools'/name).read_bytes(),out)
            self.assertTrue(p.accepted(out))
            self.assertTrue((out/'cvc5').stat().st_mode&0o100)
            with self.assertRaises(FileExistsError):p.extract('shared.zip',(p.D/'tools/shared.zip').read_bytes(),out)
