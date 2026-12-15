import unittest
from pathlib import Path


class Link(unittest.TestCase):
    def test_dependency_selection(self):
        import rebuild
        a={'reason':'compiler-artifact','target':{'name':'arbitrary'},'filenames':['/libarbitrary-x.rlib','/libarbitrary-x.rmeta']}
        b={'reason':'compiler-artifact','target':{'name':'noir_ast_fuzzer'},'filenames':['/libnoir_ast_fuzzer-y.rlib']}
        self.assertEqual(rebuild.libraries([a,b])['arbitrary'],Path('/libarbitrary-x.rlib'))
        with self.assertRaisesRegex(ValueError,'arbitrary'):
            rebuild.libraries([b])
        with self.assertRaisesRegex(ValueError,'arbitrary'):
            rebuild.libraries([a,b,dict(a,filenames=['/other.rlib'])])
