from pathlib import Path
import sys
import tempfile
import unittest

D = Path(__file__).resolve().parent
sys.path.insert(0, str(D))


class Capture(unittest.TestCase):
    def test_arguments(self):
        self.assertTrue((D/'capture.py').exists(), 'missing capture')
        import capture
        self.assertEqual(capture.ARGS, ['scan', 'control.json', '--fixed', 'all-params',
                         '--targets', 'all', '--format', 'json', '--no-solve', '--no-refine'])

    def test_unpinned(self):
        import capture
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)/'runs'
            with self.assertRaisesRegex(ValueError, 'binary'):
                capture.run(Path(__file__), out)
            self.assertFalse(out.exists())

    def test_order(self):
        import series
        rows, _ = series.roster()
        passes = series.passes(rows)
        self.assertEqual([r['wire'] for r in passes['unique']],
                         list(dict.fromkeys(r['wire'] for r in rows))[::-1])
        self.assertEqual(passes['full'], rows)


if __name__ == '__main__':
    unittest.main()
