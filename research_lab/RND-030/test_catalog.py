import unittest
import identity as m


class Catalog(unittest.TestCase):
    def test_source_binding(self):
        import catalog
        rows = catalog.inputs()
        self.assertEqual(len(rows),12)
        for r,c in zip(rows,m.s.cases(),strict=True):
            self.assertEqual(set(r),{'sha','bytecode','id'})
            self.assertEqual(r['sha'],m.collect.check(m.record(c),c))

    def test_damaged_abi(self):
        import catalog
        c=m.s.cases()[0]
        row=m.record(c)
        row['artifact']['abi']['parameters'][0]['visibility']='private'
        with self.assertRaisesRegex(ValueError,'ABI'):
            catalog.bind(row,c)
