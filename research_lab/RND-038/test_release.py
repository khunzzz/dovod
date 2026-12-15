import unittest
import sys
import tempfile
from pathlib import Path

D = Path(__file__).resolve().parent
sys.path.insert(0, str(D))


class Release(unittest.TestCase):
    def test_unlisted_and_changed(self):
        self.assertTrue((D / 'verify.py').is_file(), 'no verifier')
        import verify
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / 'a').write_bytes(b'')
            (p / 'SHA256SUMS').write_text('e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  a\n')
            verify.check(p)
            (p / 'other.pdf').touch()
            with self.assertRaisesRegex(ValueError, 'inventory'):
                verify.check(p)
            (p / 'other.pdf').unlink()
            (p / 'a').write_bytes(b'different')
            with self.assertRaisesRegex(ValueError, 'digest'):
                verify.check(p)

    def test_joins(self):
        import verify
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / 'index.csv').write_bytes(b'')
            with self.assertRaisesRegex(ValueError, 'index.csv'):
                verify.compare(p, {'index.csv': b'not empty'})


if __name__ == '__main__':
    unittest.main()
