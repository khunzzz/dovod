"""Offline evidence audit, optional cross-check of inputs and regeneration."""
import argparse
import json
import os
from pathlib import Path
import re
import struct
import subprocess as sp
import sys
import tempfile
import unittest

D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
import audit
import corpus as c
from corpus import need, digest


def inventory(d):
    entries={}
    for row in (d/'SHA256SUMS').read_text().splitlines():
        h,k=row.split('  ',1)
        need(re.fullmatch('[0-9a-f]{64}',h) and k not in entries,'manifest')
        entries[k]=h
    actual=set()
    for p in d.rglob('*'):
        need(not p.is_symlink(),'symlink: '+str(p))
        if p.is_file() and p!=d/'SHA256SUMS':
            actual.add(p.relative_to(d).as_posix())
    need(actual and actual==entries.keys(),'manifest inventory')
    for k,h in entries.items():
        need(digest((d/k).read_bytes())==h,k)
    return len(entries)


def require_same(original,repeated):
    need(original==repeated,'output drift')


def control(info):
    other=info['source_arg_absolute']
    need(info['source_arg_relative']==audit.PIN and other!=audit.PIN and
         re.fullmatch('[0-9a-f]{64}',other),'relink binary')
    need(info['driver_source']==digest((D/'print_ast.rs').read_bytes()),'relink source')
    expected=[]
    for name in ('forward','reverse'):
        original=(D/name/'attempts.jsonl').read_bytes()
        expected.append(digest(original.replace(audit.PIN.encode(),other.encode())))
    need(expected==info['replays'],'relink journal')


def cross_inputs():
    expected=json.loads((D/'design.json').read_bytes())['inputs']
    for i,h in enumerate(expected):
        r=sp.run(['openssl','dgst','-shake256','-xoflen','1048576','-binary'],
                 input=b'Noir-RND031-v1\0'+struct.pack('>I',i),capture_output=True,timeout=10,check=True)
        need(not r.stderr and r.stdout==c.material(i) and digest(r.stdout)==h,'SHAKE input')
    print('OpenSSL: matched',len(expected),'complete inputs')


def live(exe):
    pin=digest(exe.read_bytes())
    for order,name in enumerate(('forward','reverse')):
        with tempfile.TemporaryDirectory() as td:
            target=Path(td)/name
            c.run(exe,target,order)
            require_same(audit.read(D/name,order,audit.PIN),audit.read(target,order,pin))
            print(name,'64 outputs, errors and statuses match')
    need(digest(exe.read_bytes())==pin,'binary changed')
    print('identical binary:',pin==audit.PIN)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--live',type=Path,help='trusted print_ast executable')
    p.add_argument('--openssl',action='store_true')
    args=p.parse_args()
    n=inventory(D)
    control(json.loads((D/'rebuild.json').read_bytes()))
    for k,b in audit.tables().items():
        need((D/k).read_bytes()==b,k)
    for path in D.glob('*.md'):
        for link in re.findall(r'\]\(([^)]+)\)',path.read_text()):
            need(link.startswith('https://') or (D/link).is_file(),link)
    modules=['test_audit','test_balance','test_build','test_inputs','test_seal']
    if args.openssl:
        cross_inputs()
    if args.live:
        driver=args.live.resolve(strict=True)
        os.environ['PRINT_AST']=str(driver)
        live(driver)
        modules.append('test_driver')
    result=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromNames(modules))
    need(result.wasSuccessful() and result.testsRun==11+int(bool(args.live)) and not result.skipped,'tests')
    need(n==inventory(D),'changed inventory')
    summary=json.loads((D/'summary.json').read_bytes())
    print(n,'manifest entries;',summary['attempts'],'attempts;',summary['stable'],'stable;',summary['index'])


if __name__=='__main__':
    main()
