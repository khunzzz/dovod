"""A fixed set of twelve positive, reversible triples, with two numeric oracles."""
import hashlib
import itertools
import json
from pathlib import Path

P = 21888242871839275222246405745257275088548364400416034343698204186575808495617
POINTS = [*itertools.product(range(2), repeat=3), (2, 3, 5), (P-1, P-2, 17)]
D = Path(__file__).resolve().parent
TOOLS = {'nargo':'4cf503b44c53438b64cd64f23e3e2ad77869388bb1047c818c4c916b61827c05',
         'noir-execute':'45b6c0447acd4456bfe8e18b3cf4a2412e63a91084b6159c9a8c01a5e333f4b2'}
NOIR = '1.0.0-rc.4+9cdc6086c58086e35cd2ff3ff3f18d42112277f3'
TOML = '[package]\nname="positive"\ntype="bin"\nauthors=[]\n[dependencies]\n'


def sha(buf):
    return hashlib.sha256(buf).hexdigest()


def dump(obj):
    return (json.dumps(obj, sort_keys=True, separators=(',', ':')) + '\n').encode()


def need(ok, label):
    if not ok:
        raise ValueError(label)


def cases():
    return [(word,a,b) for word in ('TT','TU','UT','UU') for a,b in ((3,3),(3,11),(11,3))]


def name(word,a,b):
    return f'triple_{word}_{a}_{b}'


def source(word,a,b):
    need((word,a,b) in cases(),'outside series')
    lines = []
    for tag,op,c in zip(('first','second'),word,(a,b),strict=True):
        result = f'(y,z,x+y*z+{c})' if op=='T' else f'(z-x*y-{c},x,y)'
        lines.append(f'#[fold]\nfn {tag}(x: Field, y: Field, z: Field) -> (Field, Field, Field) {{ {result} }}')
    lines.append('fn main(x: pub Field, y: pub Field, z: pub Field) -> pub (Field, Field, Field) {\n    let (u,v,w) = first(x,y,z);\n    second(u,v,w)\n}')
    return '\n'.join(lines)+'\n'


def apply(op,c,v):
    x,y,z = v
    need(op in ('T','U'),'letter')
    return (y,z,(x+y*z+c)%P) if op=='T' else ((z-x*y-c)%P,x,y)


def chain(word,a,b,v):
    return apply(word[1],b,apply(word[0],a,v))


def back(word,a,b,v):
    dual = {'T':'U','U':'T'}
    return apply(dual[word[0]],a,apply(dual[word[1]],b,v))


def closed(word,a,b,v):
    x,y,z = v
    terms = {'TT':(z,x+y*z+a,y+x*z+y*z*z+a*z+b),
             'TU':(x+a-b,y,z), 'UT':(x,y,z-a+b),
             'UU':(y-x*z+x*x*y+a*x-b,z-x*y-a,x)}
    return tuple(k%P for k in terms[word])


def plan():
    return {'inputs':POINTS,'tools':TOOLS,'noir':NOIR,'manifest':TOML,
            'predecessor':'75415cb4d0dae688076f4b6d18b2040e6f75cfb5c7c7f8700366a2598aefb74a',
            'files':{k:sha((D/k).read_bytes()) for k in ('PLAN.md','test_series.py','series.py')},
            'sources':{name(*c):sha(source(*c).encode()) for c in cases()}}
