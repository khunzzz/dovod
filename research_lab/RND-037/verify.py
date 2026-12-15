"""Offline checker and optional untimed comparison of the embedded native views."""
import argparse
import json
import os
from pathlib import Path
import sys
import unittest
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
import cost,measure,native,ordering
from cost import sha,need


def inventory(root):
    entries={}
    for p in root.iterdir():
        need(not p.is_symlink() and p.is_file(),'symlink or directory')
        if p.name!='SHA256SUMS':entries[p.name]=sha(p.read_bytes())
    recorded={}
    for row in (root/'SHA256SUMS').read_text().splitlines():
        h,k=row.split('  ',1);need(k not in recorded,'duplicate')
        need(entries.get(k)==h,k);recorded[k]=h
    need(entries and entries==recorded,'inventory')
    return len(entries)


def structural():
    build=json.loads((D/'build.json').read_bytes());prev=cost.data()['build.json']
    need(build['previous']==prev['tree'] and build['lock']==prev['lock'],'parent tree')
    for k in ('integration','from035'):need(build[k]==sha((D/(k+'.patch')).read_bytes()),k)
    result=cost.audit();need((D/'cost.json').read_bytes()==(json.dumps(result,indent=2,sort_keys=True)+'\n').encode(),'cost')
    base=native.verify_bytes((D/'reuse.json').read_bytes())
    need(base==(D.parent/'RND-034/packet.json').read_bytes(),'baseline')
    order=ordering.study();need(measure.dump(order)==(D/'order.json').read_bytes(),'order')
    for o,t in zip(order['groups'],result,strict=True):
        need(o['maximum']==t['saved'] and o['roots']==t['roots'] and o['edges']==t['hits'],'edge accounting')
    return order


def paired():
    p=json.loads((D/'protocol.json').read_bytes());env=json.loads((D/'environment.json').read_bytes())
    need(p['cpus']==env['cpus'],'affinity')
    raw=[json.loads(x) for x in (D/'runs.jsonl').read_bytes().splitlines()]
    stats=measure.check(p,raw)
    need(measure.dump(stats)==(D/'result.json').read_bytes(),'result')
    return stats


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--live',type=Path);args=parser.parse_args()
    n=inventory(D);x=structural();stats=paired()
    tests=['test_order','test_archive','test_measure','test_timing','test_independent','test_cost','test_native.Native.test_packet']
    if args.live:
        cli=args.live.resolve(strict=True);os.environ['CLASS_CLI']=str(cli);tests.append('test_native.Native.test_process')
        print('binary match:',sha(cli.read_bytes())==json.loads((D/'build.json').read_bytes())['binary'])
    r=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromNames(tests))
    need(r.wasSuccessful() and not r.skipped and r.testsRun==16+int(bool(args.live)),'tests')
    need(n==inventory(D),'changed inventory');print('entries',n,'saved',x['maximum'],'measured pairs',sum(t['n']for t in stats.values()))


if __name__=='__main__':main()
