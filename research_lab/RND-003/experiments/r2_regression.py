"""Fresh checks after R2. Compare window updates with the archived unwindowed bound."""
import json
from construct import Engine,divide,verify
if not __debug__: raise RuntimeError('Assertions disabled')

def check():
    counts=[]
    for d in (8,16,32,64,128):
        s={'updates':0};h,r=divide([0]*d+[1],[4,1],5,s)
        assert h==[1]*d and r==[1] and s['updates']==2*d
        counts.append([d,d*(d+3)//2,s['updates']])
    engine=Engine([0,0,1],[0,1],5)
    assert engine.prove([0,-1])==engine.prove([0,4])
    P=[0,0,1];M=[0,4,0,1];f=[0,0,0,0,1];E=Engine(P,M,5)
    assert E.B==[0,4,1] and E.lookup(f)==[0,1]
    assert verify(P,M,f,[0,1],{(0,1):1},{(0,0):1},5)==4
    assert verify(P,M,f,[0,0,1],{},{(0,2):1,(1,0):1},5)==4
    return dict(d_archived_updates_window_updates=counts,normalized_equal=True,nonconstant_tie=[4,4])
if __name__=='__main__':print(json.dumps(check(),indent=1))
