import unittest


class Counting(unittest.TestCase):
    def test_distributions(self):
        import exact,budget,journal
        _,pairs=journal.settings(journal.Archive())
        summary,rows=budget.profiles(pairs)
        self.assertEqual(exact.derive(pairs),sorted(rows))
        self.assertEqual(len(summary),82)
        self.assertEqual(len(rows),len(set(tuple(r[:5]) for r in rows)))

    def test_break_assumptions(self):
        import exact,journal
        _,pairs=journal.settings(journal.Archive())
        for r in pairs:
            if r['hint'] and r['enums'] and not r['standard']:
                r['hint']=False
                break
        with self.assertRaisesRegex(ValueError,'hint'):
            exact.derive(pairs)
