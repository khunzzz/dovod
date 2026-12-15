"""Affine combinations of shared formal squares for the RND-028 table."""
from itertools import combinations

P=21888242871839275222246405745257275088548364400416034343698204186575808495617


def need(ok,message):
    if not ok:raise ValueError(message)


class Algebra:
    def __init__(self,shift):
        self.shift=shift
        self.atoms={}

    def var(self,j):
        need(j in (0,1),'arity')
        return (0,((j,1),))

    def sum(self,c,terms):
        acc={}
        for a,(b,row) in terms:
            c=(c+a*b)%P
            for i,v in row:
                acc[i]=(acc.get(i,0)+a*v)%P
        return c%P,tuple((i,v)for i,v in sorted(acc.items())if v)

    def square(self,x):
        c,terms=x
        if not terms:return c*c%P,()
        base=(0,terms) if self.shift else x
        k=self.atoms.setdefault(base,len(self.atoms)+2)
        q=(0,((k,1),))
        if not self.shift:return q
        return self.sum(c*c,[(1,q),(2*c,base)])

    def values(self,xs):
        v=dict(enumerate(xs))
        def value(form):
            c,terms=form
            return (c+sum(v[i]*a for i,a in terms))%P
        for base,i in self.atoms.items():
            need(i not in v,'repeated atom')
            v[i]=value(base)**2%P
        return value


class Numbers:
    def sum(self,c,terms):return (c+sum(a*x for a,x in terms))%P
    def square(self,x):return x*x%P


def execute(rules,k,args,algebra):
    need(0<=k<len(rules),'index')
    rule=rules[k]
    n=rule['arity']
    need(n==len(args) and n in (1,2),'arguments')
    env=dict(enumerate(args))
    for op in rule['steps']:
        if 'rule' in op:
            child=op['rule']
            need(0<=child<k,'order')
            inputs=[env[i]for i in op['args']]
            sub=execute(rules,child,inputs,algebra)
            size=len(inputs)
            output=zip(op['outs'],(sub[size+j]for j in range(size)),strict=True)
        else:
            terms=[(a,env[i])for a,i in op['linear']]
            terms.extend((1,algebra.square(env[i]))for i in op['square'])
            output=[(op['out'],algebra.sum(op['add'],terms))]
        for w,x in output:
            need(w not in env,'repeated slot')
            env[w]=x
    need(set(range(n,n+n))<=env.keys(),'missing return')
    return env


def partition(values):
    labels={}
    return [labels.setdefault(x,len(labels)) for x in values]


def minimum(rows):
    need(rows and rows[0] and all(len(r)==len(rows[0])for r in rows),'points')
    target=partition(rows)
    for size in range(1,len(rows[0])+1):
        sets=[list(xs) for xs in combinations(range(len(rows[0])),size)
              if partition(tuple(r[i]for i in xs)for r in rows)==target]
        if sets:return dict(size=size,sets=sets)
    raise ValueError('points')
