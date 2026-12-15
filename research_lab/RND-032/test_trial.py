import unittest


class Format(unittest.TestCase):
    def test_field_tuple(self):
        import trial
        h='[positive] Circuit witness successfully solved\n[positive] Circuit output: '
        self.assertEqual(trial.output(h+'(0x0a, 11, 12)\n'),(10,11,12))
        for t in ('(0, 1)','(0, 0, 1, 2)','(0, -1, 2)','(0, 1, 2)\nextra'):
            with self.assertRaises(ValueError):
                trial.output(h+t+'\n')

    def test_warning(self):
        import trial
        exact='warning: Return variable contains a constant value'
        self.assertEqual(trial.warnings(exact+'\nwarning: other\n'),(1,1))
        self.assertEqual(trial.warnings('other: '+exact+'\n'),(0,0))
        self.assertEqual(trial.warnings(exact+' bad match\n'),(0,1))
