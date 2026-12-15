import unittest,copy,json
class Positive(unittest.TestCase):
    def test_domain(self):
        import closed as c
        cases,ids=c.domain();self.assertEqual((len(cases),len(ids)),(60,57))
        self.assertEqual(sum(len(v[1]) for v in cases.values()),328)
        self.assertEqual(sum(len(cases[k][1]) for k in ids),322)
    def test_order(self):
        import closed as c
        jobs=c.schedule();self.assertEqual(len(jobs),52)
        for w in (1,2):
            self.assertEqual(sum(t==1 for u,j,t in jobs[::2] if u==w and j>=0),6)
    def test_wrong_reference(self):
        import closed as c
        cases,_=c.domain();key='I_2_sym_4';report=json.loads((c.HERE/'pilot.json').read_bytes())
        c.check(key,report,cases[key][1]);bad=copy.deepcopy(report)
        bad['programs'][0]['circuits'][0]['targets'][-1]['witness_index']=1
        with self.assertRaises(ValueError):c.check(key,bad,cases[key][1])
        report['programs'][0]['circuits'][0]['variables']['intermediates']['checked']=0
        with self.assertRaises(ValueError):c.check(key,report,cases[key][1])
