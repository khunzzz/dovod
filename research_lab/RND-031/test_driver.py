import unittest
import os
import subprocess as sp


class Driver(unittest.TestCase):
    def test_exact_input(self):
        exe=os.environ['PRINT_AST']
        for args,length in [([],0),(['unknown'],0),(['normal'],1048575),(['comptime'],1048577)]:
            r=sp.run([exe,*args],input=bytes(length),capture_output=True,timeout=10)
            self.assertEqual(r.returncode,2)
            self.assertFalse(r.stdout)
            self.assertTrue(r.stderr)
