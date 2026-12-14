"""Correctness only: no elapsed times from these tests enter results."""
import unittest,importlib.util,os,multiprocessing as mp
import identities as m

class Tests(unittest.TestCase):
    def test_runner(self):
        self.assertIsNotNone(importlib.util.find_spec('team'),'parallel verifier not implemented')
        from team import Team,keys,serial,heaviest
        rows=m.corpus();tasks=keys(rows,1);self.assertEqual(len(tasks),60)
        expected=serial(rows,tasks);self.assertEqual(expected,tuple((k,True) for k in tasks))
        self.assertEqual(rows[heaviest(rows)]['id'],'I_7_sym_16')
        before={p.pid for p in mp.active_children()}
        with Team(rows,2) as team:
            self.assertEqual(len(set(team.pids)),2)
            for mode in ('static','p1','p8','p32','one'):
                result,stats=team.batch(tasks,mode)
                self.assertEqual(result,expected)
                self.assertEqual(sum(s['items'] for s in stats),60)
                if mode=='static':self.assertEqual([s['items'] for s in stats],[30,30])
                if mode=='one':self.assertEqual(len(stats),1)
            valid,stats=team.split(heaviest(rows))
            self.assertTrue(valid);self.assertEqual(len(stats),2)
        self.assertEqual({p.pid for p in mp.active_children()},before)
    def test_failure(self):
        self.assertIsNotNone(importlib.util.find_spec('team'),'worker exception path missing')
        from team import Team,keys,WorkerFailure
        rows=m.corpus();tasks=keys(rows,1);before={p.pid for p in mp.active_children()}
        with self.assertRaises(WorkerFailure):
            with Team(rows,2) as team:team.batch(tasks,'p8',fail_at=rows[7]['id'])
        self.assertEqual({p.pid for p in mp.active_children()},before)
        rows[4]['f'][0]+=1
        with self.assertRaises(ValueError):
            with Team(rows,2) as team:team.batch(tasks,'static')
        self.assertEqual({p.pid for p in mp.active_children()},before)
if __name__=='__main__':unittest.main()
