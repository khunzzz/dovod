import unittest,importlib.util,copy
class Replay(unittest.TestCase):
    def test_replay(self):
        self.assertIsNotNone(importlib.util.find_spec('verify'), 'offline checker missing')
        from verify import validate,load,table
        rows=load();self.assertEqual(len(rows),60);validate(rows)
        for k in ('ops','bytecode','h','output','certificate','duplicate','missing'):
            a=copy.deepcopy(rows);r=a[0]
            if k=='ops':r['variants']['C']['ops']+=1
            if k=='bytecode':r['variants']['B']['bytecode']='AAA='
            if k=='h':r['h'][0]+=1
            if k=='output':r['observations'][0]['C']+=1
            if k=='certificate':r['Q'].append([0,0,1])
            if k=='duplicate':a[-1]=a[0]
            if k=='missing':a.pop()
            with self.assertRaises((ValueError,AssertionError),msg=k):validate(a)
        self.assertEqual(table(rows)['all']['n'],60)
if __name__=='__main__':unittest.main()
