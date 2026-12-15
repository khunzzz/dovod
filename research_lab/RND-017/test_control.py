import unittest
class Control(unittest.TestCase):
    def test_control(self):
        import control as c, batch as b
        self.assertEqual(list(c.PIN),[32])
        self.assertEqual(c.CMD,b.CMD+['-Zenums'])
        self.assertEqual(c.data_hash(b.D/'data'),c.PRIMARY)
        self.assertEqual(c.plan()['points']['32'],b.protocol()['points']['32'])
        self.assertNotIn('-Zenums',b.CMD)
