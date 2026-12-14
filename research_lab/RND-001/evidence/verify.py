"""Local reconstruction checks. Only stdlib. No analyzer runs, no network.
Run from the repository root: python3 research_lab/RND-001/evidence/verify.py
"""
import sys, json, hashlib, re, subprocess, zipfile
from pathlib import Path
E = Path(__file__).resolve().parent
D = E.parent
def sha(data): return hashlib.sha256(data).hexdigest()
def check(x,msg):
    if not x: raise ValueError(msg)
if not __debug__: raise RuntimeError("Run without -O")
expected='STATE RESEARCH_PROTOCOL 01_TERMINOLOGY 02_FORMAL_MODEL 03_RELATED_WORK 04_EXPERIMENTAL_METHODOLOGY 05_PREVIOUS_REPORTS_REVIEW 06_SCIENTIFIC_CONTRIBUTION 07_HYPOTHESES 08_REJECTED_HYPOTHESES 09_INDEPENDENT_REVIEW 10_ROADMAP FINAL_REPORT'.split()
for name in expected:
    body=(D/(name+'.md')).read_text(encoding='utf8');check(len(body)>300,name)
    for loc in re.findall(r'\]\((?!https?:)([^)#]+)',body):
        check((D/loc).exists(),(name,loc))
for name in 'ABCDEF':check((E/(name+'.md')).stat().st_size>300,name)
report=(D/'FINAL_REPORT.md').read_text(encoding='utf8')
check(list(map(int,re.findall(r'^## (\d+)\.',report,re.M)))==list(range(1,16)),'sections')
check(list(map(int,re.findall(r'^\*\*Таблица (\d+)\.',report,re.M)))==list(range(1,7)),'captions')
check(len(re.findall(r'^\|[-: ]+\|[-: |]+$',report,re.M))>=6,'tables')
for level in ['P0','P1','P2','P3','DROP']:check(level in report,level)
prose,sources=report.split('## Источники\n')
cited=set(re.findall(r'\[(\d+)\]',prose))
entries=re.findall(r'^- \*\*\[(\d+)\]\*\* .+ · \[Источник\]\((https?://\S+)\)$',sources,re.M)
refs=dict(entries)
check(len(refs)==len(entries)==len(sources.strip().splitlines()),'one reference per list item')
check(cited==set(refs),'reference numbers')
bib=(D/'bibliography.bib').read_text(encoding='utf8')
check(all(url in bib for url in refs.values()),'bib urls')
check(bib.count('{')==bib.count('}'),'bib braces')
print('report chapters and appendices:',len(expected),'source locators:',len(refs),'agent notes:',6)
inputs=(E/'inputs.sha256').read_text().splitlines()
# Manifest names refer to the original snapshot, not the current project layout.
local = {
    'docs/research/labels.tsv': E/'labels.tsv',
    'docs/research/results.json': E/'results.json',
    'research_lab/RND-001/MISSION.md': D/'MISSION.md',
}
with zipfile.ZipFile(E/'documents.zip') as documents:
    for row in inputs:
        h,path=row.split('  ',1)
        data = local[path].read_bytes() if path in local else documents.read(path)
        check(sha(data)==h,path)
for script in ('relations','recount','review_checks'):
    result=subprocess.run([sys.executable,'-B',str(E/(script+'.py'))],capture_output=True,text=True,check=True)
    check(json.loads(result.stdout)==json.loads((E/(script+'.json')).read_text()),script)
print('unchanged inputs:',len(inputs),'reproduced: relations, recount, review_checks')
records=json.loads((E/'catalog.json').read_text());check(len({r['sha256'] for r in records})==len(records),'pdf duplicates')
if not (E/'RND-001-PDF.zip').exists() and not (E/'pdf').exists():
    print('Optional PDF library not present; catalog only:',len(records))
    raise SystemExit(0)
with zipfile.ZipFile(E/'RND-001-PDF.zip') as z:
    check(z.testzip() is None and json.loads(z.read('catalog.json'))==records,'pdf archive')
    check(set(z.namelist())=={'catalog.json',*(r['file'] for r in records)},'pdf inventory')
    for row in records:
        f=row['file'];data=(E/f).read_bytes();check(data.startswith(b'%PDF-') and sha(data)==row['sha256'] and data==z.read(f),f)
print('verified PDF files:',len(records),'pages per catalog:',sum(r['pages'] for r in records))