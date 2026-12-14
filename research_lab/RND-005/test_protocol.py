import unittest,importlib.util,copy
import identities as m
class Protocol(unittest.TestCase):
    def test_payload(self):
        self.assertTrue(hasattr(m,'payload'),'missing canonical RHS')
        rows=m.corpus();r=rows[0];keys=[(0,x['id']) for x in rows];ref={x['id']:m.lhs(x) for x in rows}
        vals=[(k,m.payload(x)) for k,x in zip(keys,rows)]
        self.assertTrue(m.confirm(keys,vals,ref));bad=copy.deepcopy(rows);bad[7]['f'][0]+=1
        self.assertEqual([i for i,x in enumerate(bad) if not m.payload(x)[0]],[7])
        for changed in (vals[:-1]+vals[:1],vals[:-1],vals+vals[:1],[(keys[0],(True,()))]+vals[1:]):
            with self.assertRaises(ValueError):m.confirm(keys,changed,ref)
    def test_schedule(self):
        self.assertIsNotNone(importlib.util.find_spec('bench'),'missing protocol driver')
        import bench
        plan=bench.plan();self.assertEqual(plan,bench.plan());used=[r for r in plan if not r['warmup']]
        self.assertEqual(len(used),483);self.assertEqual(sum(r['n'] for r in used),718620)
        self.assertEqual(list(range(len(plan))),[r['index'] for r in plan])
        for case in {(r['phase'],r['n']) for r in used}:
            seq=[r for r in used if (r['phase'],r['n'])==case and r['mode']=='seq'];alt=[r for r in used if (r['phase'],r['n'])==case and r['mode'] in ('p8','split')]
            self.assertEqual(len(seq),len(alt));self.assertEqual(abs(sum(1 if a['index']<b['index'] else -1 for a,b in zip(seq,alt))),1)
    def test_worker_payload(self):
        import team
        self.assertTrue(hasattr(m,'payload'),'missing canonical RHS')
        data=m.corpus();keys=team.keys(data,1);expected={r['id']:m.lhs(r) for r in data}
        with team.Team(data,2) as pool:
            for mode in ['one','static','p1','p8','p32']:
                a,stats=pool.batch(keys,mode,ref=expected)
                self.assertEqual(a,team.serial(data,keys,ref=expected));self.assertEqual(sum(r['blocks'] for r in stats),sum(len(r['indices']) for r in stats))
            self.assertEqual(pool.split(1,full=True)[0],m.payload(data[1]))
if __name__=='__main__':unittest.main()
