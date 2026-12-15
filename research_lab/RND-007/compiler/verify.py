"""Offline verification: no Git, nargo, analyzer or external inputs."""
from collections import defaultdict
from pathlib import Path
import json
import sys
from selection import (HERE, IDS, MODES, VERSION, NARGO, TOML, BASE, dump,
                       sha, require, unpack, validate)
from replay import SCRIPTS, COMMANDS, success, count, warnings

PIN = '94d0e5f926144a9d777f1b160fdce9db06f8530cc13c078b5d99e3264c195f5f'


def inspect(ref, attempt, key, answers, hold):
    require(attempt['id']==key and attempt['source_sha256']==ref['nr_sha256'],key+' identity')
    require(count(ref['info'].encode())==ref['ops'],key+' baseline operations')
    row = dict(id=key,holdout=hold,ref=ref['acir_sha256'],expected_ops=ref['ops'],
               ops=None,warning_count=None,headers=0,matched=False,bytecode_equal=False,
               ops_equal=False,details={},diagnostics=[],**{m:answers[m]['status'] for m in MODES})
    row['historical'] = answers
    exact, clean = [], True
    for name, args in COMMANDS.items():
        if name not in attempt:
            require(name=='info' and not success(attempt['compile']),key+' missing command')
            continue
        obj = attempt[name]
        require(obj['args']==args,key+' command')
        stdout,stderr = unpack(obj['stdout']),unpack(obj['stderr'])
        headers = warnings(stdout,stderr)
        row['headers'] += headers
        row['details'][name] = dict(rc=obj['rc'],error=obj['error'],headers=headers,
                                    stderr_bytes=len(stderr),stdout_bytes=len(stdout))
        if not success(obj):
            row['diagnostics'].append(name+' failed')
            clean=False
            continue
        clean &= not stderr and stdout==ref['acir' if name=='compile' else 'info'].encode()
        try:
            if name=='info':
                row['ops'] = count(stdout)
                row['ops_equal'] = row['ops']==ref['ops']
            art = json.loads(unpack(obj['artifact']))
            acir = unpack(art['bytecode'])
            row['details'][name]['acir_sha256'] = sha(acir)
            exact.append(art['bytecode']==ref['bytecode'] and acir==unpack(ref['bytecode']))
            clean &= art['noir_version']==VERSION and art['abi']==ref['abi']
        except (ValueError,OSError,EOFError,KeyError,TypeError) as exc:
            row['diagnostics'].append(name+': '+str(exc))
            clean=False
    row['bytecode_equal'] = exact==[True,True]
    if all(n in attempt and success(attempt[n]) for n in COMMANDS):
        row['warning_count'] = row['headers']
    row['matched'] = clean and row['bytecode_equal'] and row['ops_equal']
    return row


def metrics(rows, unique):
    groups = defaultdict(list)
    for i,row in enumerate(rows):
        groups[row['ref'] if unique else i].append(row)
    def every(test):
        return sum(all(test(x) for x in g) for g in groups.values())
    return dict(n=len(groups),warned=sum(any((x.get('headers') or x['warning_count'] or 0)>0 for x in g)
                                          for g in groups.values()),
                complete=every(lambda x:x['warning_count'] is not None),
                bytecode=every(lambda x:x.get('bytecode_equal')),ops=every(lambda x:x.get('ops_equal')),
                matched=every(lambda x:x['matched']),off=every(lambda x:x['off']=='verified'),
                proof=every(lambda x:x['proof']=='verified'),
                silent_both=every(lambda x:x['matched'] and x['warning_count']==0
                                  and x['off']==x['proof']=='verified'))


