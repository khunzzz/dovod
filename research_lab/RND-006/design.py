from itertools import product,permutations
from random import Random
from pathlib import Path
import json
from systems import generate,proof
from holdout import cases,oracle
D=Path(__file__).resolve().parent

def registry():
    other=[generate(*args) for args in product((101,65537),(5,6),('path','star','blocks'),('line','square','sum'),(12341,22343,32347),(True,False))]
    return {'hold':list(cases()),'structure':other}

def schedule():
    rng=Random(605119);plan=[]
    for series in range(3):
        orders=[rng.sample(range(24),24) for _ in range(6)]
        variants=list(permutations(('direct','one','two')));rng.shuffle(variants)
        envs=list(product(('cold','warm'),(1,2)));rng.shuffle(envs)
        for phase,cpus in envs:
            for k,order in enumerate(orders):
                for pos,mode in enumerate(variants[k]):
                    plan.append(dict(index=len(plan),series=series,phase=phase,cpus=cpus,block=k,position=pos,mode=mode,order=order))
    return plan

def structure():
    rng=Random(611935);return [rng.sample(range(216),216) for _ in range(3)]

def algorithm():
    rng=Random(671522);order=rng.sample(range(216),216)
    return [[i,e] for j,i in enumerate(order) for e in (('gb','split') if j%2==0 else ('split','gb'))]

def objects():
    reg=registry();tasks=reg['hold']+reg['structure']
    if len({json.dumps((t['p'],t['eq'])) for t in tasks})!=len(tasks):raise ValueError('duplicate polynomial input')
    return {'tasks':reg,'truth':{t['id']:(oracle(t) if t['law']=='weighted' else proof(t)) for t in tasks},'schedule':schedule(),'struct_order':structure(),'algorithm_order':algorithm()}

def encode(v):return (json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':'))+'\n').encode()
if __name__=='__main__':
    for name,value in objects().items():
        with (D/'data'/(name+'.json')).open('xb') as f:f.write(encode(value))
