"""RND-009: только чтение закреплённых JSON и печать отчёта. Python -I -B -S recount.py"""
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import product
from pathlib import Path
import json, re

if not __debug__:
    raise SystemExit('Запустите без -O')
base = Path(__file__).resolve().parents[1]
manifest = (base/'INPUT.sha256').read_bytes()
assert sha256(manifest).hexdigest() == '76409d353adf56fd43c97309f4ed2bad94159b74692bbabe4d4109953666d727'
hashes = {name:h for h,name in (line.split() for line in manifest.decode().splitlines())}
P = 21888242871839275222246405745257275088548364400416034343698204186575808495617
X = (0,1,2,17,P-1)
K = (1,2,3,5,7,11)
modes = ('inline','fold')
forms = {'one':'f(x) + 1', 'twice':'f(f(x)) + 1', 'parallel':'f(x) + f(x + 1)', 'nested':'g(x) + 1'}
paths = {f'series/{s}_{k}_{m}.json' for s,k,m in product(forms,K,modes)}
assert paths == {f'series/{p.name}' for m in modes for p in (base/'series').glob(f'*_{m}.json')}

def check(s,k,m):
    key = f'{s}_{k}_{m}'
    name = f'series/{key}.json'
    raw = (base/name).read_bytes()
    assert sha256(raw).hexdigest() == hashes[name]
    d = json.loads(raw)
    tag = '#[fold]\n' if m=='fold' else ''
    src = tag + f'fn f(x: Field) -> Field {{ x * x + {k} }}\n'
    if s=='nested': src += tag + 'fn g(x: Field) -> Field { f(x) + 2 }\n'
    assert d['id']==key and d['source']==src+f'fn main(x: pub Field) -> pub Field {{ {forms[s]} }}\n'
    assert d['compile']['rc']==d['static']['rc']==0
    log = d['compile']['out']
    st = json.loads(d['static']['out'])
    prog, = st['programs']
    cs = prog['circuits']
    assert [c['index'] for c in cs] == list(map(int,re.findall(r'^func (\d+)$',log,re.M)))
    n = Counter(files=1, chains=len(cs), calls=len(re.findall('^CALL func:',log,re.M)))
    for c in cs:
        main = c['index']==0
        a,b = len(c['abstracted_reasons']),len(c['unsupported_reasons'])
        n.update(abstract=a, skipped=b, with_abs=int(a>0), with_skip=int(b>0))
        if main: n.update(main_abs=a,main_skip=b)
        for t in c['targets']:
            status = t['status']
            assert status in ('verified','unknown')
            out = t['witness_index'] in c['return_values']
            assert out == (t['category']=='output')
            group = ('main' if main else 'helper') if out else 'inter'
            n[group,status] += 1
            n['all',status] += 1
    assert n['calls']==n['abstract']+n['skipped']
    assert sum(n['main',v] for v in ('verified','unknown'))==1
    assert sum(len(c['targets']) for c in cs)==st['summary']['targets']
    assert all(n['all',v]==count for v,count in st['summary'].items() if v!='targets')
    n['has_call'] = int(n['calls']>0)
    n['abs_only'] = int(0<n['abstract']==n['calls'])
    n['mixed'] = int(n['abstract']>0 and n['skipped']>0)
    # Прямая подстановка в композицию, без использования статических ответов.
    values = {}
    def f(x): return (x*x+k)%P
    for e in d['executions']:
        x,r = e['x'],e['run']
        assert x in X and x not in values and r['rc']==0
        y, = re.findall(r'Circuit output: (0x[0-9a-fA-F]+)',r['out'])
        values[x] = int(y,16)
        expected = {'one':f(x)+1, 'twice':f(f(x))+1, 'parallel':f(x)+f(x+1), 'nested':f(x)+2+1}
        assert values[x]==expected[s]%P, (key,x)
    assert set(values)==set(X)
    n['runs'] = len(values)
    return n,tuple(values[x] for x in X)

rows = {}
pairs = Counter()
polys = defaultdict(list)
split = {False:set(),True:set()}
for s,k in product(forms,K):
    (i,iv),(j,jv) = [check(s,k,m) for m in modes]
    assert iv==jv
    rows[s,k,'inline'],rows[s,k,'fold'] = i,j
    pairs[' → '.join('verified' if z['main','verified'] else 'unknown' for z in (i,j))] += 1
    # Коэффициенты main по возрастанию степени (степень не выше 4 < P).
    poly = {'one':(k+1,0,1),'twice':(k*k+k+1,0,2*k,0,1),
            'parallel':(2*k+1,2,2),'nested':(k+3,0,1)}[s]
    assert iv==tuple(sum(a*pow(x,h,P) for h,a in enumerate(poly))%P for x in X)
    polys[poly].append(f'{s}_{k}')
    split[k in (7,11)].add(poly)

def total(m=None,form=None,ks=K):
    n = Counter()
    for (s,k,mode),r in rows.items():
        if (not m or m==mode) and (not form or form==s) and k in ks: n.update(r)
    return n

def report(label,n):
    ratios = ' '.join(f"{n[g,'verified']}/{n[g,'unknown']}" for g in ('main','helper','inter','all'))
    print(f"{label:17} {n['files']:2}   {ratios:25} {n['chains']:3} {n['calls']:3} {n['abstract']:3} {n['skipped']:3}")

alln = total()
assert sum(pairs.values())==24 and alln['files']==48 and alln['runs']==240
print('RND-009. SHA-256 манифеста и всех 48 записей серии совпали.')
print('Пары main, inline → fold:',dict(pairs))
print('Статика: verified/unknown. Группы: выход main, выход вспомогательной цепи, промежуточные, все цели.')
print('Последние столбцы: цепи, CALL, абстракции, пропуски (диагностика цепей, не статусы целей).')
for m in modes:
    for s in forms: report(m+' '+s,total(m,s))
    for ks in (K[:4],K[4:]): report(m+' '+','.join(map(str,ks)),total(m,ks=ks))
    n = total(m)
    report(m+' итого',n)
    print('Записей с CALL: {has_call}; все вызовы абстрагированы: {abs_only}; смешанных: {mixed}.'.format_map(n))
    print('Цепей с абстракциями: {with_abs}, с пропусками: {with_skip}; в main абстракций/пропусков: {main_abs}/{main_skip}.'.format_map(n))
report('Итого',alln)
print('Статусы целей unsafe, unsupported, error: 0. unknown не означает неоднозначность.')
print('Различных функций main:',len(polys),'; при k=1,2,3,5:',len(split[False]),'; при k=7,11:',len(split[True]))
common = split[False]&split[True]
print('Пересечение по функциям:',len(common),'; только в группе 7,11:',len(split[True]-common))
for p,names in polys.items():
    if len(names)>1: print(' = '.join(names),f'= x² + {p[0]}', '(между группами)' if p in common else '')
print('Отдельно: прямая подстановка в поле BN254 при x=0,1,2,17,−1:',alln['runs'],'из 240 совпали.')
print('Совпало между вариантами на одинаковых входах:',total('inline')['runs'],'из 120. Это численная проверка, не статус статики.')
