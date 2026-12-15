"""Thirty fixed, total polynomial examples: three coordinates, every constant mask."""
import csv
import hashlib
import json
from pathlib import Path

D=Path(__file__).resolve().parent
P=21888242871839275222246405745257275088548364400416034343698204186575808495617
VER='1.0.0-rc.4+9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
TOOLS={'nargo':'4cf503b44c53438b64cd64f23e3e2ad77869388bb1047c818c4c916b61827c05',
       'noir-execute':'45b6c0447acd4456bfe8e18b3cf4a2412e63a91084b6159c9a8c01a5e333f4b2'}
CLI='e53913aebf8564c0769b41c02fcd063fc08a66be03dd3727639cce3154c3be0f'
TOML='[package]\nname="positive"\ntype="bin"\nauthors=[]\n[dependencies]\n'
BUILD=['compile','--force','--print-acir']
VM=['-a','target/positive.json','-p','Prover.toml']
SCAN=['scan','control.json','--fixed','all-params','--targets','all','--format','json','--no-solve','--no-refine']


def need(ok,label):
    if not ok:
        raise ValueError(label)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def dump(v):
    return (json.dumps(v,sort_keys=True,separators=(',',':'))+'\n').encode()


def cases():
    return [(c,m,f) for c in (13,37) for m in range(8)
            for f in (('constant',) if m==7 else ('linear','quadratic'))]


def name(case):
    c,m,f=case
    return f'mask_{c}_{m}_{f}'


def points(case):
    return [None] if case[1]==7 else [0,1,2,3,P-1]


def source(case):
    need(case in cases(),'outside series')
    c,m,f=case
    arg='' if m==7 else 'x: pub Field'
    g='x' if f=='linear' else 'x * (x - 1)'
    expr=[str(c+j) if m>>j&1 else f'{c+j} + {j+1} * {g}' for j in range(3)]
    return f'fn main({arg}) -> pub (Field, Field, Field) {{\n    ('+', '.join(expr)+')\n}\n'


def value(case,x):
    c,m,f=case
    need((m==7 and x is None)or (m!=7 and type(x) is int and 0<=x<P),'input')
    factor=0 if x is None else x if f=='linear' else x*(x-1)
    return tuple((c+j+(0 if m>>j&1 else (j+1)*factor))%P for j in range(3))


def plan():
    paths=('PLAN.md','design.py','test_design.py','test_trial.py','Noir-index-031.csv')
    pins={p:sha((D/p).read_bytes())for p in paths}
    need(pins['Noir-index-031.csv']=='2082cba858edaa4c801682612b59ec2cb645c62555b3f07c86a30c383ec1359f','prior')
    with (D/'Noir-index-031.csv').open() as fp:
        old={r['source_sha']for r in csv.DictReader(fp)}
    src={name(k):sha(source(k).encode()) for k in cases()}
    need(len(set(src.values()))==30 and not set(src.values())&old,'distinct')
    return dict(version=VER,tools=TOOLS,cli=CLI,manifest=TOML,build=BUILD,vm=VM,scan=SCAN,
                inputs={name(k):points(k) for k in cases()},sources=src,pins=pins)


if __name__=='__main__':
    raw=dump(plan())
    (D/'design.json').open('xb').write(raw)
    print(len(cases()),sha(raw))
