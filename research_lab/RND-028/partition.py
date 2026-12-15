"""Partition refinement of printed equations; no Rust rule construction or interning order."""
import re,json,sys,itertools
from collections import Counter
from inputs import records,need,D,enc

def refine(nodes,mode):
    old={k:0 for k in nodes};sizes=[1]
    for _ in range(len(nodes)+1):
        sig={}
        for key,ops in nodes.items():
            s=[]
            for text in ops:
                if text.startswith('CALL '):
                    head,tail=text.split(',',1);child=old[(key[0],int(head.split()[-1]))];s.append(('call',tail,0 if mode=='no_child'else child))
                elif text.startswith('ASSERT '):
                    if mode=='no_add':text=re.sub(r' \+ [0-9]+$','',text)
                    s.append(('row',text))
                else:raise ValueError(text)
            sig[key]=(old[key],tuple(s))
        ids={q:i for i,q in enumerate(sorted(set(sig.values())))};new={k:ids[q] for k,q in sig.items()}
        sizes.append(len(ids))
        if sizes[-1]==sizes[-2]:return sizes,new
        old=new
    raise ValueError('no convergence')

def compute(x=None):
    if x is None:x=json.loads((D/'runs/graph.json').read_bytes())
    refs={(p['id'],i):v for p in x['programs'] for i,v in enumerate(p['refs'])};nodes={}
    for a in records():
        for block in a['print'].strip().split('main:\n',1)[1].split('\n\n'):
            lines=block.splitlines();i=int(lines[0].split()[1]);nodes[(a['id'],i)]=lines[4:]
    need(set(nodes)==set(refs));out={}
    for mode in ['full','no_add','no_child']:
        sizes,p=refine(nodes,mode);miss=extra=matched=0
        for u,v in itertools.combinations(nodes,2):
            lhs=p[u]==p[v];rhs=refs[u]==refs[v];extra+=lhs and not rhs;miss+=rhs and not lhs;matched+=rhs and lhs
        need(not miss and (not extra or mode!='full'),mode)
        out[mode]=dict(sizes=sizes,merged=extra,lost=miss,matching_pairs=matched,pairs=len(nodes)*(len(nodes)-1)//2)
    return out
if __name__=='__main__':
    v=compute();print(v);f=D/'partition.json'
    if sys.argv[1:]==['freeze']:f.open('xb').write(enc(v))
    need(f.read_bytes()==enc(v))
