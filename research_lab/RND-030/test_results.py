import unittest
import series as s


class Results(unittest.TestCase):
    def test_decode(self):
        import collect
        prefix='[positive] Circuit witness successfully solved\n[positive] Circuit output: '
        self.assertEqual(collect.decode(prefix+'(0, 0x0a, 23)\n'), (0,10,23))
        for text in ['(1, 2)', '(0, 0, 0, 0)', '(0, -1, 2)', f'(1, 2, {s.P})']:
            with self.assertRaises(ValueError):
                collect.decode(prefix+text+'\n')

    def test_no_substitution(self):
        import collect
        with self.assertRaisesRegex(ValueError,'source'):
            collect.check({'src':'different'},s.cases()[0])
