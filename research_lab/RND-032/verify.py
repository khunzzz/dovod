"""Verify archived controls; optionally rerun the native proofs and original trial."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile
import unittest

D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
import design as d
import evidence as e
import pairs
import trial
from design import sha,need


def inventory(root):
    sums={}
    for line in (root/'SHA256SUMS').read_text().splitlines():
        h,k=line.split('  ',1)
        need(re.fullmatch('[0-9a-f]{64}',h) and k not in sums,'manifest')
        sums[k]=h
    files=set()
    for p in root.rglob('*'):
        need(not p.is_symlink(),'symlink: '+str(p))
        if p.is_file() and p!=root/'SHA256SUMS':
            files.add(p.relative_to(root).as_posix())
    need(files and files==sums.keys(),'manifest inventory')
    for k,h in sums.items():
        need(sha((root/k).read_bytes())==h,k)
    return len(files)


def archive():
    for k,data in e.files().items():
        need((D/k).read_bytes()==data,k)
    e.verify(json.loads((D/'proof.json').read_bytes()))
    need(d.dump(pairs.audit())==(D/'pairs.json').read_bytes(),'pairs.json')
    b=json.loads((D/'build.json').read_bytes())
    for key in ('integration','from031'):
        need(sha((D/(key+'.patch')).read_bytes())==b[key],key)
    need(sha((D/'masks.json').read_bytes())==b['paths']['src/positive_replay/masks.json'],'embedded inputs')
    for p in D.glob('*.md'):
        for link in re.findall(r'\]\(([^)\n]+)\)',p.read_text()):
            need(link.startswith('https://') or (D/link).is_file(),link)
    return b


def live(cli,b):
    def execute(args):
        q=sp.run([cli,*args],capture_output=True,timeout=45,check=True)
        need(not q.stderr,'unexpected stderr')
        return q.stdout
    for n in (1,2):
        buf=execute(['proof-masks','--jobs',str(n)])
        e.verify(json.loads(buf))
        need(buf==(D/'proof.json').read_bytes(),'proof drift')
    for args,h in json.loads((D/'previous.json').read_bytes()).items():
        need(sha(execute(args.split()))==h,args)
    with tempfile.TemporaryDirectory() as td:
        wd=Path(td)
        for case,row,_ in e.dataset():
            data=d.dump(dict(noir_version=d.VER,bytecode=row['artifact']['bytecode']))
            need(sha(data)==row['scan_input'],'scan bytes')
            (wd/'control.json').write_bytes(data)
            need(trial.invoke(cli,d.SCAN,wd)==row['scan'],d.name(case))
    print('Both workers settings, old commands and 30 original scan reports identical; binary match:',sha(cli.read_bytes())==b['binary'])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--live',type=Path)
    p.add_argument('--noir',type=Path)
    p.add_argument('--original',type=Path)
    args=p.parse_args()
    if bool(args.original)!=bool(args.noir):
        p.error('pair --noir and --original')
    n=inventory(D)
    b=archive()
    modules=['test_design','test_trial','test_evidence','test_package','test_pairs']
    if args.live:
        cli=args.live.resolve(strict=True)
        live(cli,b)
        os.environ['MASK_CLI']=str(cli)
        modules.append('test_native')
    if args.noir:
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/'repeat'
            trial.run(args.noir,args.original,out)
            def snapshot(folder):
                return {p.name:p.read_bytes() for p in folder.iterdir()}
            need(snapshot(out)==snapshot(D/'data'),'trial mismatch')
            print('Noir: 30 complete records identical')
    result=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromNames(modules))
    need(result.wasSuccessful() and not result.skipped and result.testsRun==11+int(bool(args.live)),'tests')
    need(n==inventory(D),'changed inventory')
    print(n,'manifest entries',e.stats())


if __name__=='__main__':
    main()
