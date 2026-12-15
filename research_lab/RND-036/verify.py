"""Verify and optionally export the frozen paired evaluation."""
import argparse
import csv
import io
import json
from pathlib import Path
import sys
import unittest
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
from evidence import collect,need,sha
import scores


def inventory():
    contents={}
    for q in D.iterdir():
        need(not q.is_symlink() and q.is_file(),'unexpected link or directory')
        if q.name!='SHA256SUMS':contents[q.name]=sha(q.read_bytes())
    want={}
    for line in (D/'SHA256SUMS').read_text().splitlines():
        h,k=line.split('  ',1);need(k not in want,'duplicate entry');want[k]=h
        need(contents.get(k)==h,k)
    need(want and want==contents,'inventory')
    return want


def dump(data):return (json.dumps(data,sort_keys=True,indent=2)+'\n').encode()


def table(fields,data):
    buf=io.StringIO();w=csv.DictWriter(buf,fieldnames=fields.split(),lineterminator='\n')
    w.writeheader();w.writerows(data);return buf.getvalue().encode()


def products():
    rows=collect();need(all('?' not in r['mask'] for r in rows),'incomplete variation evidence')
    standard=[r for r in rows if r['mode']=='standard']
    sets=dict(all=rows,distinct=scores.distinct(rows),standard=standard,
              standard_distinct=scores.distinct(standard),with_inputs=[r for r in rows if r['inputs']])
    sets.update({f'{n:03}':[r for r in rows if r['series']==n] for n in (23,26,27,28,32)})
    summary={};groups={}
    for name,items in sets.items():
        need(items,name);summary[name],groups[name]=scores.describe(items)
    slots=[];samples=[]
    for r in rows:
        samples.append({k:v for k,v in r.items() if k!='cases'})
        for t in r['cases']:
            x,y=t['pair'] or ('','')
            source={23:'typed',32:'polynomial'}.get(r['series'],'distinct_vm')
            slots.append(dict(id=r['id'],wire=r['wire'],evidence=source,first=x,second=y,
                         **{k:v for k,v in t.items() if k!='pair'}))
    return {'positions.csv':table('id wire position witness constant status evidence first second',slots),
            'samples.csv':table('id series mode wire width inputs warned constant_wires verified mask vm',samples),
            'summary.json':dump(summary),'groups.json':dump(groups)}


def export(dest,out):
    dest.mkdir(exist_ok=False)
    for k,data in out.items():
        p=dest/k
        with p.open('xb') as f:f.write(data)
        need(p.read_bytes()==data,k)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--export',type=Path,help='new directory outside the study')
    args=parser.parse_args();manifest=inventory();out=products()
    for k,b in out.items():need((D/k).read_bytes()==b,k)
    suite=unittest.defaultTestLoader.loadTestsFromNames(['test_scores','test_export','test_evidence'])
    result=unittest.TextTestRunner().run(suite)
    need(result.wasSuccessful() and result.testsRun==8 and not result.skipped,'tests')
    need(inventory()==manifest,'changed inputs')
    if args.export is not None:
        need(not args.export.resolve().is_relative_to(D.parent),'export outside research tree')
        export(args.export,out)
    stats=json.loads(out['summary.json'])['all']
    print('programs:',stats['programs'],'positions:',stats['coordinates'],'status:',stats['positions'])


if __name__=='__main__':main()
