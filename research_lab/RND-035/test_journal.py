import unittest


class Evidence(unittest.TestCase):
    def test_pairs(self):
        import journal
        stats,rows=journal.settings(journal.Archive())
        self.assertEqual(len(rows),64)
        self.assertEqual(stats['all']['texts'],50)
        self.assertEqual(stats['all']['paired_successes'],24)
        self.assertEqual(stats['hint']['paired_successes'],0)
        self.assertEqual(stats['hint']['calls'],100)
        self.assertEqual(stats['standard']['missing_second'],64)
        self.assertEqual(stats['after_failure']['calls'],104)

    def test_distinguish_failures(self):
        import journal
        for rc in (None,-1,2,0):
            with self.assertRaisesRegex(ValueError,'status'):
                journal.validate_outcome(dict(rc=rc,artifact=None))
        self.assertFalse(journal.validate_outcome(dict(rc=1,artifact=None)))
