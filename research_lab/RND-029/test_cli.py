import unittest,subprocess as sp,os,json
class CLI(unittest.TestCase):
    def test_mode(self):
        q=sp.run([os.environ['SCHEMA_CLI'],'proof-dag','--templates','--jobs','2'],capture_output=True,timeout=60);self.assertEqual(q.returncode,0,q.stderr[:150]);r=json.loads(q.stdout);self.assertEqual(len(r['instances']),136);self.assertLess(len(r['templates']),136);self.assertEqual(len(r['programs']),80)
