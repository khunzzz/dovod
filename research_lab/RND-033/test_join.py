import unittest
import copy


class Join(unittest.TestCase):
    def test_complete(self):
        import join
        records=join.collect(join.Archive())
        self.assertEqual(len(records),161)
        self.assertEqual(len({r['source'] for r in records}),161)
        self.assertEqual(sum(len(r['profile']) for r in records),1626)
        self.assertEqual(sum(r['mode']=='enums' for r in records),8)
        self.assertTrue(all(r['profile'] for r in records))

    def test_report(self):
        import join
        report=join.Archive().obj('RND-028/runs/HH_11_1.json')
        self.assertTrue(join.profile(report))
        for kind in ['summary','target','origin','input','missing','extra','status','role']:
            r=copy.deepcopy(report)
            c=r['programs'][0]['circuits'][0]
            t=c['targets'][0]
            if kind=='summary':r['summary']['unknown']+=1
            if kind=='target':c['targets'][1]=t
            if kind=='origin':t['origins'][0]['return_index']=2
            if kind=='input':c['fixed_witnesses']=[]
            if kind=='missing':c['targets'].pop()
            if kind=='extra':c['targets'].append(t)
            if kind=='status':t['status']='different'
            if kind=='role':t['category']='intermediate'
            with self.assertRaises(ValueError,msg=kind):join.profile(r)

    def test_dual_origin_once(self):
        import join,json
        record=join.Archive().obj('RND-023/runs/13_sample.json')
        q=json.loads(record['out'])
        self.assertEqual([item for item in join.profile(q) if item[1]==12],[(0,12,'intermediate','verified')])
        t=q['programs'][0]['circuits'][0]['targets'][-1]
        t['origins'].append(dict(kind='return_value',return_index=0))
        with self.assertRaises(ValueError):join.profile(q)

    def test_build(self):
        import join
        record=join.Archive().obj('RND-032/data/mask_13_2_quadratic.json')['compile']
        self.assertEqual(join.warning(record,'standard'),(True,0))
        for replacement in (dict(rc=1),dict(err=None),dict(args=[])):
            with self.assertRaises(ValueError):join.warning(dict(record,**replacement),'standard')
        self.assertEqual(join.warning(dict(record,err='warning: other\n'),'standard'),(False,1))
