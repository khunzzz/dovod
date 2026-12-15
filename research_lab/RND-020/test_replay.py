import unittest
class Replay(unittest.TestCase):
    def test_polys(self):
        import trial
        a=trial.expected('twice_3_fold',2)
        self.assertEqual(a[0],[2,53,7,52]);self.assertEqual(a[1],[2,7])
    def test_counts(self):
        import trial
        m=trial.reference();self.assertEqual(len(m),24);self.assertEqual(sum(len(x) for x in m.values()),102)
    def test_wrong_channels(self):
        import trial,json,copy
        a=next(r for r in trial.items()if r['id']=='one_1_fold');d=trial.D/'runs'/a['id'];base=json.loads((d/'plain.json').read_bytes());new=json.loads((d/'proof.json').read_bytes());trial.compare(a,base,new)
        for k in ['checks','id','sha']:
            v=copy.deepcopy(new);v['composition_replay'][k]=None
            with self.assertRaises(ValueError):trial.compare(a,base,v)
        v=copy.deepcopy(new);v['summary']['unknown']=0
        with self.assertRaises(ValueError):trial.compare(a,base,v)
