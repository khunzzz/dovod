"""Post-review check: catalogue recognition and uniform interpolation are different tasks."""
from pathlib import Path
import csv,json,sys
D=Path(__file__).resolve().parent
P=21888242871839275222246405745257275088548364400416034343698204186575808495617

def images(polys,x):return {sum(c*pow(x,i,P) for i,c in enumerate(p))%P for p in polys}
def separates(polys,x):return len(images(polys,x))==len(polys)
def check():
    with (D/'records.csv').open() as f:polys={tuple(map(int,r[5:])) for r in csv.reader(f)}
    if len(polys)!=39 or not separates(polys,20):raise ValueError('catalogue check')
    # On the whole promised union of spaces, two distinct polynomials agree at 20.
    if separates([(0,1),(20,)],20):raise ValueError('bad unrestricted control')
    if any(separates([(0,0,1),(0,2)],x) for x in (0,2)):raise ValueError('branch control')
    return dict(size=len(polys),at_20=len(images(polys,20)),cardinality={str(x):len(images(polys,x)) for x in (0,1,2,3,20)})
if __name__=='__main__':
    f=D/'results/boundary.json';b=(json.dumps(check(),indent=2,sort_keys=True)+'\n').encode()
    if sys.argv[1:]==['--freeze']:f.open('xb').write(b)
    if f.read_bytes()!=b:raise ValueError('review boundary changed')
    print(b.decode())