def report(rows,summary,groups):
    lines = ['# RND-007 · предупреждения компилятора и ранее доказанный выход', '',
             f'База `{BASE}`. Только собственные положительные учебные программы RND-004, вариант A.',
             '','| Срез | Единиц | Обе команды успешны | С предупреждением | Байт-код = | Операции = | Полное совпадение | off ✓ | proof ✓ | Без предупреждений, полное совпадение и обе ✓ |',
             '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    columns=('n','complete','warned','bytecode','ops','matched','off','proof','silent_both')
    for name,stats in summary['slices'].items():
        require(set(stats)==set(columns),'unknown report field')
        lines.append('| '+name+' | '+' | '.join(str(stats[c]) for c in columns)+' |')
    lines += ['',f"В обоих срезах встречается {len(summary['shared'])} одинаковых распакованных байткодов. Группы посчитаны заново внутри каждого среза, не сложением.",
              f"Заголовков предупреждений: {sum(x['headers'] for x in rows)}. Неуспешные команды не дают основания утверждать отсутствие предупреждений.",
              '', 'В `static` при фиксированных **всех** параметрах проверялось только возвращаемое значение. `off` и `proof` — архивные ответы без SMT, второй с включённой квадратичной опцией. Методы решения по ответам: '+', '.join(summary['methods'])+'.',
              'Это не новое доказательство, не проверка всех внутренних переменных и не доказательство существования решения для каждого входа. Молчание компилятора само по себе ничего из этого не доказывает. Нет отрицательных случаев: точность и полноту выявления ошибок оценивать нельзя. Это не корпус штатного фаззера. Отложенная часть унаследована и не была слепой.',
              '', '## По программам', '', 'Операции — ACIR Opcodes из `info`, было → стало. «=» — точная строка bytecode и распакованные байты после обеих команд. Строки — номера в исходном `raw.jsonl`, с единицы. Полные хеши и методы — `results.json`, исходники — `selection.json` → cases → ID → A → source, ответы — `static.jsonl`, сырые выходы — `attempts/ID.json`. Условия и проверка — `../PROTOCOL.md`.', '',
              '| ID | Отложен | Предупр. | off | proof | Байт-код | Операции | Строки |',
              '|---|---|---:|---|---|---|---|---|']
    for x in rows:
        ls = '/'.join(map(str,x['lines']))
        wc = x['warning_count'] if x['warning_count'] is not None else 'сбой'
        lines.append(f"| `{x['id']}` | {'да' if x['holdout'] else 'нет'} | {wc} | {x['off']} | {x['proof']} | {'=' if x['bytecode_equal'] else 'нет'} | {x['expected_ops']} → {x['ops']} | {ls} |")
    lines += ['', '## Совпадающие байткоды (группы с повторами)','']
    lines += [f"- `{k}`: "+', '.join(v) for k,v in groups.items() if len(v)>1] or ['Повторов нет.']
    return ('\n'.join(lines)+'\n').encode()


def derive(dest):
    before = {'before/'+s+'.txt' for s in SCRIPTS} | {'selection.json','static.jsonl','Nargo.toml.txt','run.json'}
    require(dump({s:sha((dest/s).read_bytes()) for s in before})==(dest/'before.json').read_bytes(),'snapshot')
    for s in SCRIPTS:
        recorded=(dest/'before'/(s+'.txt')).read_bytes()
        if s=='verify.py' and sha((dest/'before.json').read_bytes())=='8fe4285954f7a91a4892446a94f5d5ffb81f8b70df09a872fbdc7dfef9a5953d':
            # Original series: keep the exact pre-run script, including its presentation bug.
            require(sha(recorded)=='20f24e5fb5444d61658fd1c89c1f220669a9dbf23a3a3e27c7c169c47113a79b','original compiler verifier')
        else:
            require((HERE/s).read_bytes()==recorded,s+' changed')
    require((dest/'Nargo.toml.txt').read_bytes()==TOML,'manifest')
    run = json.loads((dest/'run.json').read_bytes())
    require(run['sha256']==NARGO and run['commands']==COMMANDS and run['ids']==list(IDS)
            and run['threads']==1 and run['timeout']==40,'run config')
    data = (dest/'selection.json').read_bytes()
    require(sha(data)==PIN,'pinned selection')
    meta = json.loads(data)
    answers = validate(meta,(dest/'static.jsonl').read_bytes())
    rows,groups,seen = [],defaultdict(list),{}
    for i,(key,hold) in enumerate(IDS.items()):
        a = meta['cases'][key]['A']
        attempt = json.loads((dest/'attempts'/(key+'.json')).read_bytes())
        row = inspect(a,attempt,key,answers[key],hold)
        row['lines'] = meta['lines'][2*i:2*i+2]
        rows.append(row)
        acir = unpack(a['bytecode'])
        require(seen.setdefault(row['ref'],acir)==acir,'group mismatch')
        groups[row['ref']].append(key)
    train,hold = ([x for x in rows if x['holdout']==flag] for flag in (False,True))
    slices = {name+unit:metrics(part,unique) for name,part in [('Все',rows),('Основные',train),('Отложенные',hold)]
              for unique,unit in [(False,' · ID'),(True,' · уникальные ACIR')]}
    summary = dict(slices=slices,shared=sorted({x['ref'] for x in train}&{x['ref'] for x in hold}),
                   methods=sorted({x['historical'][m]['by'] for x in rows for m in MODES}))
    expected = before | {'before.json','results.json','REPORT.md','summary.json','SHA256SUMS'} | {'attempts/'+k+'.json' for k in IDS}
    return {'results.json':dump(dict(rows=rows,groups=groups)),'summary.json':dump(summary),
            'REPORT.md':report(rows,summary,groups)},expected,summary


def manifest(dest,expected):
    return ''.join(sha((dest/p).read_bytes())+'  '+p+'\n' for p in sorted(expected-{'SHA256SUMS'})).encode()


def verify(dest):
    files,expected,summary = derive(dest)
    require({str(p.relative_to(dest)) for p in dest.rglob('*') if p.is_file()}==expected,'inventory')
    require((dest/'SHA256SUMS').read_bytes()==manifest(dest,expected),'SHA256SUMS')
    for name,data in files.items():
        require((dest/name).read_bytes()==data,name)
    print('Verified',summary['slices']['Все · ID'],flush=True)
    require(all(v['matched']==v['n'] for v in summary['slices'].values()),'incomplete or divergent; see results.json')


def finish(dest):
    files,expected,_ = derive(dest)
    for name,data in files.items():
        (dest/name).write_bytes(data)
    (dest/'SHA256SUMS').write_bytes(manifest(dest,expected))
    verify(dest)


if __name__=='__main__':
    verify(HERE/(sys.argv[1] if len(sys.argv)>1 else 'series'))
