import os,unittest,json,subprocess as sp
class Native(unittest.TestCase):
    def test_both(self):
        runs=[]
        for j in [1,2]:
            q=sp.run([os.environ['DAG_CLI'],'proof-dag','--jobs',str(j)],capture_output=True,timeout=30);self.assertEqual(q.returncode,0,q.stderr[:200]);self.assertFalse(q.stderr);runs.append(q.stdout)
        self.assertEqual(runs[0],runs[1]);b=json.loads(runs[0]);self.assertEqual(len(b['programs']),80);self.assertLess(len(b['rules']),sum(len(t['refs'])for t in b['programs']))
