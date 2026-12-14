"""Functional test on two standalone field equations. Times not used."""
import hashlib,json,subprocess as sp
from pathlib import Path
D=Path(__file__).resolve().parent
BIN=D/'tools/cvc5'
PIN='88e0445c1e30739e356aacb34bf664956efaf31c96f4a428e12b78b22a65da6e'

def text(a):
    return f'(set-logic QF_FF)\n(declare-const x (_ FiniteField 5))\n(assert (= (ff.mul x x) #f{a}m5))\n(check-sat)\n'

def invoke(args,body=''):
    r=sp.run([BIN,*args],input=body,text=True,capture_output=True,timeout=5)
    if r.returncode or r.stderr:raise RuntimeError((r.returncode,r.stdout[:300],r.stderr[:300]))
    return r.stdout.strip()

def run():
    if hashlib.sha256(BIN.read_bytes()).hexdigest()!=PIN:raise ValueError('binary hash mismatch')
    cfg=invoke(['--show-config']);version=cfg.splitlines()[0]
    if '1.3.1' not in version or 'cocoa         : yes' not in cfg:raise ValueError(version)
    out=[];common=['--lang=smt2']
    for a in [4,2]:
        roots=[x for x in range(5) if x*x%5==a]
        for mode in ['gb','split']:
            args=common+['--ff-solver='+mode];ans=invoke(args,text(a))
            if ans!=('sat' if roots else 'unsat'):raise ValueError(ans)
            out.append(dict(a=a,roots=roots,answer=ans,mode=mode,args=args,input=text(a)))
    flags=['--use-portfolio','--portfolio-jobs=2','--portfolio-dry-run']
    probe=[dict(args=common+extra+flags,stdout=invoke(common+extra+flags,text(2))) for extra in ([],['--incremental'])]
    return dict(version=version,pin=PIN,runs=out,dry_run=probe,reset=invoke(common+['--incremental'],text(2)+'(reset)\n'+text(4)).splitlines())
if __name__=='__main__':print(json.dumps(run(),indent=2))
