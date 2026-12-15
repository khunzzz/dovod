import unittest,copy
class Join(unittest.TestCase):
    def test_scope(self):
        import joint as j
        records=j.join();self.assertEqual(len(records),108)
        self.assertEqual(len({r['sha'] for r in records}),102)
        self.assertTrue(all(r['warnings']==0 for r in records))
    def test_misjoin(self):
        import joint as j
        s=j.inputs()
        for f,x in [('fixed','public'),('source',''),('acir','')]:
            r=copy.deepcopy(s);r['roster'][0][f]=x
            with self.assertRaises(ValueError):j.join(r)
        for f in ('status','roles'):
            r=copy.deepcopy(s);r['roster'][-1][f].pop()
            with self.assertRaises(ValueError):j.join(r)
    def test_coefficient(self):
        import joint as j
        s=j.inputs();s['polys']['twice_3_fold']['coefficients'][0][1][0]+=1
        with self.assertRaises(ValueError):j.join(s)
    def test_warning(self):
        import joint as j
        s=j.inputs();s['diag']['a_I_2_sym_1']['err']='diagnostic'
        with self.assertRaises(ValueError):j.join(s)
