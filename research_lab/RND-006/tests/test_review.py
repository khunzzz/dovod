import json,os,unittest,tempfile,importlib.util
from pathlib import Path
import meter as m
class Guard(unittest.TestCase):
    def test_interrupted(self):
        self.assertTrue(hasattr(m,'Trace'),'no per-task evidence on interruption')
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'trace'
            with m.Trace(p,3) as trace:
                pool=m.Team(1).start(False)
                try:
                    pool.procs[0].terminate();pool.procs[0].join(5)
                    with self.assertRaises((OSError,EOFError,RuntimeError)):
                        m.measure(json.dumps([m.probe(4)]*3).encode(),['sat']*3,[1,2,0],'one',pool,trace)
                finally:pool.close(abort=True)
            self.assertEqual(m.recover(p,3),[None,{'state':'issued'},None])
    def test_trace(self):
        self.assertTrue(hasattr(m,'Trace'),'missing trace')
        with tempfile.TemporaryDirectory() as td:
            for mode in ['direct','one','two']:
                p=Path(td)/mode
                with m.Trace(p,2) as trace:
                    v=m.measure(json.dumps([m.probe(4),m.probe(2)]).encode(),['sat','unsat'],[1,0],mode,None,trace)
                self.assertTrue(v['complete'])
                self.assertEqual(m.recover(p,2),[dict(state='judged',result=r) for r in v['jobs']])
    def test_budget_and_sign(self):
        self.assertIsNotNone(importlib.util.find_spec('rules'),'no frozen analysis rules')
        import rules as q
        self.assertTrue(q.on_time('ok',60000000000,60));self.assertFalse(q.on_time('ok',60000000001,60))
        self.assertFalse(q.on_time('unknown',100,60));self.assertFalse(q.on_time('ok',None,60))
        rr=[(j,k,k%2==0,10,5) for j in range(3) for k in range(6)]
        a=q.primary(rr,True);self.assertEqual(a['verdict'],'gain');self.assertEqual(a['interval'],[2.,2.]);self.assertEqual(a['delta_ns'],5)
        self.assertEqual(q.primary(rr,False)['verdict'],'incomplete')
        self.assertEqual(q.primary(rr[1:],True)['verdict'],'incomplete')
        self.assertEqual(q.primary(rr[:-1]+rr[:1],True)['verdict'],'incomplete')
        self.assertEqual(q.primary([(j,k,b,2 if b else 1,1) for j,k,b,*_ in rr],True)['verdict'],'undetermined')
        self.assertEqual(q.primary([(j,k,b,5,10) for j,k,b,*_ in rr],True)['verdict'],'slowdown')
        self.assertEqual(q.p95(list(range(18))),17)
