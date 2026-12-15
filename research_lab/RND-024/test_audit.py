import unittest
class Evidence(unittest.TestCase):
    def test_shapes(self):
        import audit
        d=audit.expect('double',1,17);self.assertEqual(d[0][1],[332,35,36,2,1]);self.assertEqual(d[0][2],[17,1,1]);self.assertEqual(d[1][1],[17,1,1])
    def test_lanes(self):
        import audit
        summary=audit.check(audit.D/'runs');self.assertEqual(summary['programs'],12);self.assertEqual(summary['vm'],84)
    def test_corruption(self):
        import audit
        p=audit.D/'runs/r24_double_1_17.json';q=audit.json.loads(p.read_bytes());r=audit.json.loads(q['proof']['out']);r['composition_replay']['checks'][0]['coefficients'][0]+=1;q['proof']['out']=audit.json.dumps(r)
        with self.assertRaises(ValueError):audit.validate(('double',1,17),q,audit.catalog(audit.D/'data')[0])
