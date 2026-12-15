"""Continue only the untouched suffix. Keep missing data separate from process return codes."""
from pathlib import Path
import json,sys,shutil,tempfile
import study as s
D=Path(__file__).resolve().parent
CUT=155

def keys():return [(m,r['id']) for r in json.loads((D/'inputs.json').read_bytes()) for m in 'HTR']
def prefix(a):
    s.need(a==keys()[:len(a)]);return len(a)
def path(pair):return s.S/pair[0]/(pair[1]+'.json')
def previous():
    rows={r['id']:r for r in json.loads((D/'inputs.json').read_bytes())};data={}
    for key in keys()[:CUT]:
        p=path(key);rec=json.loads(p.read_bytes());row=rows[key[1]];s.need((rec['mode'],rec['id'])==key and rec['src_sha']==row['src_sha'] and rec['compile']['rc']==0 and rec['artifact']['noir_version'].endswith(s.VERS[key[0]]['ref']))
        s.need(len(rec['points'])==len(row['points']) and all(i==q['index'] and q['rc']==0 and q['unchanged'] for i,q in enumerate(rec['points'])));data[str(p.relative_to(D))]=s.sha(p.read_bytes())
    return data

def check():
    s.need(s.plan()==json.loads((s.S/'plan.json').read_bytes()));inter=s.read(D/'interrupted.json','c216e262def687b2ced58a08617b347aacfcde7a266237d03c82d67f08837381');s.need(keys()[CUT]==(inter['mode'],inter['id']) and not path(keys()[CUT]).exists());s.need(previous()==json.loads((D/'prefix.json').read_bytes()))
    return inter

def execute(root):
    roster=s.inputs();s.need(roster==json.loads((D/'inputs.json').read_bytes()));data={r['id']:r for r in roster};schedule=keys();s.need(prefix([k for k in schedule if path(k).exists()])==CUT)
    s.save(D/'prefix.json',previous());check();tools=s.check_tools(root)
    for mode,k in schedule[CUT+1:]:s.capture(data[k],mode,tools[mode])
    s.need(tools==s.check_tools(root));check()
if __name__=='__main__':
    if sys.argv[1]=='run':execute(Path(sys.argv[2]).resolve(strict=True))
    check();print('pinned prefix',CUT,'interrupted',keys()[CUT],'saved',sum(path(k).exists() for k in keys()))
