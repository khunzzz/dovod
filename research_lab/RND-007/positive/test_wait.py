import unittest,sys,subprocess as sp,os,itertools,collections
class Waiting(unittest.TestCase):
    def test_design(self):
        import waiting as w
        for cpu in [1,2]:
            orders=[o for mask,i,o in w.blocks() if mask==cpu and i>=0]
            self.assertEqual(len(orders),12)
            for p in zip(*orders):self.assertEqual(collections.Counter(p),dict.fromkeys(w.MODES,3))
            self.assertEqual(collections.Counter(t for o in orders for t in zip(o,o[1:])),dict.fromkeys(itertools.permutations(w.MODES,2),3))
    def test_io(self):
        import waiting as w
        for mode in 'PE':
            with w.Metered([sys.executable,'-IB','-c',"import sys;print(7);print(8,file=sys.stderr);sys.exit(3)"],stdout=sp.PIPE,stderr=sp.PIPE) as p:
                p.kind=mode
                self.assertEqual(p.communicate(timeout=4),(b'7\n',b'8\n'))
                self.assertEqual(p.returncode,3);self.assertGreater(p.delay_ns,0)
    def test_reap(self):
        import waiting as w
        for mode in 'PE':
            with w.Metered([sys.executable,'-IB','-c','import time;time.sleep(4)']) as p:
                p.kind=mode
                try:
                    with self.assertRaises(sp.TimeoutExpired):p.wait(timeout=.02)
                finally:p.kill();p.wait()
                self.assertLess(p.returncode,0)
                with self.assertRaises(ChildProcessError):os.waitpid(p.pid,os.WNOHANG)
