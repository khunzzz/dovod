import json
import os
import subprocess as sp
import unittest


class Native(unittest.TestCase):
    def test_packet(self):
        outputs=[]
        for j in (1,2):
            p=sp.run([os.environ['CLASS_CLI'],'proof-dag','--classes','--jobs',str(j)],capture_output=True,timeout=35)
            self.assertEqual(p.returncode,0,p.stderr[:250])
            self.assertEqual(p.stderr,b'')
            packet=json.loads(p.stdout)
            self.assertEqual([len(g['rows'])for g in packet['groups']],[78,448])
            self.assertEqual([len(g['representatives'])for g in packet['groups']],[32,86])
            outputs.append(p.stdout)
        self.assertEqual(*outputs)

    def test_conflicts(self):
        for args in (['--templates'],['--jobs','0'],['--jobs','3'],['external.json']):
            p=sp.run([os.environ['CLASS_CLI'],'proof-dag','--classes',*args],capture_output=True,timeout=30)
            self.assertEqual(p.returncode,2)
            self.assertFalse(p.stdout)
            self.assertTrue(p.stderr)
