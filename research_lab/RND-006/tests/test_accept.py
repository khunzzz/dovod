import unittest,json,importlib.util,tempfile
from pathlib import Path
import run6,meter,rules
class Gates(unittest.TestCase):
    def test_closed(self):
        rr=[(j,k,k%2==0,10,5) for j in range(3) for k in range(6)]
        for state in ['invalid','incomplete','eligible',1,None]:self.assertEqual(rules.primary(rr,state)['verdict'],'incomplete')
    def test_late_output(self):
        self.assertTrue(hasattr(run6,'inspect_response'))
        t=meter.probe(4);v=meter.service(0,t);self.assertEqual(v['status'],'sat')
        for proc in ['error','wall_timeout']:
            a=run6.inspect_response(t,'sat',json.dumps(v),proc,meter.aff());self.assertEqual(a['code'],proc);self.assertEqual(a['assessment'],'ok')
            a=run6.inspect_response(t,'sat',json.dumps(dict(v,model=[0])),proc,meter.aff());self.assertEqual(a['assessment'],'invalid_model');self.assertEqual(a['code'],proc)
        self.assertEqual(run6.inspect_response(t,'sat','{','ok',meter.aff())['code'],'registration_error')
        self.assertEqual(run6.inspect_response(t,'sat',json.dumps(v),'ok',[-1])['code'],'registration_error')
    def test_event_budget(self):
        self.assertTrue(hasattr(run6,'interval_ok'))
        for phase,ns in [('pair',60*10**9),('struct',20*10**9)]:
            self.assertTrue(run6.interval_ok(phase,4,4+ns));self.assertFalse(run6.interval_ok(phase,4,5+ns))
    def test_gate(self):
        self.assertIsNotNone(importlib.util.find_spec('admit'))
        import admit
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'fixture';run6.standalone_test(f)
            plan=run6.mini_data();a=admit.audit(f,plan,small=True);self.assertEqual(a['status'],'eligible')
            for file,mutation,status in [('algorithm.jsonl','model','invalid'),('series-0/rows.jsonl','mode','incomplete'),('series-0/rows.jsonl','last','incomplete'),('series-0/rows.jsonl','affinity','incomplete'),('struct-0.jsonl','last','incomplete')]:
                p=f/file;old=p.read_bytes();rows=list(map(json.loads,old.splitlines()))
                if mutation=='model':
                    v=json.loads(rows[0]['stdout']);v['model']=[0];rows[0]['stdout']=json.dumps(v);rows[0]['answer']=v;rows[0]['assessment']='invalid_model';rows[0]['code']='invalid_model';rows[0]['by_check']=rows[0]['by_wall']=False
                if mutation=='mode':rows[0]['mode']='two'
                if mutation=='last':rows.pop()
                if mutation=='affinity':rows[0]['affinity']=[99]
                p.write_text(''.join(json.dumps(r)+'\n' for r in rows));v=admit.audit(f,plan,small=True);self.assertEqual(v['status'],status,v)
                if mutation=='last':self.assertTrue(v['missing']);self.assertEqual(v['missing'][0]['state'],'done_without_record');self.assertIsNone(v['missing'][0]['wall_ns'])
                p.write_bytes(old)
