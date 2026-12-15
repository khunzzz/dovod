import unittest
class Native(unittest.TestCase):
    def test_command(self):
        import subprocess as sp,os,json
        exe=os.environ.get('R25_CLI')
        if not exe:self.skipTest('native only')
        a=[]
        for j in (1,2):
            r=sp.run([exe,'proof-batch','--jobs',str(j)],capture_output=True,timeout=20)
            self.assertEqual(r.returncode,0,r.stderr);self.assertFalse(r.stderr);q=json.loads(r.stdout);self.assertEqual(len(q),36);self.assertEqual(sum(len(x['checks'])for x in q),150);a.append(r.stdout)
        self.assertEqual(a[0],a[1])
    def test_refuse(self):
        import subprocess as sp,os
        exe=os.environ.get('R25_CLI')
        if not exe:self.skipTest('native only')
        for flags in (['--jobs','0'],['--jobs','3'],['--rounds','0'],['--rounds','33'],['other.json']):
            r=sp.run([exe,'proof-batch',*flags],capture_output=True,timeout=20);self.assertNotEqual(r.returncode,0);self.assertFalse(r.stdout)
