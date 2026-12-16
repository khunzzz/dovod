"""Run with python3 -IB replay.py. No third-party Python packages needed."""
from pathlib import Path
from hashlib import sha256
import sys,json
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import pairs,linear,compose,polynomial,producer,checker,extension


def verify_inputs():
    for m in ('PLAN.sha256','EXTRA.sha256'):
        for line in (HERE/m).read_text().splitlines():
            h,n=line.split('  ')
            if sha256((HERE/n).read_bytes()).hexdigest()!=h: raise ValueError(n)


def generate():
    verify_inputs()
    cert,stats=producer.run()
    model=polynomial.run()
    checked=checker.check_all(cert)
    for i,r in enumerate(model['rows']):
        if checked[i]!=r['degrees'] or [r['p'],r['k']]!=cert[i][:2]: raise ValueError('cross-join')
    data={'RND-041/results':pairs.run(),'RND-041/support':extension.supports(),
          'RND-042/results':linear.census(),'RND-043/results':compose.run(),
          'RND-044/results':model,'RND-044/general':extension.general(),
          'RND-045/results':stats,'RND-045/certificates':cert}
    return {name+'.json':producer.encode(v) for name,v in data.items()}


if __name__=='__main__':
    if len(sys.argv)>2:raise SystemExit('replay.py [NEW_DIRECTORY]')
    dest=Path(sys.argv[1]) if len(sys.argv)==2 else None
    if dest is not None:dest.mkdir(exist_ok=False)
    for name,val in generate().items():
        if dest is not None:
            path=dest/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(val)
        else:
            stored=(HERE/name).read_bytes()
            if json.loads(stored)!=json.loads(val) or stored!=val:raise ValueError(name)
        print(name,sha256(val).hexdigest())
