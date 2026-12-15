import unittest
import identity as m


class Inverses(unittest.TestCase):
    def test_pair_matrix(self):
        import pairs
        rows=pairs.matrix()
        self.assertEqual(len(rows),12)
        self.assertTrue(all(len(r)==12 for r in rows))
        self.assertEqual(sum(map(sum,rows)),14)
        self.assertEqual(rows[3],rows[6])
        self.assertEqual([i for i,v in enumerate(rows[0]) if v],[9])

    def test_certificate(self):
        import pairs,copy
        packet=pairs.expected()
        for field in ('missing','swap','wire','degree','constant','inverse','version'):
            item=copy.deepcopy(packet)
            rows=item['records']
            if field=='missing':item['inverse_matches'][3].pop()
            if field=='swap':rows.reverse()
            if field=='wire':rows[0]['wire']=rows[1]['wire']
            if field=='degree':rows[0]['degree']=2
            if field=='constant':rows[0]['forward'][0][0][-1]+=1
            if field=='inverse':rows[0]['inverse']=rows[0]['forward']
            if field=='version':item['version']='wrong'
            with self.assertRaisesRegex(ValueError,'certificate'):
                pairs.verify(item)

    def test_shear(self):
        import pairs
        data=pairs.classes()
        self.assertEqual(data['equal_functions'],1)
        self.assertEqual(data['point_separates'],10)
        self.assertEqual(data['degree_bound'],9)
