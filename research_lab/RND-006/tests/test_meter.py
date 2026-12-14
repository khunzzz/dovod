import unittest,importlib.util,os,json,copy

class Gate(unittest.TestCase):
    def test_validity_not_equality(self):
        self.assertIsNotNone(importlib.util.find_spec('meter'),'no timing harness')
        import meter as m
        t=m.probe(4)
        for x in (2,3):self.assertEqual(m.judge(t,'sat',{'status':'sat','model':[x]}),'ok')
        for model in ([4],[True],[2,0],None):self.assertEqual(m.judge(t,'sat',{'status':'sat','model':model}),'invalid_model')
        self.assertEqual(m.judge(t,'sat',{'status':'unsat','model':None}),'wrong')
        self.assertEqual(m.judge(t,'unsat',{'status':'unknown (TIMEOUT)','model':None}),'timeout')
        self.assertEqual(m.judge(t,'unsat',{'status':'unknown','model':None}),'unknown')
        good=[dict(key=i,code='ok') for i in [2,1,0]]
        self.assertTrue(m.complete(good,[0,1,2]));self.assertFalse(m.complete(good[:-1]+good[:1],[0,1,2]))
        self.assertFalse(m.complete(good,[0,1,1]));self.assertFalse(m.complete(good[:-1],[0,1,2]))
    def test_real_mini(self):
        import meter as m
        jobs=[m.probe(i) for i in (4,2,2,4)]
        truth=['sat','unsat','unsat','sat'];raw=json.dumps(jobs).encode()
        for mode in ['direct','one','two']:
            for warm in [False,True]:
                n={'one':1,'two':2,'direct':0}[mode]
                pool=m.Team(n).start(True) if n and warm else None
                try:
                    row=m.measure(raw,truth,[2,0,1,3],mode,pool)
                    self.assertTrue(row['complete']);self.assertEqual(len(row['jobs']),4)
                    self.assertEqual(len({z['pid'] for z in row['jobs']}),n or 1)
                    self.assertTrue(all(z['affinity']==sorted(os.sched_getaffinity(0)) for z in row['jobs']))
                    self.assertGreater(row['wall_ns'],0)
                    self.assertTrue(all(row['start']<=z['check_start']<z['check_start']+z['check_ns']<=z['end']<=row['end'] for z in row['jobs']))
                    self.assertEqual(row['wall_ns'],row['end']-row['start'])
                finally:
                    if pool:pool.close()
