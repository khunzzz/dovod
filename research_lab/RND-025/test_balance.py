import unittest
class Balance(unittest.TestCase):
    def test_named(self):
        import balance as b
        a=[(1,2),(1,2),(1,2),(1,2)]
        self.assertEqual(b.count(a),6);self.assertEqual(b.weighted(a),6)
        a=[(1,2),(1,1)]
        self.assertEqual(b.count(a),0);self.assertEqual(b.weighted(a),0)
    def test_no_solution(self):
        import balance as b
        a=[(1,4),(1,0),(1,0),(1,0)];self.assertEqual(b.count(a),0);self.assertEqual(b.weighted(a),0)
    def test_change(self):
        import balance as b
        rows=b.headers();b.solve(rows);rows[1]['id']=rows[0]['id']
        with self.assertRaises(ValueError):b.solve(rows)
