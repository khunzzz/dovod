"""Offline verifier. Requires the exact parent studies listed in inputs.json."""
from pathlib import Path
import re
import sys
import unittest
import json
from collections import Counter

D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
from join import need,sha,Archive,SCAN
import report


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
    for k,h in expected.items():need(sha((root/k).read_bytes())==h,k)
    return len(files)


def provenance(a):
    # The archived RND-028 payload is stdout, not a full process transcript.
    pins=json.loads((D/'producers.json').read_bytes())
    need(set(pins)=={'RND-028/audit.py','RND-028/inputs.py'},'producer set')
    for k,h in pins.items():need(sha(a.read(k))==h,k)
    text=a.read('RND-028/audit.py').decode()
    declaration='ARGS='+repr(['scan','control.json',*SCAN]).replace(', ', ',')
    need(declaration in text.splitlines() and 'q=call(ARGS);' in text,'producer arguments')
    return len(pins)


def recount():
    a=Archive()
    programs=a.csv('RND-033/programs.csv')
    tally=Counter()
    for row in programs:
        n=int(row['series']);k=row['local']
        r=a.obj(f'RND-{n:03}/'+('data/' if n==32 else 'runs/')+k+'.json')
        q=r if n==28 else json.loads(r.get('plain',r.get('scan',r))['out'])
        cs=q['programs'][0]['circuits']
        for j,c in enumerate(cs):
            for name,role in (('outputs','output'),('intermediates','intermediate')):
                counts=c['variables'][name]
                label=('main_' if j==0 else 'helper_')+role
                for metric in ('total','verified'):tally[label,metric]+=counts[metric]
        m=cs[0]['variables']['outputs']
        need((int(row['main_verified']),int(row['main_total']),int(row['all_verified']),int(row['all_total']))==
             (m['verified'],m['total'],q['summary']['verified'],q['summary']['targets']),'program '+k)
    s=a.obj('RND-033/summary.json')['all']['sources']['groups']
    for (label,key),value in tally.items():
        need(value==s[label]['targets' if key=='total' else key],label)
    print('separate variable counts:',sorted(tally.items()))


def main():
    n=inventory(D)
    inputs=json.loads((D/'inputs.json').read_bytes())
    a=Archive()
    producers=provenance(a)
    for k,h in inputs.items():need(sha(a.read(k))==h,k)
    for k,data in report.make().items():need((D/k).read_bytes()==data,k)
    recount()
    suite=unittest.defaultTestLoader.loadTestsFromNames(['test_pool','test_split','test_join','test_report','test_provenance'])
    r=unittest.TextTestRunner().run(suite)
    need(r.wasSuccessful() and not r.skipped and r.testsRun==14,'tests')
    need(n==inventory(D),'inventory changed')
    print(n,'entries;',len(inputs),'input pins;',producers,'producer pins')


if __name__=='__main__':main()
