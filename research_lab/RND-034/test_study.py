import unittest


class Recount(unittest.TestCase):
    def test_primary(self):
        import study
        results=study.compute()
        summary=results['summary']
        self.assertEqual(summary['positions'],526)
        self.assertEqual(summary['structural'],258)
        self.assertEqual(summary['definitions'],76)
        self.assertEqual(summary['arity']['1']['positions'],78)
        self.assertEqual(summary['arity']['2']['positions'],448)
        for v in summary['arity'].values():
            self.assertLessEqual(v['lower'],v['upper'])
            self.assertLessEqual(v['upper'],v['structural'])
            self.assertLessEqual(v['lower'],v['control'])
            self.assertEqual(len(v['observations']),7)

    def test_independent(self):
        import study
        import forms as m
        rules=study.graph()['rules']
        for k,r in enumerate(rules):
            xs=[3,11][:r['arity']]
            self.assertEqual(study.numeric(rules,k,xs),m.execute(rules,k,xs,m.Numbers()))
