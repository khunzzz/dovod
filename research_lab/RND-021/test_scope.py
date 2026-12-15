import unittest
class Scope(unittest.TestCase):
    def test_reduced(self):
        import frozen as f
        rows=f.project();self.assertEqual(len(rows),24)
        for r in rows:self.assertEqual(set(r),{'id','sha','bytecode'})
        self.assertEqual(len(set(r['sha'] for r in rows)),24)
    def test_locked(self):
        import frozen as f
        rows=f.project();f.validate(rows)
        for name,val in [('trace',[]),('coefficients',[]),('id','other'),('bytecode',rows[-1]['bytecode'])]:
            with self.assertRaises(ValueError):f.validate([dict(rows[0],**{name:val})]+rows[1:])
