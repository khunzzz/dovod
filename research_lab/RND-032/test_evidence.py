import copy
import unittest


class Evidence(unittest.TestCase):
    def test_binding(self):
        import evidence as e
        case=(13,2,'quadratic')
        row=e.read(case)
        t=e.expected(row,case)
        self.assertEqual(t['mask'],2)
        self.assertEqual([p['degree'] for p in t['coordinates']],[2,0,2])
        self.assertEqual(t['coordinates'][2]['coefficients'],[15,-3,3])
        self.assertEqual(t['coordinates'][2]['difference'],[0,6])
        self.assertEqual(t['coordinates'][0]['separating_input'],2)
        self.assertIsNone(t['coordinates'][1]['separating_input'])
        for kind in ('print','source','vm','abi','digest','order','scan'):
            r=copy.deepcopy(row)
            if kind=='print': r['compile']['out']=r['compile']['out'].replace('w0*w0','w0',1)
            if kind=='source': r['source']+=' '
            if kind=='vm': r['vm'][2]['process']['out']=r['vm'][0]['process']['out']
            if kind=='order': r['vm'].reverse()
            if kind=='digest':r['wire']='0'*64
            if kind=='abi':r['artifact']['abi']['parameters'][0]['visibility']='private'
            if kind=='scan':r['scan_input']='1'*64
            with self.assertRaises(ValueError,msg=kind):e.expected(r,case)

    def test_denominators(self):
        import evidence as e
        s=e.stats()
        self.assertEqual(s['with_input'],28)
        self.assertEqual(s['with_input_slots'],84)
        self.assertEqual(s['same01'],60)
        self.assertEqual(s['same012'],36)
        self.assertEqual(s['no_input_slots'],6)
        self.assertEqual(s['false01'],24)
        self.assertEqual(s['false012'],0)
        self.assertEqual(s['two_point_counts']['0:2'],0)
        self.assertEqual(s['two_point_counts']['0:1'],24)
