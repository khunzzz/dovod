import unittest
class Joint(unittest.TestCase):
    def test_base(self):
        import joint
        records,targets=joint.reconcile(*joint.load())
        self.assertEqual((len(records),len(targets)),(60,328))
        self.assertEqual(sum(t['representative'] for t in targets),322)
        self.assertEqual(sum(t['holdout'] for t in targets),133)
        self.assertFalse(any('warning_count' in t for t in targets))
    def test_duplicated_id(self):
        import joint
        a,b,d=joint.load();a[-1]=a[0]
        with self.assertRaises(ValueError):joint.reconcile(a,b,d)
    def test_lost_target(self):
        import joint
        a,b,d=joint.load();d[0]['programs'][0]['circuits'][0]['targets'].pop()
        with self.assertRaises(ValueError):joint.reconcile(a,b,d)
    def test_wrong_category(self):
        import joint
        a,b,d=joint.load();d[0]['programs'][0]['circuits'][0]['targets'][0]['category']='other'
        with self.assertRaises(ValueError):joint.reconcile(a,b,d)
    def test_mixed(self):
        import joint
        a,b,d=joint.load();a[0]['ref']=a[-1]['ref']
        with self.assertRaises(ValueError):joint.reconcile(a,b,d)
    def test_scope(self):
        import joint
        a,b,d=joint.load();d[0]['fixed_mode']='public'
        with self.assertRaises(ValueError):joint.reconcile(a,b,d)
