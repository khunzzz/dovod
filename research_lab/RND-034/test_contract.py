import copy
import unittest


class Contract(unittest.TestCase):
    def test_reference(self):
        import contract
        a=contract.reference()
        self.assertEqual(len(a['groups']),2)
        for g in a['groups']:
            self.assertTrue(g['rows'])
            self.assertEqual(len(g['representatives']),len(set(r['value'] for r in g['representatives'])))
            self.assertEqual([g['rows'][r['first']]['class']for r in g['representatives']],list(range(len(g['representatives']))))
        for field in ['class','wire','function','witness','step','rule']:
            q=copy.deepcopy(a)
            q['groups'][1]['rows'][0][field]=None
            with self.assertRaisesRegex(ValueError,'packet'):contract.check(q,a)
        for field in ('first','value'):
            q=copy.deepcopy(a)
            q['groups'][0]['representatives'][0][field]=None
            with self.assertRaisesRegex(ValueError,'packet'):contract.check(q,a)
        q=copy.deepcopy(a);q['groups'][0]['rows'].pop()
        with self.assertRaisesRegex(ValueError,'packet'):contract.check(q,a)

    def test_counts(self):
        import contract
        a=contract.reference()
        for group in a['groups']:
            self.assertGreater(group['unshared_calls'],group['calls'])
            self.assertGreater(group['unshared_roots'],group['roots'])
