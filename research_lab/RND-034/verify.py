"""Offline equivalence audit. Only the four pinned sibling files are read."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import unittest
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
from forms import need
import contract
import study


def digest(b):return hashlib.sha256(b).hexdigest()


def inventory(root):
    expected={}
    for line in (root/'SHA256SUMS').read_text().splitlines():
        h,k=line.split('  ',1)
        need(re.fullmatch('[0-9a-f]{64}',h) and k not in expected,'manifest')
        expected[k]=h
    files=set()
    for p in root.rglob('*'):
        need(not p.is_symlink(),'symlink '+str(p))
        if p.is_file() and p!=root/'SHA256SUMS':files.add(p.relative_to(root).as_posix())
    need(files and files==expected.keys(),'manifest inventory')
    for k,h in expected.items():need(digest((root/k).read_bytes())==h,k)
    return len(files)


def archive():
    result=study.compute()
    need(digest(contract.encode(result))=='30ff055e687307ff05e3337378e803d9ed33c63fba0df7607252378bdc5cc4c9','original partition')
    summary=contract.totals(result)
    need(contract.encode(summary)==(D/'summary.json').read_bytes(),'summary.json')
    contract.check(json.loads((D/'packet.json').read_bytes()),contract.reference(result))
    b=json.loads((D/'build.json').read_bytes())
    for k in ('integration','from033'):
        need(b[k]==digest((D/(k+'.patch')).read_bytes()),k)
    return summary


def live(cli):
    def invoke(args):
        q=sp.run([cli,*args],check=True,capture_output=True,timeout=45)
        need(not q.stderr,'stderr')
        return q.stdout
    for jobs in (1,2):
        need(invoke(['proof-dag','--jobs',str(jobs)])==study.data('RND-028/runs/graph.json'),'base graph')
        need(invoke(['proof-dag','--classes','--jobs',str(jobs)])==(D/'packet.json').read_bytes(),'class packet')
    previous=json.loads((D/'previous.json').read_bytes())
    commands={f'{k} --jobs {n}'for n in (1,2) for k in ('proof-dag','proof-dag --templates','proof-masks','proof-batch','proof-triples')}
    need(set(previous)==commands,'previous mode set')
    for key in sorted(commands):need(digest(invoke(key.split()))==previous[key],key)
    print(len(commands),'old outputs and both packets identical; binary match:',digest(cli.read_bytes())==json.loads((D/'build.json').read_bytes())['binary'])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--live',type=Path)
    args=p.parse_args();n=inventory(D);summary=archive()
    modules=['test_forms','test_study','test_contract','test_seal']
    if args.live:
        exe=args.live.resolve(strict=True);os.environ['CLASS_CLI']=str(exe);live(exe);modules.append('test_native')
    test=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromNames(modules))
    need(test.wasSuccessful() and not test.skipped and test.testsRun==10+2*int(bool(args.live)),'tests')
    need(n==inventory(D),'changed inventory')
    print(n,'entries;',summary['positions'],'positions;',summary['classes'],'classes;',summary['pairs'])


if __name__=='__main__':main()
