"""Verify the fixed ACIR fixtures, symbolic evidence and optional native replays."""
import argparse
import csv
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
import catalog
import collect
import identity
import pairs
from series import dump, need, sha


def inventory(d):
    signatures={}
    for line in (d/'SHA256SUMS').read_text().splitlines():
        digest,name=line.split('  ',1)
        need(re.fullmatch('[0-9a-f]{64}',digest) and name not in signatures,'manifest')
        signatures[name]=digest
    files=set()
    for p in d.rglob('*'):
        need(not p.is_symlink(),'symlink')
        if p.is_file() and p!=d/'SHA256SUMS':
            files.add(p.relative_to(d).as_posix())
    need(files and signatures.keys()==files,'manifest inventory')
    for name,digest in signatures.items():
        need(sha((d/name).read_bytes())==digest,name)
    return len(signatures)


def evidence():
    stats=pairs.classes()
    del stats['pair_labels']
    with (D/'index.csv').open() as fp:
        index=list(csv.DictReader(fp))
    stats['index']=dict(texts=len(set(r['source_sha']for r in index)),
                        artifacts=sum(bool(r['acir_sha']) for r in index),
                        acir=len(set(r['acir_sha']for r in index if r['acir_sha'])))
    stats['ordered_inverse_ids']=sum(map(len,pairs.expected()['inverse_matches']))
    stats['calls']=stats['mixed']=0
    for case in identity.s.cases():
        text=identity.record(case)['build']['out']
        identity.pair(text)
        stats['calls']+=text.count('CALL func:')
        stats['mixed']+=sum(x!=y for x,y in re.findall(r'w(\d+)\*w(\d+)',text))
    return stats


def cli(exe):
    exe=exe.resolve(strict=True)
    before=sha(exe.read_bytes())
    previous=json.loads((D/'previous.json').read_bytes())
    commands=[[*p,'--jobs',j]for p in (['proof-dag'],['proof-dag','--templates'],['proof-batch']) for j in ('1','2')]
    need(set(previous)=={' '.join(cmd)for cmd in commands},'baseline')
    streams=[]
    with tempfile.TemporaryDirectory() as td:
        env=dict(PATH=os.environ['PATH'],HOME=td,TMPDIR=td,LC_ALL='C.UTF-8')
        def invoke(args):
            return sp.run([exe,*args],cwd=td,capture_output=True,timeout=35,stdin=sp.DEVNULL,env=env)
        for args in commands:
            p=invoke(args)
            need(p.returncode==0 and not p.stderr and sha(p.stdout)==previous[' '.join(args)],'changed baseline')
        for args in ([],['--jobs','2'],['--jobs','1'],['--jobs','2']):
            p=invoke(['proof-triples',*args])
            need(not p.stderr and p.returncode==0,'proof-triples')
            streams.append(p.stdout)
        need(len(set(streams))==1,'unstable output')
        pairs.verify(json.loads(streams[0]))
        for args in (['--jobs','0'],['--jobs','3'],['other.json'],['--templates']):
            p=invoke(['proof-triples',*args])
            need(p.returncode==2 and not p.stdout and p.stderr,'expected CLI refusal')
    need(sha(exe.read_bytes())==before,'binary changed')
    return streams[0],before


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--live',type=Path)
    parser.add_argument('--noir',type=Path)
    args=parser.parse_args()
    n=inventory(D)
    b=json.loads((D/'build.json').read_bytes())
    for k in ('integration','from029'):
        need(sha((D/(k+'.patch')).read_bytes())==b[k],k)
    for k,v in catalog.files().items():
        need((D/k).read_bytes()==v,k)
    collect.audit(D/'data')
    need(dump(identity.audit())==(D/'identities.json').read_bytes(),'polynomial report')
    packet=(D/'proof.json').read_bytes()
    pairs.verify(json.loads(packet))
    summary=evidence()
    need(dump(summary)==(D/'summary.json').read_bytes(),'summary')
    for p in D.glob('*.md'):
        for link in re.findall(r'\]\(([^)]+)\)',p.read_text()):
            need(link.startswith('https://') or (D/link).is_file(),link)
    modules=['test_series','test_results','test_identity','test_pairs','test_catalog','test_package']
    if args.noir:
        with tempfile.TemporaryDirectory() as td:
            folder=Path(td)/'repeat'
            collect.collect(args.noir,folder)
            collect.audit(folder)
            for path in folder.iterdir():
                need(path.read_bytes()==(D/'data'/path.name).read_bytes(),path.name)
            print('Noir: all compiled programs and VM records identical')
    if args.live:
        os.environ['TRIPLE_CLI']=str(args.live.resolve(strict=True))
        modules.append('test_native')
        stream,h=cli(args.live)
        need(stream==packet,'live bytes')
        print('4 new outputs identical; 6 old outputs preserved; 4 refusals; same binary:',h==b['binary'])
    result=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromNames(modules))
    need(result.wasSuccessful() and not result.skipped and result.testsRun==16+int(bool(args.live)),'tests')
    need(inventory(D)==n,'manifest changed')
    print(n,'entries',summary)


if __name__=='__main__':
    main()
