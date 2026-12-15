"""Read nothing except the recorded members of the archived experiments."""
import base64
import gzip
import hashlib
import json
from pathlib import Path

D=Path(__file__).resolve().parent
PIN='8865db3eb5d35e3658067075e2c3395b9e0a329a2568746e049785de83394e2a'


def need(ok,detail):
    if not ok:raise ValueError(detail)


def sha(b):return hashlib.sha256(b).hexdigest()


class Archive:
    def __init__(self):
        b=(D/'inputs.json').read_bytes()
        need(sha(b)==PIN,'input digest')
        info=json.loads(b)
        need(sha((D/'PLAN.md').read_bytes())==info['plan'],'plan')
        self.files=info['files'];self.read=set()

    def blob(self,k):
        expected=self.files[k]
        p=D.parent/k
        need(not p.is_symlink() and p.resolve()==p,'redirected '+k)
        b=p.read_bytes();need(sha(b)==expected,k)
        self.read.add(k)
        return b

    def get(self,k):return json.loads(self.blob(k))

    def complete(self):need(self.read==self.files.keys(),'unused or missing input')


def validate_outcome(r):
    rc=r['rc']
    need(type(rc)is int and rc in (0,1) and not r.get('timeout') and
         ((rc==0 and isinstance(r['artifact'],dict)) or (rc==1 and r['artifact'] is None)),'status')
    return rc==0


def unpack(a):return gzip.decompress(base64.b64decode(a['bytecode'],validate=True))


def settings(a):
    p=a.get('RND-022/runs/protocol.json')
    nargo=a.get('RND-012/versions.json')['R']['binaries']['nargo']
    args=['compile','--force','--print-acir']
    need(p['modes']=={'standard':args,'enums':args+['-Zenums']} and p['nargo']==nargo['sha256'] and
         'noirc version = '+p['version'] in nargo['version'].splitlines(),'revision')
    need(len(p['inputs'])==len(set(p['inputs'].values()))==64,'source inventory')
    pairs=[];shapes={}
    for k,h in sorted(p['inputs'].items()):
        need(h==sha(a.blob(f'RND-016/official/raw/{k}.txt')),k)
        row=dict(id=k,source=h,hint=False,standard='',enums='',has_args=False)
        built=[]
        for mode,flags in p['modes'].items():
            r=a.get(f'RND-022/runs/{mode}/{k}.json')
            need((r['id'],r['source'],r['mode'],r['args'])==(k,h,mode,flags),k)
            if mode=='standard':row['hint']='-Zenums' in r['err']
            if validate_outcome(r):
                obj=r['artifact'];need(obj['noir_version']==p['version'],'compiler id')
                b=unpack(obj);built.append((b,obj['abi']))
                wire=sha(b);row[mode]=wire;has=bool(obj['abi']['parameters'])
                need(shapes.setdefault(wire,has)==has,'parameters')
                row['has_args']=has
        need(len(built)<2 or built[0]==built[1],'paired bytecode or ABI')
        pairs.append(row)
    strategies={}
    for policy in ('standard','hint','after_failure','all'):
        observed=[r for r in pairs if policy=='all' or (not r['standard'] and
                  (policy=='after_failure' or (policy=='hint' and r['hint'])))]
        chosen=[r for r in pairs if r['standard'] or (r in observed and r['enums'])]
        wires={r['standard'] or r['enums'] for r in chosen}
        strategies[policy]=dict(calls=len(pairs)+len(observed),paired=len(observed),
            paired_successes=sum(bool(r['standard'] and r['enums']) for r in observed),
            both_rejected=sum(not (r['standard'] or r['enums']) for r in observed),
            missing_second=len(pairs)-len(observed),texts=len(chosen),distinct=len(wires),
            with_args=sum(shapes[w] for w in wires))
    return strategies,pairs
