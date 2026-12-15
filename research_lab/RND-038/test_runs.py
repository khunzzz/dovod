import unittest
import sys
from pathlib import Path

D = Path(__file__).resolve().parent
sys.path.insert(0, str(D))
import corpus


class Runs(unittest.TestCase):
    def test_schedule(self):
        self.assertTrue((D / 'runs.py').is_file(), 'no runner')
        import runs
        rows = list(runs.schedule(False))
        self.assertEqual(len(set((k, m) for k, m, _ in rows)), 128)
        self.assertEqual(list(runs.schedule(True)), rows[::-1])
        self.assertEqual(rows[0][:2], ('r31_00_normal', 'standard'))
        self.assertEqual(rows[-1][:2], ('r31_31_comptime', 'enums'))
        self.assertEqual(rows[0][2], corpus.inputs()[1]['r31_00_normal'])

    def test_exits(self):
        import runs
        self.assertEqual(runs.status(1, None, 'Aborting due to 1 previous error\n'), 'rejected')
        for rc, obj in [(1, {}), (0, None), (-9, None), (None, None), (2, None), (False, {})]:
            with self.assertRaises(ValueError):
                runs.status(rc, obj, 'other')
        with self.assertRaises(ValueError):
            runs.status(1, None, 'environment failure')

    def test_binary(self):
        import runs
        with self.assertRaisesRegex(ValueError, 'nargo'):
            runs.binary(Path(__file__))


if __name__ == '__main__':
    unittest.main()
