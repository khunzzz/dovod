"""Recalculate the tables without the original compiler, VM or checker."""
import csv
import io
import json
import re
import sys
import unittest
from pathlib import Path
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
import budget,exact,journal,versions
from journal import need,sha


def inventory(root):
    names=set()
    for item in root.iterdir():
        need(not item.is_symlink() and item.is_file(),'symlink or directory')
        if item.name!='SHA256SUMS':names.add(item.name)
    hashes={}
    for line in (root/'SHA256SUMS').read_text().splitlines():
        h,k=line.split('  ',1)
        need(k not in hashes,'duplicate manifest entry')
        need(re.fullmatch('[0-9a-f]{64}',h) and k in names,'manifest name')
        hashes[k]=h
    need(names and names==hashes.keys(),'inventory')
    for k,h in hashes.items():need(sha((root/k).read_bytes())==h,k)
    return hashes


def table(header,rows):
    buf=io.StringIO();w=csv.writer(buf,lineterminator='\n');w.writerow(header.split())
    w.writerows(rows);return buf.getvalue().encode()


def products():
    a=journal.Archive()
    control,raw=versions.rebuild(a)
    hist=versions.history(a)
    strategies,pairs=journal.settings(a);a.complete()
    stats,dist=budget.profiles(pairs)
    need(sorted(dist)==exact.derive(pairs),'independent counts')
    data=dict(files=len(a.read),versions=control,history=hist,policies=strategies,
              distributions=len(stats),cells=len(dist))
    return {'summary.json':(json.dumps(data,sort_keys=True,indent=2)+'\n').encode(),
            'sources.csv':table('id points gap H T R',[tuple(x.values()) for x in raw]),
            'modes.csv':table('id source hint standard enums has_args',[(r['id'],r['source'],
               int(r['hint']),r['standard'],r['enums'],int(r['has_args']) if r['standard'] or r['enums'] else '')for r in pairs]),
            'budget.csv':table('policy k subsets mean_texts mean_acir mean_inputs full_texts full_acir full_inputs',stats),
            'distribution.csv':table('policy k texts acir with_inputs count',dist)}


if __name__=='__main__':
    need(len(sys.argv)==1,'no options')
    first=inventory(D);out=products()
    for k,v in out.items():need(v==(D/k).read_bytes(),k)
    suite=unittest.defaultTestLoader.loadTestsFromNames(['test_budget','test_journal','test_versions','test_exact','test_release'])
    result=unittest.TextTestRunner().run(suite)
    need(result.wasSuccessful() and not result.skipped and result.testsRun==11,'tests')
    need(first==inventory(D),'changed inventory')
    s=json.loads(out['summary.json'])
    print('inputs:',s['files'],'joint:',s['versions']['triples'],'distinct:',s['versions']['unique_triples'],
          'distributions:',s['distributions'],'cells:',s['cells'])
