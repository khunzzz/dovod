"""Read only pinned RND-004 A and the registered static response pairs."""
import base64
import gzip
import hashlib
import json
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE = '89f04d72cfa797fa25bc0e5a8565bbac09edf0a4'
NARGO = '4cf503b44c53438b64cd64f23e3e2ad77869388bb1047c818c4c916b61827c05'
VERSION = '1.0.0-rc.4+9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
TOML = b'[package]\nname = "algebra"\ntype = "bin"\nauthors = []\n\n[dependencies]\n'
NATIVE = 'research_lab/RND-004/evidence/native/'
PREFIX = 'experiments/positive_quadratic/results/'
PLAN = 'c38f6445eaa217136d8b504ff258edfdc860cf60519edbb525e093b443711e72'
RAW = '946df9b4521520150a3b27c6c524a74e7f44fe2acf887d87ce8d46edcebc8a28'
PROJECTION = '3c4b190fd2f16d9086a4e228e980c6c7229b6f76f6b14f9b0b9c0c399489a432'
STATIC = 'c56393cdc2baa1d8cca39e47473b3e767c42808ced4d580a077bcc6223d5fa19'
INPUTS = 'eeb1368cf47cf18308410caf84876f10f5c707a9f7135d6802d598da805e9b79'
IDS = dict(sorted((f'{g}_{a}_{f}_{j}', (g,a) in [('I',7),('II',8)])
                  for g, aa in [('I',(2,5,7)),('II',(2,4,8))]
                  for a in aa for f in ('mono','sym') for j in (1,2,4,8,16)))
MODES = ('off','proof')


def require(ok, label):
    if not ok:
        raise ValueError(label)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def canonical(x):
    return json.dumps(x,sort_keys=True).encode()


def dump(x):
    return (json.dumps(x,sort_keys=True,ensure_ascii=False,indent=1)+'\n').encode()


def unpack(b):
    return gzip.decompress(base64.b64decode(b,validate=True))


def git(*args):
    return subprocess.check_output(['git','--no-optional-locks',*args],cwd=ROOT)


def extract():
    require(git('rev-parse','HEAD').decode().strip()==BASE,'base revision')
    objects = {}
    def checked(path, expected=None):
        data = (ROOT/path).read_bytes()
        oid = git('rev-parse','--verify',BASE+':'+path).decode().strip()
        require(hashlib.sha1(b'blob %d\0'%len(data)+data).hexdigest()==oid,path)
        require(not expected or sha(data)==expected,path+' sha256')
        objects[path] = {'git_blob':oid,'sha256':sha(data)}
        return data
    checked('research_lab/RND-004/run_study.py','a5c93893474c25092b10ab44eeb372263e80a740a9cf4e556ab5f827f2f05198')
    checked('experiments/positive_quadratic/measure.py','b2bfe061103c6e4b751574cd56a14f2c9561965717564f71f7f1b2890d92590c')
    env = json.loads(checked(NATIVE+'environment.json'))
    require((env['version'],env['compiler'])==(VERSION,NARGO),'environment')
    plan = json.loads(checked(PREFIX+'plan.json',PLAN))
    lines = checked(PREFIX+'raw.jsonl',RAW).splitlines(keepends=True)
    require(len(lines)==len(plan['scheduled']),'schedule length')
    cases, inputs, rows, nums = {}, {}, [], []
    for key,hold in IDS.items():
        data = checked(NATIVE+key+'.json')
        x = json.loads(data)
        require((x['status'],x['id'],x['holdout'])==('ok',key,hold),key)
        cases[key] = {'native_sha256':sha(data),'holdout':hold,'A':x['variants']['A']}
        inputs[key] = plan['inputs'][key]
        original = checked(PREFIX+'inputs/'+key+'.json',inputs[key])
        require(original==canonical({'bytecode':cases[key]['A']['bytecode']}),key+' input')
    for n, task in enumerate(plan['scheduled']):
        if task[:2]==['static',-1] and task[2] in IDS and task[3] in MODES:
            require(json.loads(lines[n])[:4]==task,'schedule '+str(n))
            rows.append(lines[n]); nums.append(n+1)
    return {'base':BASE,'cases':cases,'inputs':inputs,'lines':nums,'objects':objects},b''.join(rows)


def evidence(key, mode, line):
    phase,block,k,m,_,answer = json.loads(line)
    require((phase,block,k,m)==('static',-1,key,mode),key+' response key')
    require(answer['rc']==0 and not answer['stderr'],key+' exit')
    result = json.loads(answer['stdout'])
    require(result['artifact']=='inputs/'+key+'.json' and result['target_mode']=='returns'
            and result['fixed_mode']=='all-params',key+' scope')
    require(result['summary']==dict(targets=1,verified=1,unknown=0,unsafe=0,unsupported=0,error=0),key+' summary')
    program, = result['programs']
    circuit, = program['circuits']
    target, = circuit['targets']
    require(program['name']==key and circuit['name']=='main' and circuit['refinement_queries']==0
            and circuit['return_values']==[target['witness_index']]
            and target['category']=='output' and target['status']=='verified'
            and target['origins']==[{'kind':'return_value','return_index':0}]
            and circuit['variables']['outputs']['verified']==1,key+' target')
    return {'status':target['status'],'by':target['decided_by'],'witness':target['witness_index']}


def validate(meta, raw):
    require(meta['base']==BASE and sha(canonical(meta['cases']))==PROJECTION,'source selection')
    require(sha(canonical(meta['inputs']))==INPUTS and sha(raw)==STATIC,'plan or rows')
    require(meta['lines']==[n for i in range(60) for n in (38+3*i,39+3*i)],'line numbers')
    rows = raw.splitlines(keepends=True)
    require(len(rows)==120,'row count')
    objs = meta['objects']
    require(objs[PREFIX+'plan.json']['sha256']==PLAN and objs[PREFIX+'raw.jsonl']['sha256']==RAW,'parent hashes')
    answers = {}
    for i,(key,hold) in enumerate(IDS.items()):
        case = meta['cases'][key]; a = case['A']; acir = unpack(a['bytecode'])
        require(case['holdout'] is hold and case['native_sha256']==objs[NATIVE+key+'.json']['sha256'],key)
        require(sha(a['source'].encode())==a['nr_sha256'] and len(acir)==a['size'] and sha(acir)==a['acir_sha256'],key+' A')
        require(sha(canonical({'bytecode':a['bytecode']}))==meta['inputs'][key]==objs[PREFIX+'inputs/'+key+'.json']['sha256'],key+' plan')
        answers[key] = {mode:evidence(key,mode,rows[2*i+j]) for j,mode in enumerate(MODES)}
    return answers


if __name__=='__main__':
    selection, pairs = extract()
    print('Checked:',len(validate(selection,pairs)))
