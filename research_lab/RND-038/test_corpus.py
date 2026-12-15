import unittest
from pathlib import Path

D = Path(__file__).resolve().parent


class Corpus(unittest.TestCase):
    def test_frozen_inputs(self):
        self.assertTrue((D / 'corpus.py').is_file(), 'no corpus reader')
        import corpus
        old, texts = corpus.inputs()
        self.assertEqual(len(old), 365)
        self.assertEqual(set(texts), {f'r31_{i:02}_{m}' for i in range(32)
                                     for m in ('normal', 'comptime')})
        self.assertEqual(len(set(texts.values())), 64)
        self.assertEqual({r['id'] for r in old if r['acir_state'] == 'not_attempted'}, set(texts))


if __name__ == '__main__':
    unittest.main()
