import unittest,importlib.util,os,tempfile
from pathlib import Path
class Native(unittest.TestCase):
    def test_controls(self):
        self.assertIsNotNone(importlib.util.find_spec('run_study'),'runner not built')
        import run_study as r
        with self.assertRaises(ValueError):r.output_value('no value')
        with self.assertRaises(ValueError):r.count('no row')
        if os.getenv('NARGO'):
            with tempfile.TemporaryDirectory() as d:
                row=r.pair(('I',2,'sym',2),Path(d),r.tool())
                self.assertEqual(row['status'],'ok',row.get('error'))
                self.assertEqual(len(row['observations']),4)
                for k in 'ABC':self.assertTrue(row['variants'][k]['ops']>0)
if __name__=='__main__':unittest.main()
