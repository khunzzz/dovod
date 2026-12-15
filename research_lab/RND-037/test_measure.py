import copy
import unittest


class Integrity(unittest.TestCase):
    def test_payload(self):
        import measure as m
        import native
        from subprocess import CompletedProcess
        reference=native.expected()['B']
        m.validate(CompletedProcess([],0,reference,b''),reference)
        for code,out,err in [(1,reference,b''),(0,reference,b'x'),(0,reference[:-1],b''),(0,reference+b' ',b'')]:
            with self.assertRaises(ValueError):m.validate(CompletedProcess([],code,out,err),reference)

    def test_schedule(self):
        import measure as m
        import timing
        seq=m.schedule([0,1]);self.assertEqual(len(seq),176)
        self.assertEqual(len({tuple(r[k] for k in ('phase','block','slot','arm')) for r in seq}),176)
        self.assertEqual([r['arm'] for r in seq[16:24]],list('ABBA BAAB'.replace(' ','')))
        for i,(phase,block,slot,label) in enumerate(timing.design()):
            for pos,r in enumerate(seq[2*i:2*i+2]):
                self.assertEqual((phase,block,slot,label),(r['phase'],r['block'],r['slot'],r['label']))
                self.assertEqual(r['arm'],label[1+pos]);self.assertEqual(r['cpus'],[0,1][:int(label[0])])
        for invalid in ([1],[0,0],[1,0]):
            with self.assertRaises(ValueError):m.schedule(invalid)

    def test_readback(self):
        import measure as m
        import native
        hashes={k:native.sha(b) for k,b in native.expected().items()}
        plan=m.schedule([0,1]);logs=[dict(r,ns=10,code=0,stdout=hashes[r['arm']],stderr=native.sha(b'')) for r in plan]
        self.assertEqual(len(m.recover(plan,logs,hashes)),88)
        for key,val in [('block',5),('arm','B'),('cpus',[0,1]),('ns',0),('code',1),('stdout',hashes['B']),('stderr','')]:
            bad=copy.deepcopy(logs);bad[0][key]=val
            with self.assertRaises(ValueError,msg=key):m.recover(plan,bad,hashes)
        for bad in (logs[:-1],logs+logs[:1],logs[1:]+logs[:1]):
            with self.assertRaises(ValueError):m.recover(plan,bad,hashes)
