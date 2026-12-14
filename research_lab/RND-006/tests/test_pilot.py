import unittest,importlib.util
class Pilot(unittest.TestCase):
    def test_preliminary(self):
        self.assertIsNotNone(importlib.util.find_spec('pilot'),'no pilot runner')
        import pilot
        cases=list(pilot.grid());self.assertEqual(len(cases),64)
        self.assertEqual({t['shape'] for t,e in cases},{'path'})
        self.assertEqual(len({(t['id'],e) for t,e in cases}),64)
        result=pilot.trial(*cases[0]);self.assertEqual(result['status'],'ok',result)
        self.assertIn(result['response']['status'],('sat','unsat'))
        self.assertGreater(result['wall_ns'],result['response']['check_ns'])
