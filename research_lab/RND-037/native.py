"""The archived result is a reference for comparison only, never an input to Rust."""
import json
from pathlib import Path
import subprocess as sp
import cost
from cost import need,sha


def encode(v):return (json.dumps(v,separators=(',',':'))+'\n').encode()


def expected():
    groups=cost.audit();packet=cost.data()['packet.json']
    raw=(cost.D.parent/'RND-034/packet.json').read_bytes()
    need(encode(packet)==raw,'original bytes')
    for g,x in zip(packet['groups'],groups,strict=True):
        need(x['adjacent']==x['hits'],'non-adjacent root')
        g['reuse']={k:x[k]for k in ('expanded','hits','saved')}
    return {'A':raw,'B':encode(packet)}


def verify_bytes(raw):
    ref=expected();need(raw==ref['B'],'full replay')
    v=json.loads(raw)
    for g in v['groups']:
        q=g.pop('reuse');need(g['calls']==q['expanded']+q['saved'],'inconsistent counts')
    need(encode(v)==ref['A'],'base view')
    return ref['A']


def args(arm,jobs):
    need(arm in ('A','B') and jobs in (1,2),'arm')
    return ['proof-dag','--classes',*(['--reuse'] if arm=='B' else []),'--jobs',str(jobs)]


def live(exe):
    ref=expected();prior=cost.data()['previous.json'];exe=exe.resolve(strict=True)
    def output(cmd):
        r=sp.run([exe,*cmd],capture_output=True,timeout=30)
        need(r.returncode==0 and not r.stderr,cmd)
        return r.stdout
    for key,h in prior.items():need(sha(output(key.split()))==h,key)
    for j in (1,2):
        for arm in ('A','B'):need(output(args(arm,j))==ref[arm],'class output')
    for flags in ([],['--classes','--templates'],['--classes','--jobs','3'],['--classes','file.json']):
        p=sp.run([exe,'proof-dag','--reuse',*flags],capture_output=True,timeout=30)
        need(p.returncode==2 and not p.stdout and p.stderr,'invalid command')
    return {k:sha(b)for k,b in ref.items()}
