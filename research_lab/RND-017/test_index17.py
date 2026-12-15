import unittest,csv,json,io
class Registry(unittest.TestCase):
    def test_provenance(self):
        import index17 as i
        rows=i.merge(i.read_old(),i.read_new());self.assertEqual(len(rows),220)
        self.assertEqual(sum(bool(r['acir_sha'])for r in rows),160)
        k=next(r for r in rows if r['id']=='32_sample')
        self.assertEqual((k['standard_outcome'],k['acir_state']),('feature_required','control_enums'))
        self.assertEqual(sum(r['acir_state']=='not_measured' for r in rows),60)
    def test_joins(self):
        import index17 as i
        base=i.read_old();new=i.read_new()
        for variant in [new[:-1],new+new[:1]]:
            with self.assertRaises(ValueError):i.merge(base,variant)
        new[0]['source_sha256']=new[1]['source_sha256']
        with self.assertRaises(ValueError):i.merge(base,new)
